import random

from data.moves import Moves
from data.rules.gen7 import DAMAGE_ROLLS

from data.keys import move_to_key
from data.stats import Nature
from data.teams import read_team
from engine.ids import ActionType, Status, logType
from engine.queries import calc_type_buff, gen_def_type, imm_ground
from engine.pokemon import Pokemon
from engine.rules.moves import PROTECT_MOVES as protect_moves

from engine.turn import (AFTER_EFFECT, AFTER_HIT, AbilityBack, BatonPass, MoveFrame, PursuitTail, Switch,
                         SwitchTail, TurnFlow, UsersOwn)
from engine.env import Env
from engine.events import emit
from engine import hooks, mon as mon_rules, queries
from engine.effects import attack as attack_effects, status as status_effects
from engine.rules.moves import COPYCAT_SKIP_RECORD, SELF_DESTRUCT_MOVES
from engine.mon import (add_future, add_status, add_vstate, boost, can_force_switch, change_type, cure_status,
                        damage, finish_turn, get_random_move, heal, lose_item, sacrifice, set_ability, stance_change,
                        switch as mon_switch, transpose, use_item)

import math

Hit, Miss, NoEffect, Onhold, NoLog = 0, 1, 2, 3, 4


class Utils:
    def __init__(self, log):
        self.log = log
        self._call_depth = 0

    # checks the move priority
    def check_prior(self, env, pkms, moves=None):
        """Who of the two Pokemon goes first in the turn: 0 or 1.  ``engine/queries.py: order_of`` says,
        by speed and by the priority of the moves (``moves``: what they chose; a switch has none).  As
        fast, the coin is drawn here -- whoever it favours, whether it makes the difference or not, and
        before what is printed -- and given to it."""
        coin = None
        if queries.quicker_of(pkms[0], pkms[1]) is None:
            coin = env.rng.randint(0, 1)
        if moves:
            for move_set in moves:
                if move_set['type'] != ActionType.Switch:
                    env.outlet('moves', move_set, move_set['item'])
        return queries.order_of(pkms, env, moves, coin)

    # handle switch action
    def switch(self, env, players, pkms, moves, first):
        """One side gives way as its action.

        Returns the switch the engine forces inside the turn while it does (``Switch``: the foe
        answered with Pursuit, and that stopped for one), which ``switch_after_pursuit`` goes on
        with; None when the switch is over.
        """
        last = 1 - first
        me = players[pkms[first].pid]          # ``players``: the two seats by pid; ``first`` and ``last``: the order of
        foe = players[pkms[last].pid].get_pivot()    # the turn, in which ``pkms`` and ``moves`` are
        # if opponent don't Pursuit, just switch
        if moves[last]['type'] == ActionType.Switch or moves[last]['item']['name'] != 'Pursuit':
            me.switch(env, moves[first]['item'], foe, withdraw=True)
            self._switched_in(env, players, pkms, moves, first, last)
            return None
        # if opponent use Pursuit, set 'to switch' to True for move handler to know
        emit(self.log, actor=me,event='pursuit',val=pkms[first].name)
        pkms[first].to_switch = True
        pursuit = self.use_move(user=pkms[last], target=pkms[first], move=moves[last]['item'], env=env, players=players,
                                last=True)
        if pursuit is not None:
            return pursuit.under(SwitchTail(env, players, pkms, moves, first, foe))
        return self.switch_after_pursuit(env, players, pkms, moves, first, foe)

    def switch_after_pursuit(self, env, players, pkms, moves, first, foe):
        """``switch`` once the foe's Pursuit is over (it stopped for a switch: ``Switch.go`` comes
        here).  Returns None: nothing else in here forces a switch."""
        last = 1 - first
        pkms[first].to_switch = False

        # opponent's Pursuit consume its turn
        pkms[last].turn = False

        # if self's pivot still alive, handle switch
        if pkms[first].turn:
            players[pkms[first].pid].switch(env, moves[first]['item'], foe, withdraw=True)
        else:
            return None
        self._switched_in(env, players, pkms, moves, first, last)

    def _switched_in(self, env, players, pkms, moves, first, last):
        # foe protect fail
        if moves[last]['type'] != ActionType.Switch and moves[last]['item']['name'] in protect_moves:
            pkms[last].protect_turn = 10000
            env.outlet('switch')

        # perform preparations after switching on, e.g. abilities
        self.switch_on(players, env)


    # gen action masks for next turn
    # Q: Why not gen masks in 'end turn'?
    # A: Pkm can faint in 'end turn' judge, and masks would probably change after another switches on
    def finish_turn(self, env, players):
        for pid, player in enumerate(players):
            finish_turn(self.log, player.get_pivot(), env, players, players[1 - pid].get_pivot())

    # match-up hanld in the beginning of game
    def match_up(self, env, players, moves):
        for pid, (player, move) in enumerate(zip(players, moves)):
            player.switch(env, move['item'])
        self.switch_on(players, env)
        self.log.step_print()

    # handle switches in turn and after the end of turn, and check if any side still needs to switch after switch-on judge,
    # and check if the game ends
    def check_switch(self, env, players, moves=[None, None], check=True, baton=False):
        done = False
        to_switch = []
        for pid, (player, move) in enumerate(zip(players, moves)):
            foe = players[1 - pid].get_pivot()
            # handle switches after the end of turn
            if move:
                pivot = move['item']
                if pivot == player.pivot:
                    continue
                player.switch(env, pivot, foe, not check, baton=baton)

            # if pkm on field fainted, check if the side loses, otherwise need to switch on another pokemon
            if check:
                if not player.get_pivot().alive:
                    if player.lose():
                        emit(self.log, actor=player, event='lose')
                        done = True
                    else:
                        to_switch.append(player)

        # if both sides don't need to switch again, activate the abilities and show item prompt
        if not to_switch and not done:
            self.switch_on(players, env)

        return done, to_switch

    # handle switch on events
    # Q: Difference between activate and switch on?
    # A: 'Switch on' is performed upon a pkm switches on, while 'Activate' is also performed when a pkm mega evolves
    def switch_on(self, players, env):
        seats = [None, None]                   # the seats by pid, whatever order they came in: a Pokemon's seat is
        for player in players:                 # looked up there (engine/mon).  The pivots are gone through in the
            seats[player.pid] = player         # order given, as they always were
        # Pass 0: abilities that suppress other abilities (Neutralizing Gas) activate first on switch-in
        for pid, player in enumerate(players):
            user = player.get_pivot()
            target = players[1 - pid].get_pivot()
            if user.activate and hooks.ask(hooks.ABILITY_HOOKS, 'suppress_abilities', user.ability):
                handler = hooks.ABILITY_HOOKS['switch_in'].get(user.ability)
                if handler is not None:
                    handler(log=self.log, user=user, target=target, env=env, players=seats,
                            transpose=transpose, set_ability=set_ability, calc_type_buff=calc_type_buff,
                            boost=boost, use_item=use_item)
                user.activate = False
        for pid, player in enumerate(players):
            user = player.get_pivot()
            target = players[1 - pid].get_pivot()

            env.outlet('switch_on', user.name, user.activate)
            # activate abilities
            if user.activate:
                if env.neutralizing_gas > 0:
                    user.ability = queries.ability_in_force(user, env=env)
                env.outlet(user.ability, user.ability == 'trace')
                # Trace and Imposter can change the ability before a later handler.
                for name, handler in hooks.ABILITY_HOOKS['switch_in'].items():
                    if user.ability == name:
                        handler(log=self.log, user=user, target=target, env=env, players=seats,
                                transpose=transpose, set_ability=set_ability, calc_type_buff=calc_type_buff,
                                boost=boost, use_item=use_item)

            # show switch on prompts and use items
            if user.switch_on:
                if user.item:
                    hooks.ask(hooks.ITEM_HOOKS, 'switch_in', user.item, self.log, user, env, seats)

                hooks.ask_field('switch_in', env, ('terrain',), log=self.log, pkm=user, players=seats,
                                use_item=use_item, boost=boost)

            user.activate = False

    # old method for test
    def step_turn_pkm(self, env, players, pkms, moves):
        pkms[0].prep(env, pkms[1], moves[0])
        pkms[1].prep(env, pkms[0], moves[1])
        moves = [Moves[moves[0]], Moves[moves[1]]]
        prior = [0,0]
        if pkms[0].Spe > pkms[1].Spe:
            prior[0] += 0.1
        elif pkms[0].Spe < pkms[1].Spe:
            prior[1] += 0.1
        else:
            prior[env.rng.randint(0, 1)] += 0.1

        if env.pseudo_weather['trickroom'] > 0:
            prior = [-p for p in prior]

        prior[0] += moves[0]['priority']
        prior[1] += moves[1]['priority']

        if prior[0] > prior[1]:
            first = 0
        else:
            first = 1

        last = 1 - first

        self.use_move(user=pkms[first], target=pkms[last], move=moves[first], env=env, players=players, last=False)
        self.use_move(user=pkms[last], target=pkms[first], move=moves[last], env=env, players=players, last=True)

        self.log.step_print()

    # handler for pkm using a move
    def use_move(self, user: Pokemon, target: Pokemon, move, env, players, last):
        """Resolve ``move`` for ``user`` against ``target``.

        Returns the switch the engine forces inside the turn and needs before the move can go on
        (``engine.turn.Switch``: U-turn, Roar, the Eject Button ...), or None when the move is
        over.  For a move that stopped, ``Switch.go`` goes on with it and does what follows here.
        """
        # while the damaging move of a Mold Breaker user is resolved the target's ability is
        # switched off (calc_stat); it is back in force as soon as the move is over
        back = AbilityBack(target, env)
        try:
            switch = self.resolve_move(user, target, move, env, players, last)
        except BaseException:
            back.go(self)
            raise
        if switch is None:
            back.go(self)
            return None
        return switch.under(back)

    @staticmethod
    def _clear_destiny_bond(user):
        user.vstatus['destinybond'] = 0

    @staticmethod
    def _abort_move(user):
        Utils._clear_destiny_bond(user)
        if user.vstatus['bide']:
            user.vstatus['bide'] = 0
            user.bide_damage = 0
        if user.lock_move:
            user.set_lock()
        if user.charge:
            user.charge = None
            user.charge_round = 0
            user.off_field = None

    def open_turn(self, pkms, moves, players):
        """Start-of-turn move declarations before priority/switch resolution (Focus Punch)."""
        for pkm, action in zip(pkms, moves):
            if action['type'] != ActionType.Switch and not action['item'].get('is_z_move'):
                hooks.ask(hooks.MOVE_POINT_HOOKS, 'before_turn', action['item']['name'],
                          self.log, pkm, players)

    def residuals(self, log, env, seats, players):
        """The end of the turn as one stream over both pivots, not one whole sequence per seat: the games
        sort every end-of-turn judgment into a single field-wide order and let speed say who goes first
        within it (Pokémon Showdown's Residual stream; the user's word 2026-12-22 asked for it -- it was
        seat 0's whole sequence, then seat 1's).  Each judgment stands at its own place: the weather's
        upkeep first, then the delayed strike, the Wish, the mends (terrain, Poison Heal, the items), the
        seeds and the status damage, the count-downs and the orbs, with the free abilities last; a place
        goes over the field in speed order, a coin breaking a tie as ``Utils.check_prior`` draws it for
        the turn itself (drawn only while both pivots stand in the stream: with one of them down nothing
        turns on the order).  The judgments are the ``mon.end_turn_*`` pieces unchanged; what changed is where
        each stands and who goes first.  A pivot that has fainted -- before the stream or partway through
        it, to its own toll -- stands down for good (the old sequence's head returned for one at once);
        the Wish now mends before the status damage and before the faints are judged, where a seat that
        fainted of that damage used to stay fainted through it."""
        pivots = [players[0].get_pivot(), players[1].get_pivot()]
        for pkm in pivots:                        # the stats are asked before the speed order compares them
            if pkm.alive:
                pkm.calc_stat(env, players[1 - pkm.pid].get_pivot())
        first = queries.quicker_of(pivots[0], pivots[1])
        if first is None:
            # The coin only while both stand in the stream: with one of them down nothing turns on the order.
            first = env.rng.randint(0, 1) if pivots[0].alive and pivots[1].alive else 0
        pivots = [pivots[first], pivots[1 - first]]
        slots = [players[first], players[1 - first]]
        for pkm in pivots:
            if pkm.alive:
                mon_rules.end_turn_prep(log, pkm, env, seats)
        for pkm in pivots:                                    # order 1: the weather
            if pkm.alive:
                mon_rules.end_turn_weather(log, pkm, env, seats, damage, heal, cure_status)
        for player in slots:                                  # order 3: the delayed strike
            self.step_future(env, seats, player)
        for player in slots:                                  # order 4: the Wish
            hooks.ask_slot('end_of_turn', env, player, log=log, player=player, players=players, heal=heal)
        for pkm in pivots:                                    # order 5: the terrain's mend, then the heals
            if pkm.alive:
                mon_rules.end_turn_terrain(log, pkm, env, seats, heal)
                mon_rules.end_turn_regen(log, pkm, env, seats, heal, damage)
        for pkm in pivots:                                    # order 6
            if pkm.alive:
                mon_rules.end_turn_aqua_ring(log, pkm, env, seats, heal)
        for pkm in pivots:                                    # order 7
            if pkm.alive:
                mon_rules.end_turn_ingrain(log, pkm, env, seats, heal)
        for pkm in pivots:                                    # order 8
            if pkm.alive:
                mon_rules.end_turn_leech_seed(log, pkm, env, seats, players[1 - pkm.pid].get_pivot(), damage, heal)
        for pkm in pivots:                                    # orders 9 and 10
            if pkm.alive:
                mon_rules.end_turn_status_damage(log, pkm, env, seats, damage)
        for pkm in pivots:                                    # order 11
            if pkm.alive:
                mon_rules.end_turn_nightmare(log, pkm, env, seats, damage)
        for pkm in pivots:                                    # order 12
            if pkm.alive:
                mon_rules.end_turn_curse(log, pkm, env, seats, damage)
        for pkm in pivots:                                    # order 13
            if pkm.alive:
                mon_rules.end_turn_trapped(log, pkm, env, seats, players[1 - pkm.pid].get_pivot(), damage)
        for pkm in pivots:                                    # orders 15 to 25
            if pkm.alive:
                mon_rules.end_turn_countdown(log, pkm, env, seats, add_status)
        for pkm in pivots:                                    # order 28
            if pkm.alive:
                mon_rules.end_turn_orbs(log, pkm, env, seats, add_status)
        for pkm in pivots:                                    # the free ones, last
            if pkm.alive:
                mon_rules.end_turn_abilities(log, pkm, env, seats, players[1 - pkm.pid].get_pivot(), damage,
                                             lose_item, cure_status)

    def step_future(self, env, players, player):
        """Count down any delayed Future Sight / Doom Desire on ``player``'s slot and strike when ready."""
        hooks.ask_slot('future_attack', env, player, log=self.log, player=player, players=players,
                       resolve=self._resolve_future_attack)

    def _resolve_future_attack(self, env, players, target_player, entry):
        target = target_player.get_pivot()
        if not target.alive:
            return
        move = Moves[move_to_key(entry['move'])]
        user_pid = entry.get('user_pid', 1 - target_player.pid)
        user_id = entry.get('user_id')
        user_seat = players[user_pid]
        if user_id is not None and 0 <= user_id < len(user_seat.pkms):
            attacker = user_seat.pkms[user_id]
        else:
            attacker = user_seat.get_pivot()
        emit(self.log, actor=target, event='+future', val=move['name'], players=players)
        eff = calc_type_buff(move, target, env)
        if eff == 0:
            emit(self.log, actor=target, event='0effect', players=players)
            return
        moldbreak = bool(hooks.ask(hooks.ABILITY_HOOKS, 'ignore_target_ability', attacker.ability))
        raw = bool(hooks.ask(hooks.ABILITY_HOOKS, 'ignore_stat_stages', attacker.ability))
        attacker.calc_stat(env, target, raw=(not attacker.alive) or bool(
            hooks.ask(hooks.ABILITY_HOOKS, 'ignore_stat_stages', target.ability)))
        target.calc_stat(env, attacker, raw=raw, moldbreak=moldbreak)
        try:
            dmg = self.calc_dmg(attacker, target, move, env, players, False)
            damage(self.log, target, env, players, val=dmg, perc=False, attr=move['type'],
                   user=attacker, category=move['category'], effectiveness=eff)
        finally:
            target.ability = queries.ability_in_force(target, env=env)

    def resolve_move(self, user: Pokemon, target: Pokemon, move, env, players, last):
        # if pkm has consumed its turn, e.g. used pursuit or has died, just pass
        if not user.turn:
            return
        user.turn = False

        user.ability = queries.ability_in_force(user, env=env)
        moldbreak = bool(hooks.ask(hooks.ABILITY_HOOKS, 'ignore_target_ability', user.ability))
        raw = bool(hooks.ask(hooks.ABILITY_HOOKS, 'ignore_stat_stages', user.ability))

        target.calc_stat(env, raw=raw, moldbreak=moldbreak)
        user.calc_stat(env, raw=bool(hooks.ask(hooks.ABILITY_HOOKS, 'ignore_stat_stages', target.ability)))

        if user.vstatus['mustrecharge'] and hooks.ask(
                hooks.VOLATILE_HOOKS, 'before_move', 'mustrecharge', self.log, user, players):
            return self._abort_move(user)

        if user.vstatus['encore']:
            overridden = hooks.ask(hooks.VOLATILE_HOOKS, 'before_move', 'encore', user, move)
            if overridden is not None:
                move = overridden

        pp_move = move

        if hooks.ask(hooks.ABILITY_HOOKS, 'before_move', user.ability, self.log, user, players):
            return self._abort_move(user)

        if user.vstatus['flinch'] and not hooks.ask(
                hooks.ABILITY_HOOKS, 'prevent_flinch', user.ability, self.log, user, players):
            hooks.ask(hooks.VOLATILE_HOOKS, 'before_move', 'flinch', self.log, user, players)
            hooks.ask(hooks.ABILITY_HOOKS, 'after_flinch', user.ability, self.log, user, env, players, boost)
            return self._abort_move(user)

        # Sleep Talk may replace the chosen move. No later check runs if this status stops it.
        if user.status:
            sleep_step = hooks.ask(hooks.ABILITY_HOOKS, 'sleep_countdown', user.ability) or 1
            result = hooks.ask(hooks.STATUS_HOOKS, 'before_move', user.status, self.log, user, move, env, players,
                               get_random_move, env.rng.uniform, sleep_step=sleep_step)
            if result is False:
                return self._abort_move(user)
            if result == 'fail':
                pp_cost = hooks.ask(hooks.ABILITY_HOOKS, 'pp_cost', target.ability) or 1
                user.loss_pp(pp_move, pp_cost)
                emit(self.log, event='fail')
                return self._abort_move(user)
            if result is not None:
                move = result

        if user.vstatus['confusion'] and hooks.ask(
                hooks.VOLATILE_HOOKS, 'before_move', 'confusion', self.log, user, target, env, players,
                env.rng.uniform, self._confusion_hit):
            return self._abort_move(user)

        if user.vstatus['attract'] and hooks.ask(
                hooks.VOLATILE_HOOKS, 'before_move', 'attract', self.log, user, target, players, env.rng.uniform):
            return self._abort_move(user)

        z_move = 'is_z_move' in move
        if user.vstatus['taunt'] and hooks.ask(
                hooks.VOLATILE_HOOKS, 'before_move', 'taunt', self.log, user, move, z_move, players):
            return self._abort_move(user)

        if user.vstatus['healblock'] and hooks.ask(
                hooks.VOLATILE_HOOKS, 'before_move', 'healblock', self.log, user, move, players):
            return self._abort_move(user)

        user.used_move = True

        # Deduct PP from the chosen move (not Sleep Talk's called move, and not continuation turns of lock/charge moves)
        if user.lock_move != pp_move['name'] and user.charge != pp_move['name']:
            pp_cost = hooks.ask(hooks.ABILITY_HOOKS, 'pp_cost', target.ability) or 1
            user.loss_pp(pp_move, pp_cost)

        if not user.choice_move and user.item:
            hooks.ask(hooks.ITEM_HOOKS, 'before_move', user.item, user, pp_move['name'])

        # check if z-move, and announce before execution
        if z_move:
            emit(self.log, actor=user, event='zmove', players=players)
            players[user.pid].use_z()

        return self._execute_move(user, target, move, env, players, last, z_move=z_move,
                                  raw=raw, moldbreak=moldbreak, record_last=True)

    def _run_called_move(self, actor: Pokemon, foe: Pokemon, called_move, env, players, last,
                         deduct_pp=False, power_mult=None):
        """Execute a move invoked by another move (Copycat, Mirror Move, Nature Power, Assist, Me First, Instruct)."""
        if self._call_depth >= 2 or not actor.alive:
            emit(self.log, event='fail')
            return None
        self._call_depth += 1
        back = AbilityBack(foe, env)
        try:
            actor.ability = queries.ability_in_force(actor, env=env)
            moldbreak = bool(hooks.ask(hooks.ABILITY_HOOKS, 'ignore_target_ability', actor.ability))
            raw = bool(hooks.ask(hooks.ABILITY_HOOKS, 'ignore_stat_stages', actor.ability))
            if deduct_pp:
                pp_cost = hooks.ask(hooks.ABILITY_HOOKS, 'pp_cost', foe.ability) or 1
                actor.loss_pp(called_move, pp_cost)
            switch = self._execute_move(actor, foe, called_move, env, players, last, z_move=False,
                                        raw=raw, moldbreak=moldbreak, record_last=deduct_pp, power_mult=power_mult)
        except BaseException:
            self._call_depth -= 1
            back.go(self)
            raise
        self._call_depth -= 1
        if switch is None:
            back.go(self)
            return None
        return switch.under(back)

    def _execute_move(self, user: Pokemon, target: Pokemon, move, env, players, last,
                      z_move=False, raw=False, moldbreak=False, record_last=True, power_mult=None):
        if not z_move and 'basePower' in move:
            sk_type = move['type']
            power = move['basePower']

            if not move.get('struggleRecoil'):
                conversion = hooks.ask(hooks.ABILITY_HOOKS, 'move_type', user.ability, sk_type, power, move)
                if conversion is not None:
                    sk_type, power = conversion

            move_conv = hooks.ask(hooks.MOVE_POINT_HOOKS, 'move_type', move['name'], env, user, sk_type, power)
            if move_conv is not None:
                sk_type, power = move_conv

            if not move.get('struggleRecoil'):
                field_conv = hooks.ask_field('move_type', env, ('pseudo',), sk_type=sk_type, power=power)
                if field_conv:
                    sk_type, power = field_conv[-1]
                if user.vstatus['electrify']:
                    elec_conv = hooks.ask(hooks.VOLATILE_HOOKS, 'move_type', 'electrify', user, sk_type, power)
                    if elec_conv is not None:
                        sk_type, power = elec_conv

            if power_mult is not None and power:
                power = int(power * power_mult)

            move = move.copy()
            move['type'] = sk_type
            move['basePower'] = power

        emit(self.log, actor=user, event='use', val=move['name'], players=players)

        if not z_move and not move.get('struggleRecoil') and move['name'] not in COPYCAT_SKIP_RECORD:
            env.last_move = move['name']

        if hooks.ask(hooks.MOVE_POINT_HOOKS, 'before_move_use', move['name'], self.log, user):
            return self._abort_move(user)

        if move['name'] in SELF_DESTRUCT_MOVES:
            if (hooks.ask(hooks.ABILITY_HOOKS, 'block_self_destruct', user.ability, self.log, user, players)
                    or hooks.ask(hooks.ABILITY_HOOKS, 'block_self_destruct', target.ability, self.log, target, players)):
                return self._abort_move(user)

        prepare = hooks.ABILITY_HOOKS['prepare_move'].get(user.ability)
        if prepare is not None:
            prepare(self.log, user, env, players, move, change_form=stance_change, change_type=change_type)

        if record_last:
            if move['name'] == user.last_move:
                user.metronome += 1
            else:
                user.metronome = 0
                user.last_move = move['name']
                env.outlet(user.last_move)

        if user.vstatus['powder'] and hooks.ask(
                hooks.VOLATILE_HOOKS, 'before_move', 'powder', self.log, user, move, env, players, damage):
            return self._abort_move(user)

        # activate effects for z-status-move
        if z_move and 'zMove' in move:
            status_effects.apply_z_status(self.log, user, env, players, move, boost=boost, heal=heal,
                                          add_vstate=add_vstate)

        # reflect status move if magic bounce/coat
        if 'reflectable' in move['flags']:
            reflect = hooks.ask(hooks.ABILITY_HOOKS, 'reflect_move', target.ability, self.log, target, players)
            if reflect or target.vstatus['magiccoat']:
                emit(self.log, actor=target, event='+magiccoat', val=move['name'], players=players)
                target = user

        # snatch steals opponent's snatchable self/team move
        if 'snatch' in move['flags'] and target is not user and target.vstatus['snatch']:
            if hooks.ask(hooks.VOLATILE_HOOKS, 'before_move', 'snatch', self.log, user, target, move, players):
                user, target = target, user

        if hooks.ask_side('before_move', env, target, log=self.log, target=target, move=move, players=players):
            return self._abort_move(user)

        if queries.priority(user, move) > 0 and move['target'] not in ('self', 'allySide', 'allyTeam', 'all'):
            if hooks.ask_field('before_priority', env, ('terrain',), log=self.log, target=target, players=players,
                               grounded=not imm_ground(target, env)):
                return self._abort_move(user)
            if hooks.ask_side('before_priority', env, target, log=self.log, target=target, players=players):
                return self._abort_move(user)

        if (queries.priority(user, move) > 0 and target is not user
                and move['target'] not in ('self', 'allySide', 'allyTeam', 'all')):
            if hooks.ask(hooks.ABILITY_HOOKS, 'before_priority', target.ability, self.log, target, players):
                return self._abort_move(user)

        gate = hooks.ask(hooks.MOVE_POINT_HOOKS, 'before_move_gate', move['name'],
                         self.log, user, target, env, players, last, transpose, use_item)
        if gate:
            return None if gate == 'hold' else self._abort_move(user)

        # Destiny Bond lasts until the user's next action (consecutive Destiny Bond already handled by its gate above)
        self._clear_destiny_bond(user)

        # Future Sight / Doom Desire store a delayed slot attack on turn 0 and deal no immediate damage (#24)
        if 'isFutureMove' in move:
            if not add_future(self.log, target, env, players, user, move['name']):
                emit(self.log, event='fail')
            return None

        # check if always suicide
        self_destruct = move.get('selfdestruct')
        attack_effects.apply_self_destruct(self.log, user, env, players, self_destruct, 'always', damage=damage)

        # check move count, e.g. triple kick
        if 'multiaccuracy' in move:
            count = move['multihit']
        else:
            count = 1

        # calc stats of both pkm. This is what the move is resolved with, so the two properties of
        # the calculation above have to hold here as well: Unaware ignores the foe's stat boosts,
        # and for the damaging move of a Mold Breaker user the target's ability stays switched off
        # (otherwise e.g. Levitate would block the move after all)
        damaging = move['category'] != 'Status'
        user.calc_stat(env, target, raw=damaging and bool(hooks.ask(hooks.ABILITY_HOOKS, 'ignore_stat_stages',
                                                                    target.ability)))
        target.calc_stat(env, user, raw=damaging and raw, moldbreak=damaging and moldbreak)

        # check the move target
        ts = hooks.ask(hooks.MOVE_POINT_HOOKS, 'targets_self', move['name'], user)
        if (ts is True) or (ts is None and move['target'] in ('self', 'allySide', 'adjacentAllyOrSelf')):
            target = user

        return self.move_hits(user, target, move, env, players, last, 0, count, self_destruct)

    def move_hits(self, user: Pokemon, target: Pokemon, move, env, players, last, i, count, self_destruct):
        """Hits ``i`` up to ``count - 1`` of a move (``resolve_move`` comes here for the first; a move
        that stopped for a switch comes back for the next ones).  Returns what ``use_move`` returns."""
        while i < count:
            # avoid multi move continuing on dead pkm
            if not target.alive and move['target'] in ['allAdjacent', 'allAdjacentFoes', 'normal']:
                if i == 0:
                    emit(self.log, event='fail')
                user.set_lock()
                break

            # check if the move is useful, and if the move hit target
            useful = self.check_useful(env, players, user, target, move, last)

            if useful == Hit:
                attack_effects.apply_self_destruct(
                    self.log, user, env, players, self_destruct, 'ifHit',
                    damage=damage, sacrifice=sacrifice if 'slotCondition' in move else None)
                hooks.ask(hooks.MOVE_POINT_HOOKS, 'before_hit_effect', move['name'],
                          self.log, user, env, players, damage)
                switch = self.effect_move(user, target, move, env, players, last)
                after = MoveFrame(AFTER_HIT, user, target, move, env, players, last, i, count, self_destruct)
                if switch is None:
                    switch = self.move_after_hit(user, target, move, env, players, last, after)
                elif isinstance(switch, UsersOwn):
                    switch = self._pivot_switch(user, target, env, players, after, baton=isinstance(switch, BatonPass))
                else:
                    # a switch the effect forces (Roar, Whirlwind): what follows the hit runs once it was made
                    switch = switch.under(
                        MoveFrame(AFTER_EFFECT, user, target, move, env, players, last, i, count, self_destruct))
                if switch is not None:
                    return switch

            elif useful == Miss:
                emit(self.log, actor=target, event='avoid', players=players)
                # attack miss penalty
                user.multi_count = 0
                user.set_lock()

            elif useful == NoEffect:
                emit(self.log, actor=target, event='0effect', players=players)
                user.set_lock()
                break

            # attack protected
            elif useful == NoLog:
                user.set_lock()
                break

            if useful != Hit:
                hooks.ask(hooks.MOVE_POINT_HOOKS, 'on_miss', move['name'], self.log, user, env, players, damage)
            i += 1
        return None

    def _pivot_switch(self, user: Pokemon, target: Pokemon, env, players, after, baton=False):
        """User self-switch (U-turn, Volt Switch, Baton Pass, Parting Shot), checking foe's Pursuit first."""
        foe = target if target is not user else players[1 - user.pid].get_pivot()
        if foe.next_move and foe.next_move['name'] == 'Pursuit' and foe.turn:
            pursuit = self.use_move(foe, user, foe.next_move, env, players, True)
            if pursuit is not None:
                return pursuit.under(PursuitTail(user, foe, after, baton=baton))
        if user.alive and not players[foe.pid].lose():
            # The pivot that ended the battle stays on the field: a hit that took the foe's last
            # Pokemon down decides the game before the user gives way (U-turn, Volt Switch, Baton
            # Pass, Parting Shot), and nothing comes in to meet (Intimidate, Trace).
            # The move is over and the user is replaced: what comes in (Intimidate,
            # Trace) and the player choosing it must meet the foe's real ability, not
            # the one Mold Breaker ignored.  (Not when the foe's Emergency Exit sends
            # the foe out over this move: UsersOwn.)
            foe.ability = queries.ability_in_force(foe, env=env)
            return (BatonPass if baton else UsersOwn)(user.pid, after)
        return None

    def _random_phaze(self, env, players, victim_pid):
        """Force ``players[victim_pid]`` onto a random alive bench Pokemon (pending issue 103).

        Returns True when a bench Pokemon was dragged in and False when no other alive bench Pokemon exists.
        """
        victim = players[victim_pid]
        foe = players[1 - victim_pid].get_pivot()
        bench = [i for i in range(len(victim.pkms)) if victim.alive[i] and i != victim.pivot]
        if not bench:
            return False
        foe.ability = queries.ability_in_force(foe, env=env)
        picked = env.rng.choice(bench)
        old = victim.get_pivot() if victim.pivot >= 0 else None
        emit(self.log, actor=victim, event='switch', val=victim.pkms[picked].name, players=players)
        mon_switch(self.log, victim.pkms[picked], env, players, old, foe, boton=False)
        victim.pivot = picked
        self.switch_on(players, env)
        return True

    def move_after_hit(self, user: Pokemon, target: Pokemon, move, env, players, last, after):
        """What follows the effect of a hit: the switch an item or the move itself forces.

        Returns that switch (``engine.turn.Switch``), with ``after``: where the move goes on once
        it was made; None when the hit forces none.
        """
        # handle switch after move effect (Eject Button / Red Card only on damaging hits while target stays active)
        item_switch = (
            hooks.ask(hooks.ITEM_HOOKS, 'after_hit_switch', target.item,
                      self.log, user, target, env, players, use_item, can_force_switch)
            if (move['category'] != 'Status' and target.item and target.alive
                and players[target.pid].get_pivot() is target)
            else None)
        if item_switch is not None:
            if not item_switch:
                return None
            if item_switch[0] == 'phaze':
                self._random_phaze(env, players, item_switch[1])
                return None
            return Switch(item_switch[0], after)

        move_switch = hooks.ask(hooks.MOVE_POINT_HOOKS, 'after_hit_switch', move['name'])
        if move_switch in ('pivot', 'baton'):
            return self._pivot_switch(user, target, env, players, after, baton=(move_switch == 'baton'))

        elif move_switch == 'phaze':
            if can_force_switch(self.log, target, env, players) and target.alive:
                self._random_phaze(env, players, target.pid)
        return None

    def effect_move(self, user: Pokemon, target: Pokemon, move, env, players, last):
        """The effect of a hit that landed.  Returns the switch the effect forces inside the turn
        (``engine.turn.Switch``: Roar, Whirlwind) or None."""
        ctg = move['category']
        if ctg != 'Status':

            hooks.ask(hooks.MOVE_POINT_HOOKS, 'before_hits', move['name'],
                      self.log, user, target, env, players, move)

            hit_powers = hooks.ask(hooks.MOVE_POINT_HOOKS, 'hit_powers', move['name'], user, players)
            if hit_powers is not None:
                if not hit_powers:
                    emit(self.log, event='fail')
                    return None
                count = len(hit_powers)
                second_hit = None
            else:
                count = attack_effects.apply_hit_count(move, user, env.rng.choices)
                second_hit = hooks.ask(hooks.ABILITY_HOOKS, 'extra_hit', user.ability, move)
                if second_hit is not None:
                    count = 2

            total_damage = 0
            dealt_total = 0
            dmg = 0
            sheer_force_active = bool(
                hooks.ask(hooks.ABILITY_HOOKS, 'remove_secondary_effects', user.ability)
                and (move.get('secondary') or move.get('secondaries')))
            for hit_idx in range(count):
                if hit_idx > 0 and second_hit is not None:
                    # Recalculate stats between Parental Bond hits so hit-1 boosts/drops apply to hit 2
                    moldbreak = bool(hooks.ask(hooks.ABILITY_HOOKS, 'ignore_target_ability', user.ability))
                    raw = bool(hooks.ask(hooks.ABILITY_HOOKS, 'ignore_stat_stages', user.ability))
                    user.calc_stat(env, target, raw=bool(hooks.ask(hooks.ABILITY_HOOKS, 'ignore_stat_stages',
                                                                   target.ability)))
                    target.calc_stat(env, user, raw=raw, moldbreak=moldbreak)
                hit_move = dict(move, basePower=hit_powers[hit_idx]) if hit_powers is not None else move
                dmg = self.calc_dmg(user, target, hit_move, env, players, last)
                if hit_idx > 0 and second_hit is not None and queries.fixed_damage(user, target, hit_move) is None:
                    dmg = max(1, int(dmg * second_hit))
                eff = 1 if queries.fixed_damage(user, target, hit_move) is not None else calc_type_buff(hit_move, target, env)
                dmg = damage(self.log, target, env, players, val=dmg, perc=False, attr=hit_move['type'], user=user, category=ctg,
                             suppress_exit=sheer_force_active, effectiveness=eff)
                if type(dmg) is int and dmg != 0:
                    dealt_total += abs(dmg)
                # if attack didn't effect target body, dmg < 0 (Substitute)
                # Q: Why not 0?
                # A: Endure/Disguise etc. deals 0 dmg, but effect still work
                if dmg >= 0:
                    total_damage += dmg
                    if 'contact' in move['flags']:
                        attack_effects.apply_contact(
                            self.log, user, target, env, players,
                            damage=damage, boost=boost, add_vstate=add_vstate, add_status=add_status,
                            toss=env.rng.uniform, lose_item=lose_item)

                    hooks.ask(hooks.MOVE_POINT_HOOKS, 'on_hit', move['name'],
                              self.log, user, target, env, players, add_vstate, cure_status, lose_item)

                    hooks.ask(hooks.ABILITY_HOOKS, 'item_after_hit', user.ability,
                              self.log, user, target, env, players, lose_item)

                    hooks.ask(hooks.ABILITY_HOOKS, 'after_hit_by_move', target.ability,
                              self.log, user, target, env, players, move, env.rng.uniform, add_vstate)

                if second_hit is not None and user.alive:
                    attack_effects.apply_secondaries(
                        self.log, user, target, env, players, move, dmg,
                        add_status=add_status, add_vstate=add_vstate, boost=boost,
                        choices=env.rng.choices, toss=env.rng.uniform, roll_int=env.rng.randint)

                if not target.alive or (second_hit is not None and not user.alive):
                    break

            if second_hit is None:
                attack_effects.apply_secondaries(
                    self.log, user, target, env, players, move, dmg,
                    add_status=add_status, add_vstate=add_vstate, boost=boost,
                    choices=env.rng.choices, toss=env.rng.uniform, roll_int=env.rng.randint)

            attack_effects.apply_drain(self.log, user, target, env, players, move, dealt_total, heal=heal)
            attack_effects.apply_recoil(self.log, user, env, players, move, dealt_total, damage=damage)

            if user.item:
                hooks.ask(hooks.ITEM_HOOKS, 'after_move_damage', user.item, self.log, user, env, players, damage)

            hooks.ask(hooks.MOVE_POINT_HOOKS, 'after_attack', move['name'],
                      self.log, user, target, env, players, move,
                      add_vstate=add_vstate, cure_status=cure_status, change_type=change_type,
                      lose_item=lose_item, toss=env.rng.uniform, boost=boost)

            if user.item:
                hooks.ask(hooks.ITEM_HOOKS, 'after_move_heal', user.item, self.log, user, env, players,
                          total_damage, heal)

            hooks.ask(hooks.MOVE_POINT_HOOKS, 'after_attack_item', move['name'],
                      self.log, user, target, env, players, change_type, lose_item)

        # status move
        else:
            status_effects.apply_status_fields(self.log, user, target, env, players, move,
                                               boost=boost, add_status=add_status, add_vstate=add_vstate)
            def _resist_type(move_name, current_types):
                key = move_to_key(move_name)
                if key not in Moves:
                    return None
                return gen_def_type(Moves[key]['type'], exclude=current_types, rng=env.rng)

            def _lookup_move(move_name):
                key = move_to_key(move_name)
                return Moves.get(key)

            def _call_move(actor, foe, called, deduct_pp=False, power_mult=None):
                return self._run_called_move(actor, foe, called, env, players, last,
                                             deduct_pp=deduct_pp, power_mult=power_mult)

            def _sound_blocked(mon):
                return bool(mon.ability and hooks.ask(hooks.ABILITY_HOOKS, 'block_by_move_flag',
                                                      mon.ability, move['flags']))

            handled = hooks.ask_move(
                move['name'], log=self.log, user=user, target=target, env=env, players=players, move=move,
                last=last, damage=damage, heal=heal, boost=boost, add_status=add_status, add_vstate=add_vstate,
                cure_status=cure_status, lose_item=lose_item, change_type=change_type,
                can_force_switch=can_force_switch, set_ability=set_ability, resist_type=_resist_type,
                keeps_item=queries.keeps_item, choice=env.rng.choice, lookup_move=_lookup_move,
                call_move=_call_move, item_in_force=queries.item_in_force, sound_blocked=_sound_blocked)
            if isinstance(handled, Switch):
                return handled
            if isinstance(handled, tuple):
                if handled[0] == 'phaze':
                    if not self._random_phaze(env, players, handled[1]):
                        emit(self.log, event='fail')
                    return None
                if handled[0] == 'switch':
                    return Switch(handled[1])
                if handled[0] == 'pivot':
                    return UsersOwn(handled[1])
            if handled is None:
                if 'heal' in move:
                    status_effects.apply_generic_heal(self.log, target, env, players, move, heal=heal)

        # contact move
        # TODO: Multi-count move should judge each time!

    def _confusion_hit(self, user, target, env, players):
        # Unaware only concerns the exchange with the foe. Self-damage uses the user's boosts.
        user.calc_stat(env, target)
        dmg = self.calc_dmg(user, user, move=Moves['ConfusionHit'], env=env, players=players, last=False)
        # Direct: the games deal the self-hit as a move's damage, which Magic Guard does not turn away
        # (Pokémon Showdown's ``confused`` condition is dealt as a Move; Bulbapedia: "does not prevent
        # confusion damage").
        damage(self.log, user, env, players, dmg, suppress_exit=True, direct=True)

    def check_useful(self, env, players, user, target, move, last):
        """Whether ``move`` of ``user`` reaches ``target`` on this hit: ``Hit`` (the hit goes on), ``Miss``,
        ``NoEffect`` (the target turns it away), ``Onhold`` (the first turn of a charge move) or ``NoLog``
        (a protect).  What is asked of the battle is in ``engine/queries.py`` (``always_hits``,
        ``turned_away``, ``accuracy``) and nothing is changed there; what changes the battle happens here:
        the charge and the move off the field going on, the protect, what the target's ability does about a
        move it turns away, and the roll of the accuracy."""
        sk_name = move['name']

        if attack_effects.apply_charge_and_off_field(self.log, user, env, players, move, use_item=use_item):
            return Onhold

        # check protect
        if target.protect_move:
            env.outlet('move',target.protect_move)
            if target is not user and 'protect' in move['flags']:
                if hooks.ask(hooks.MOVE_POINT_HOOKS, 'break_protect', sk_name, self.log, user, target, players):
                    pass
                elif 'is_z_move' in move:
                    emit(self.log, actor=user, event='zprotect', players=players)
                else:
                    emit(self.log, actor=target, event='+protect', players=players)
                    user.off_field = None
                    if 'contact' in move['flags']:
                        hooks.ask(hooks.VOLATILE_HOOKS, 'protect_contact', target.protect_move,
                                  self.log, user, env, players, add_status, damage, boost)
                    return NoLog

        always_hit = queries.always_hits(user, target)

        # what turns the move away (off the field, a type, an ability), and what the ability does about it
        turned_away = queries.turned_away(user, target, move, env, always_hit)
        if turned_away is not None:
            return self._turned_away(turned_away, target, env, players)

        # No Guard / Lock-On / Mind Reader: bypass accuracy check (pending issues 30 & 40 fixed)
        if always_hit:
            return Hit

        # accuracy
        final_acc = queries.accuracy(user, target, move, env, last)
        if final_acc is None or final_acc >= 1:
            return Hit
        return env.rng.choices([0, 1], [final_acc, 1 - final_acc])[0]

    def _turned_away(self, turned_away, target, env, players):
        """A move that cannot reach its target (``engine/queries.py: turned_away`` names why): what the
        target's ability does about it is done here, and the ability is told of as it was told: before
        what it does, or after it (Dry Skin heals first)."""
        if turned_away.why == 'weather' and turned_away.does:
            emit(self.log, event=turned_away.does)
            return NoLog
        if turned_away.ability is not None and turned_away.tells_first:
            emit(self.log, actor=target, event=turned_away.ability, type=logType.ability, players=players)
        if turned_away.does == 'heal':
            heal(self.log, target, env, players, perc=1 / 4)
        elif turned_away.does == 'boost':
            boost(self.log, target, env, players, turned_away.stat, 1)
        elif turned_away.does == 'flash_fire':
            target.flash_fire = True
        if turned_away.ability is not None and not turned_away.tells_first:
            emit(self.log, actor=target, event=turned_away.ability, type=logType.ability, players=players)
        return NoEffect

    def calc_dmg(self, user, target, move, env, players, last):
        """The damage of one hit of ``move``.  ``engine/queries.py: damage`` says what the hit is made of
        and changes nothing; what the hit tells the log, draws and uses up is done here, as it was: the
        effectiveness is told of, the critical hit is drawn (and never lands on Shell Armor or Battle
        Armor), the items the hit uses up are used up (a gem; a berry that weakens the hit, told of
        first), and one of the sixteen discrete rolls (85..100 / 100) is drawn."""
        asked = queries.damage(user, target, move, env, last)
        if asked.fixed is not None:
            return asked.fixed
        if asked.type_buff > 1:
            emit(self.log, event='effect')
        if asked.type_buff < 1:
            emit(self.log, event='neffect')
        crit = env.rng.choices([asked.crit, 1], [asked.crit_rate, 1 - asked.crit_rate])[0]
        if hooks.ask(hooks.ABILITY_HOOKS, 'block_critical_hit', target.ability):
            crit = 1
        if crit > 1:
            emit(self.log, event='ct')
        for pkm, item in asked.spends:
            if pkm is not user:
                emit(self.log, actor=pkm, event=item, players=players)
                use_item(self.log, pkm, env, players, add_log=False)
            else:
                use_item(self.log, pkm, env, players)
        return asked.roll(crit, env.rng.choice(DAMAGE_ROLLS) / 100)


if __name__ == '__main__':
    # the stand-alone demo; the module proper imports nothing of the players and the logs
    # (they live above the engine)
    from ai.players import Player
    from session.log import BattleLog

    log = BattleLog()
    utils = Utils(log)
    env = Env()
    player = Player()
    pkms1 = read_team()
    pkms2 = read_team()
    for pkm in pkms1 + pkms2:
        pkm.setup(0, player.pid)
    env = Env()

    utils.step_turn_pkm(env=env, players=[player, player], pkms=[pkms1[2], pkms2[5]],
                        moves=['gigadrain', 'shadowball'])
