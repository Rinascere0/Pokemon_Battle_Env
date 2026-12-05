import copy

from data.moves import Moves

from lib.functions import *
from lib.read_team import *
from lib.const import *

from engine.turn import AFTER_EFFECT, AFTER_HIT, AbilityBack, MoveFrame, PursuitTail, Switch, SwitchTail, TurnFlow, UsersOwn
from main.player import Player
from main.env import Env
from main.log import BattleLog
from engine.events import emit
from engine import queries
from engine.mon import (add_future, add_status, add_vstate, boost, can_force_switch, change_type, cure_status,
                        damage, finish_turn, get_random_move, heal, lose_item, set_ability, stance_change,
                        transpose, use_item)

import math

Hit, Miss, NoEffect, Onhold, NoLog = 0, 1, 2, 3, 4


class Utils:
    def __init__(self, log):
        self.log = log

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

    def step_turn(self, game, env, players, moves):
        """One turn of a battle, from what both sides chose to the end of the turn.

        The turn is ``engine.turn.TurnFlow``'s (the one place the flow is written): this plays it
        through and answers on the spot, with ``game.call_switch``, every switch the engine
        forces inside it.  That is for the tests of the engine (the strategy AI's simulations
        drive a flow of their own, a request at a time; ``BattleEnv`` and ``Game.mainloop`` drive
        theirs the same way).  ``moves`` are as the players hand them in (a Z move is converted
        by the flow).
        Returns ``(done, to_switch)``: whether a side lost, and the players that have to send in
        another Pokemon.
        """
        return TurnFlow(game, env, players, utils=self).play(
            list(zip(players, moves)), lambda player: game.call_switch(player))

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
    def check_switch(self, env, players, moves=[None, None], check=True):
        done = False
        to_switch = []
        for pid, (player, move) in enumerate(zip(players, moves)):
            foe = players[1 - pid].get_pivot()
            # handle switches after the end of turn
            if move:
                pivot = move['item']
                if pivot == player.pivot:
                    continue
                player.switch(env, pivot, foe, not check)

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
        for pid, player in enumerate(players):
            user = player.get_pivot()
            target = players[1 - pid].get_pivot()

            env.outlet('switch_on', user.name, user.activate)
            # activate abilities
            if user.activate:
                env.outlet(user.ability, user.ability == 'trace')
                if user.ability == 'Imposter':      # was misspelt "Transposer": no Pokemon has that
                    emit(self.log, actor=user, event=user.ability, type=logType.ability, players=seats)
                    transpose(self.log, user, env, seats, target)
                if user.ability == 'Trace':
                    # the foe's real ability: its ability may be switched off (None) while a Mold
                    # Breaker move is resolved, and switches do happen during a move (e.g. U-turn)
                    emit(self.log, actor=user, event='Trace', type=logType.ability, players=seats)
                    emit(self.log, actor=user, event='+trace', val=target.current_ability, players=seats)
                    set_ability(self.log, user, env, seats, move=None, sub=target.current_ability)

                if user.ability == 'Anticipation':
                    for move in target.move_infos:
                        if calc_type_buff(move, user) > 1 or 'ohko' in move:
                            emit(self.log, actor=user, event='anticipate', type=logType.ability, players=seats)
                            break

                if user.ability == 'Frisk':
                    if target.item:
                        emit(self.log, actor=user, event='Frisk', type=logType.ability, players=seats)
                        emit(self.log, actor=user, event='identify', val=target.item, players=seats)

                if user.ability == 'Mold Breaker':
                    emit(self.log, actor=user, event='Mold Breaker', type=logType.ability, players=seats)
                    emit(self.log, actor=user, event='+moldbreaker', players=seats)

                if user.ability == 'Pressure':
                    emit(self.log, actor=user, event='Pressure', type=logType.ability, players=seats)
                    emit(self.log, actor=user, event='+pressure', players=seats)

                if user.ability == 'Unnerve':
                    emit(self.log, actor=user, event='Unnerve', type=logType.ability, players=seats)
                    emit(self.log, actor=user, event='+unnerve', players=seats)

                if user.ability == 'Drizzle':
                    emit(self.log, actor=user, event=user.ability, type=logType.ability, players=seats)
                    env.set_weather(weather='RainDance', item=user.item, log=self.log)

                if user.ability == 'Drought':
                    emit(self.log, actor=user, event=user.ability, type=logType.ability, players=seats)
                    env.set_weather(weather='sunnyday', item=user.item, log=self.log)

                if user.ability == 'Snow Warning':
                    emit(self.log, actor=user, event=user.ability, type=logType.ability, players=seats)
                    env.set_weather(weather='hail', item=user.item, log=self.log)

                if user.ability == 'Sand Stream':
                    emit(self.log, actor=user, event=user.ability, type=logType.ability, players=seats)
                    env.set_weather(weather='Sandstorm', item=user.item, log=self.log)

                if user.ability == 'Electric Surge':
                    emit(self.log, actor=user, event=user.ability, type=logType.ability, players=seats)
                    env.set_terrain(terrain='electricterrain', item=user.item, log=self.log)

                if user.ability == 'Grassy Surge':
                    emit(self.log, actor=user, event=user.ability, type=logType.ability, players=seats)
                    env.set_terrain(terrain='grassyterrain', item=user.item, log=self.log)

                if user.ability == 'Misty Surge':
                    emit(self.log, actor=user, event=user.ability, type=logType.ability, players=seats)
                    env.set_terrain(terrain='mistyterrain', item=user.item, log=self.log)

                if user.ability == 'Psychic Surge':
                    emit(self.log, actor=user, event=user.ability, type=logType.ability, players=seats)
                    env.set_terrain(terrain='psychicterrain', item=user.item, log=self.log)

                if user.ability == 'Download':
                    emit(self.log, actor=user, event='download', type=logType.ability, players=seats)
                    if target.Def > target.SpD:
                        boost(self.log, user, env, seats, 'spa', 1)
                    else:
                        boost(self.log, user, env, seats, 'atk', 1)

                if user.ability == 'Intimidate':
                    emit(self.log, actor=user, event='intimidate', type=logType.ability, players=seats)
                    boost(self.log, target, env, seats, 'atk', -1, src=user)
                    if target.item == 'Adrenaline Orb':
                        use_item(self.log, target, env, seats)
                        boost(self.log, target, env, seats, 'spe', 1)

                if user.ability in ('Cloud Nine', 'Air Lock', 'Fairy Aura', 'Dark Aura'):
                    emit(self.log, actor=user, event=user.ability, type=logType.ability, players=seats)

            # show switch on prompts and use items
            if user.switch_on:
                if user.item is 'Air Balloon':
                    emit(self.log, actor=user, event='balloon', players=seats)

                if user.item == 'Electric Seed' and env.terrain == 'electricterrain' or user.item == 'Grassy Seed' and env.terrain == 'grassyterrain':
                    emit(self.log, actor=user, event='use item', players=seats)
                    use_item(self.log, user, env, seats)
                    boost(self.log, user, env, seats, 'def', 1)

                if user.item == 'Psychic Seed' and env.terrain == 'psychicterrain' or user.item == 'Misty Seed' and env.terrain == 'mistyterrain':
                    emit(self.log, actor=user, event='use item', players=seats)
                    use_item(self.log, user, env, seats)
                    boost(self.log, user, env, seats, 'spd', 1)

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
        back = AbilityBack(target)
        try:
            switch = self.resolve_move(user, target, move, env, players, last)
        except BaseException:
            back.go(self)
            raise
        if switch is None:
            back.go(self)
            return None
        return switch.under(back)

    def resolve_move(self, user: Pokemon, target: Pokemon, move, env, players, last):
        # if pkm has consumed its turn, e.g. used pursuit or has died, just pass
        if not user.turn:
            return
        user.turn = False

        user.ability = user.current_ability
        moldbreak = user.ability in ['Mold Breaker', 'Teravolt', 'Turboblaze']
        raw = user.ability == 'Unaware'

        target.calc_stat(env, raw=raw, moldbreak=moldbreak)
        user.calc_stat(env, raw=target.ability == 'Unaware')

        # check if pkm is flinched
        if user.vstatus['flinch']:
            if user.ability == 'Inner Focus':
                emit(self.log, actor=user, event=user.ability, type=logType.ability, players=players)
            else:
                emit(self.log, actor=user, event='+flinch', players=players)
                if user.ability == 'Steadfast':
                    emit(self.log, actor=user, event='Steadfast', type=logType.ability, players=players)
                    boost(self.log, user, env, players, 'spe', 1)
                return

        # check if pkm is asleep, and step the status
        if user.status is 'slp':
            if user.status_turn > 0:
                emit(self.log, actor=user, event='+slp', players=players)
                user.status_turn -= 1
                if move['name'] == 'Sleep Talk':
                    emit(self.log, actor=user, event='use', val='Sleep Talk', players=players)
                    move = get_random_move(self.log, user, env, players, neq='Sleep Talk')
                else:
                    return
            else:
                emit(self.log, actor=user, event='-slp', players=players)
                user.status = None
                user.vstatus['nightmare'] = 0

        # check if pkm is frozen, and step the status
        if user.status is 'frz':
            if move['name'] in ['Fusion Flare', 'Flare Blitz', 'Flame Wheel', 'Scald', 'Steam Eruption', 'Burn Up',
                                'Sacred Fire']:
                emit(self.log, actor=user, event='-frz', players=players)
            if env.rng.uniform(0, 1) <= 0.2:
                emit(self.log, actor=user, event='-frz', players=players)
                user.status = None
            else:
                emit(self.log, actor=user, event='+frz', players=players)
                return

        # check if pkm is paralysed
        if user.status is 'par':
            if env.rng.uniform(0, 1) <= 0.25:
                emit(self.log, actor=user, event='+par', players=players)
                return

        # check if pkm is confused, and step the vstatus
        if user.vstatus['confusion']:
            if env.rng.uniform(0, 1) <= 0.3:
                emit(self.log, actor=user, event='+confusion', players=players)
                # it hits itself with its own boosted stats: Unaware only concerns the exchange
                # with the foe (calc_stat above may have left the user's stats without boosts)
                user.calc_stat(env, target)
                dmg = self.calc_dmg(user, user, move=Moves['ConfusionHit'], env=env, players=players, last=False)
                damage(self.log, user, env, players, dmg)
                return

        # check if pkm is taunted before using move
        z_move = 'is_z_move' in move
        if user.vstatus['taunt']:
            if move['category'] == 'Status' and not z_move:
                emit(self.log, actor=user, event='+taunt', val=move['name'], players=players)
                return

        user.used_move = True

        # lose pp
        if target.ability == 'Pressure':
            user.loss_pp(move, 2)
        else:
            user.loss_pp(move, 1)

        if not user.choice_move and user.item in ['Choice Band', 'Choice Scarf', 'Choice Specs']:
            user.choice_move = move['name']

        # check if z-move, and transform move_name and power for attack move
        if z_move:
            emit(self.log, actor=user, event='zmove', players=players)
            players[user.pid].use_z()
        elif 'basePower' in move:
            sk_type = move['type']
            power = move['basePower']

            if user.ability == 'Aerilate' and sk_type == 'Normal':
                sk_type = 'Flying'
                power *= 1.2
            if user.ability == 'Galvanize' and sk_type == 'Normal':
                sk_type = 'Electric'
                power *= 1.2
            if user.ability == 'Refrigerate' and sk_type == 'Normal':
                sk_type = 'Ice'
                power *= 1.2
            if user.ability == 'Pixilate' and sk_type == 'Normal':
                sk_type = 'Fairy'
                power *= 1.2
            if user.ability == 'Normalize':
                sk_type = 'Normal'
                sk_type *= 1.2
            if user.ability == 'Liquid Voice' and 'sound' in move['flags']:
                sk_type = 'Water'

            if move['name'] == 'Weather Ball':
                if env.weather is 'hail':
                    sk_type = 'Ice'
                elif env.weather is 'sunnyday':
                    sk_type = 'Fire'
                elif env.weather is 'RainDance':
                    sk_type = 'Water'
                elif env.weather is 'Sandstorm':
                    sk_type = 'Rock'
                if sk_type != 'Normal':
                    power = 100

            if move['name'] == 'Nature Gift':
                if user.item in nature_gift:
                    real_move = nature_gift[user.item]
                    sk_type = real_move['attr']
                    power = real_move['pow']

            move = copy.deepcopy(move)
            move['type'] = sk_type
            move['basePower'] = power

        emit(self.log, actor=user, event='use', val=move['name'], players=players)

        if move['name'] == 'Burn Up' and 'Fire' not in user.attr:
            emit(self.log, event='fail')
            return

        if move['name'] in ['Mind Blown', 'Explosion', 'Self-Destruct']:
            if user.ability == 'Damp':
                emit(self.log, actor=user, event=user.ability, type=logType.ability, players=players)
                emit(self.log, event='fail')
                return
            if target.ability == 'Damp':
                emit(self.log, actor=target, event=target.ability, type=logType.ability, players=players)
                emit(self.log, event='fail')
                return

        if user.ability == 'Stance Change' and (
                move['name'] == 'King\'s Shield' and user.name == 'Aegislash-Blade' or move[
            'category'] != 'Status' and user.name == 'Aegislash'):
            stance_change(self.log, user, env, players)

        if user.ability == 'Protean':
            emit(self.log, actor=user, event='Protean', type=logType.ability, players=players)
            change_type(self.log, user, env, players, move['type'])

        if move['name'] == user.last_move:
            user.metronome += 1
        else:
            user.metronome = 0
            user.last_move = move['name']
            env.outlet(user.last_move)

        # activate effects for z-status-move
        if z_move and 'zMove' in move:
            if 'effect' in move['zMove']:
                effect = move['zMove']['effect']
                if effect == 'crit2':
                    boost(self.log, user, env, players, 'ct', 2, z_move=True)
                elif effect == 'clearnegativeboost':
                    user.reset_stat_lv(nega=True)
                elif effect == 'heal':
                    heal(self.log, user, env, players, perc=100)
                elif effect == 'healreplacement':
                    env.get_slotcond(user)['heal'] = True     # read when the next Pokemon comes in
                elif effect == 'redirect':
                    add_vstate(self.log, user, env, players, 'followme')
                elif effect == 'curse':
                    if 'Ghost' in user.attr:
                        heal(self.log, user, env, players, perc=100)
                    else:
                        boost(self.log, user, env, players, 'atk', 1)
            elif 'boost' in move['zMove']:
                boosts = move['zMove']['boost']
                for stat, lv in boosts.items():
                    boost(self.log, user, env, players, stat, lv, z_move=True)

        # reflect status move if magic bounce/coat
        if 'reflectable' in move['flags']:
            reflect = False
            if target.ability == 'Magic Bounce':
                emit(self.log, actor=target, event=target.ability, type=logType.ability, players=players)
                reflect = True
            if reflect or target.vstatus['magiccoat']:
                emit(self.log, actor=target, event='+magiccoat', val=move['name'], players=players)
                target = user

        if move['target'] == 'common' and env.get_sidecond(target)['craftyshield']:
            emit(self.log, actor=target, event='+craftyshield', players=players)
            return

        if move['priority'] and move['target'] not in ['self', 'allySide']:
            if env.terrain == 'psychicterrain':
                emit(self.log, actor=target, event='+psychicterrain', players=players)
                return
            if env.get_sidecond(target)['quickguard']:
                emit(self.log, actor=target, event='+quickguard', players=players)
                return

        if move['name'] == 'Natural Gift' and user.item not in nature_gift:
            emit(self.log, event='fail')

        if move['name'] == 'Sleep Talk' and user.status != Status.Sleep:
            emit(self.log, event='fail')

        if move['name'] == 'Splash':
            emit(self.log, event='splash')
            return

        if move['name'] in ['Celebrate', 'Happy Hour']:
            return

        if move['name'] == 'Transform':
            transpose(self.log, user, env, players, target)
            return

        if move['name'] in ['Fake Out', 'First Impression'] and not user.switch_on:
            emit(self.log, event='fail')
            return

        # check if sucker is useful
        if move['name'] == 'Sucker Punch':
            if last or target.next_move and target.next_move['category'] == 'Status':
                emit(self.log, event='fail')
                return

        # check if always suicide
        self_destruct = None
        if 'selfdestruct' in move:
            self_destruct = move['selfdestruct']
            if self_destruct == 'always':
                damage(self.log, user, env, players, 0, 100)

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
        user.calc_stat(env, target, raw=damaging and target.ability == 'Unaware')
        target.calc_stat(env, user, raw=damaging and raw, moldbreak=damaging and moldbreak)

        # check the move target
        if move['target'] in ['self', 'allySide']:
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
                break

            # check if the move is useful, and if the move hit target
            useful = self.check_useful(env, players, user, target, move, last)

            if useful == Hit:
                if self_destruct == 'ifHit':
                    damage(self.log, user, env, players, 0, 100)
                if move['name'] == 'Mind Blown':
                    damage(self.log, user, env, players, perc=50)
                switch = self.effect_move(user, target, move, env, players, last)
                after = MoveFrame(AFTER_HIT, user, target, move, env, players, last, i, count, self_destruct)
                if switch is None:
                    switch = self.move_after_hit(user, target, move, env, players, last, after)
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

            elif useful == NoEffect:
                emit(self.log, actor=target, event='0effect', players=players)
                user.set_lock()
                break

            # attack protected
            elif useful == NoLog:
                user.set_lock()
                break

            if useful != Hit:
                if move['name'] in ['Jump Kick', 'High Jump Kick']:
                    emit(self.log, actor=user, event='drop', players=players)
                    damage(self.log, user, env, players, 0, 1 / 2)
            i += 1
        return None

    def move_after_hit(self, user: Pokemon, target: Pokemon, move, env, players, last, after):
        """What follows the effect of a hit: the switch an item or the move itself forces.

        Returns that switch (``engine.turn.Switch``), with ``after``: where the move goes on once
        it was made; None when the hit forces none.
        """
        # handle switch after move effect
        if target.item == 'Eject Button':
            use_item(self.log, target, env, players)
            if target.alive:
                return Switch(target.pid, after)

        # switch if not opponent eject button
        # TODO: Actually could only switch when opponent didn't switch during the move
        elif target.item == 'Red Card':
            use_item(self.log, target, env, players)
            if can_force_switch(self.log, user, env, players) and user.alive:
                target.ability = target.current_ability       # Mold Breaker is over, see U-turn
                return Switch(user.pid, after)

        elif move['name'] in ['U-turn', 'Volt Switch', 'Boton Pass']:
            if target.next_move and target.next_move['name'] == 'Pursuit' and target.turn:
                pursuit = self.use_move(target, user, target.next_move, env, players, True)
                if pursuit is not None:
                    return pursuit.under(PursuitTail(user, target, after))
            if user.alive:
                # The move is over and the user is replaced: what comes in (Intimidate,
                # Trace) and the player choosing it must meet the foe's real ability, not
                # the one Mold Breaker ignored.  (Not when the foe's Emergency Exit sends
                # the foe out over this move: UsersOwn.)
                target.ability = target.current_ability
                return UsersOwn(user.pid, after)

        elif move['name'] in ['Dragon Tail', 'Circle Throw']:
            if can_force_switch(self.log, target, env, players) and target.alive:
                return Switch(target.pid, after)
        return None

    def effect_move(self, user: Pokemon, target: Pokemon, move, env, players, last):
        """The effect of a hit that landed.  Returns the switch the effect forces inside the turn
        (``engine.turn.Switch``: Roar, Whirlwind) or None."""
        ctg = move['category']
        if ctg != 'Status':

            if 'isFutureMove' in move:
                add_future(self.log, target, env, players, user, move['name'])

            if move['name'] in ['Rollout', 'Ice Ball']:
                user.set_lock(move['name'])

            count = 1
            if 'multihit' in move and 'multiaccuracy' not in move:
                count = move['multihit']
                if user.ability == 'Skill Link':
                    count = 5
                if user.name == 'Greninja-Ash' and move['name'] == 'Water Shuriken':
                    count = 3
                elif type(count) is list:
                    count = env.rng.choices([2, 3, 4, 5], [1 / 3, 1 / 3, 1 / 6, 1 / 6])[0]

            target_sidecond = env.get_sidecond(target)
            if move['name'] in ['Psychic Fangs', 'Brick Break']:
                for wall in ['lightscreen', 'reflect', 'auroraveil']:
                    if target_sidecond[wall]:
                        emit(self.log, actor=players[target.pid], event='--' + wall)
                    target_sidecond[wall] = 0

            total_damage = 0
            for _ in range(count):
                dmg = self.calc_dmg(user, target, move, env, players, last)
                dmg = damage(self.log, target, env, players, val=dmg, perc=False, attr='NoAttr', user=user, category=ctg)
                # if attack didn't effect target body, dmg=-1
                # Q: Why not 0?
                # A: Endure/Disguise etc. deals 0 dmg, but effect still work
                if dmg >= 0:
                    total_damage += dmg
                    if 'contact' in move['flags']:

                        if target.ability == 'Mummy':
                            emit(self.log, actor=target, event=target.ability, type=logType.ability, players=players)
                            user.current_ability = 'Mummy'
                            user.ability = 'Mummy'

                        if target.ability in ['Iron Barbs', 'Rough Skin']:
                            emit(self.log, actor=target, event=target.ability, type=logType.ability, players=players)
                            damage(self.log, user, env, players, 0, perc=1 / 8)

                        if target.item == 'Rocky Helmet':
                            emit(self.log, actor=user, event='rockyhelmet', players=players)
                            damage(self.log, user, env, players, 0, perc=1 / 6)

                        if target.ability == 'Aftermath' and not target.alive:
                            emit(self.log, actor=target, event=target.ability, type=logType.ability, players=players)
                            damage(self.log, user, env, players, perc=1 / 4)
                        if target.ability == 'Gooey':
                            emit(self.log, actor=target, event=target.ability, type=logType.ability, players=players)
                            boost(self.log, user, env, players, 'spe', -1)

                        if target.ability == 'Cute Charm':
                            if env.rng.uniform(0, 1) < 0.3:
                                emit(self.log, actor=target, event=target.ability, type=logType.ability, players=players)
                                add_vstate(self.log, user, env, players, 'attract', cond=None, user=user)

                        if target.ability == 'Poison Point':
                            if env.rng.uniform(0, 1) < 0.3:
                                emit(self.log, actor=target, event=target.ability, type=logType.ability, players=players)
                                add_status(self.log, user, env, players, 'psn', user)

                        if target.ability == 'Flame Body':
                            if env.rng.uniform(0, 1) < 0.3:
                                emit(self.log, actor=target, event=target.ability, type=logType.ability, players=players)
                                add_status(self.log, user, env, players, 'brn', user)

                        if target.ability == 'Static':
                            if env.rng.uniform(0, 1) < 0.3:
                                emit(self.log, actor=target, event=target.ability, type=logType.ability, players=players)
                                add_status(self.log, user, env, players, 'par', user)

                        if target.ability == 'Effect Spore':
                            rnd = env.rng.uniform(0, 1)
                            if rnd < 0.1:
                                emit(self.log, actor=target, event=target.ability, type=logType.ability, players=players)
                                add_status(self.log, user, env, players, 'psn', user)
                            elif rnd < 0.2:
                                emit(self.log, actor=target, event=target.ability, type=logType.ability, players=players)
                                add_status(self.log, user, env, players, 'par', user)
                            elif rnd < 0.3:
                                emit(self.log, actor=target, event=target.ability, type=logType.ability, players=players)
                                add_status(self.log, user, env, players, 'slp', user)

                        if target.ability == 'Poison Touch':
                            if env.rng.uniform(0, 1) < 0.3:
                                emit(self.log, actor=user, event=user.ability, type=logType.ability, players=players)
                                add_status(self.log, target, env, players, 'psn', user)

                    if move['name'] in ['Thousand Waves', 'Anchor Shot', 'Spirit Shackle']:
                        add_vstate(self.log, target, env, players, 'cantescape')

                    if move['name'] in ['Scald', 'Steam Eruption', 'Hidden Power [Fire]']:
                        cure_status(self.log, target, env, players, 'frz')

                    if move['name'] == 'Knock Off' and target and target.alive and target.base_item:
                        item = lose_item(self.log, target, env, players)
                        if item:
                            emit(self.log, actor=user, event='knockoff', target=target, val=item, players=players)

                    if user.ability in ['Magician', 'Pickpocket'] and not user.base_item:
                        item = lose_item(self.log, target, env, players)
                        if item:
                            emit(self.log, actor=target, event=target.ability, type=logType.ability, players=players)
                            lose_item(self.log, user, env, players, item)

                if not target.alive:
                    break

            # sec_target means the secondary effect target
            sec_target = target
            effects = []
            if 'secondary' in move and move['secondary']:
                effects.append(move['secondary'])
            elif 'secondaries' in move:
                # several secondary effects that are rolled one by one (Fire Fang: burn, flinch)
                effects += move['secondaries']
            elif 'volatileStatus' in move:
                effects.append({'volatileStatus': move['volatileStatus']})

            # Q: Does it exist move that have side effects to both?
            # A: No
            elif 'self' in move and move['self']:
                effects.append(move['self'])
                sec_target = user

            if user.ability == 'Sheer Force':
                effects = None

            if sec_target == target and effects and target.ability == 'Shield Dust':
                emit(self.log, actor=target, event=target.ability, type=logType.ability, players=players)
            elif effects:
                for effect in effects:
                    # calc the chance of effect
                    chance = effect['chance'] / 100 if 'chance' in effect else 1
                    if user.ability == 'Serene Grace':
                        chance = min(1, 2 * chance)
                    hit = env.rng.choices([True, False], [chance, 1 - chance])[0]
                    if hit:
                        if 'self' in effect:
                            effect = effect['self']
                            sec_target = user
                        if sec_target is user or dmg >= 0:
                            if 'status' in effect:
                                add_status(self.log, sec_target, env, players, effect['status'], user)

                            flinch = False
                            if 'volatileStatus' in effect:
                                add_vstate(self.log, sec_target, env, players, effect['volatileStatus'], user=user)
                                if effect['volatileStatus'] == 'flinch':
                                    flinch = True
                            if user.ability == 'Stench' and not flinch and env.rng.uniform(0, 1) < 0.1:
                                emit(self.log, actor=user, event=user.ability, target=target, players=players)
                                add_vstate(self.log, target, env, players, 'flinch', user=user)

                            if 'boosts' in effect:
                                for stat, lv in effect['boosts'].items():
                                    boost(self.log, sec_target, env, players, stat, lv)

                            # specific effects
                            if move['name'] == 'Tri Attack':
                                status = env.rng.randint(0, 2)
                                if status == 0:
                                    add_status(self.log, sec_target, env, players, 'par', user)
                                elif status == 1:
                                    add_status(self.log, sec_target, env, players, 'brn', user)
                                else:
                                    add_status(self.log, sec_target, env, players, 'frz', user)

            # drain move
            if 'drain' in move:
                drained = int(move['drain'][0] / move['drain'][1] * dmg)
                heal(self.log, user, env, players, drained, False, target)

            # recoil move
            if 'recoil' in move:
                if user.ability == 'Rock Head':
                    emit(self.log, actor=user, event=user.ability, type=logType.ability, players=players)
                else:
                    recoil = int(move['recoil'][0] / move['recoil'][1] * dmg)
                    emit(self.log, actor=user, event='recoil', players=players)
                    damage(self.log, user, env, players, recoil)

            if user.item == 'Life Orb':
                damage(self.log, user, env, players, perc=1 / 10)

            # lock round move.  set_lock counts the turns the move went through, so it comes
            # first: the rampage of Outrage and its kin lasts two or three turns, Uproar three
            if move['name'] in ['Outrage', 'Petal Dance', 'Thrash']:
                user.set_lock(move['name'])
                # after the second turn it is over half of the time, after the third for sure
                if user.lock_round >= 2 and (user.lock_round >= 3 or env.rng.uniform(0, 1) < 0.5):
                    add_vstate(self.log, user, env, players, 'confusion')
                    user.set_lock()

            if move['name'] == 'Uproar':
                if not user.vstatus['uproar']:
                    # the uproar starts.  It lasts three turns, this one included (counted down
                    # in Pokemon.end_turn), wakes everybody on the field up, and keeps everybody
                    # awake while it lasts (Pokemon.add_status)
                    user.vstatus['uproar'] = 3
                    for pkm in (user, target):
                        if pkm.alive and pkm.status == 'slp':
                            cure_status(self.log, pkm, env, players, 'slp')
                            pkm.vstatus['nightmare'] = 0
                user.set_lock(move['name'])

            if move['name'] in ['Rollout', 'Ice Ball']:
                if user.lock_round == 5:
                    user.set_lock()

            # same round move
            if move['name'] in ['Triple Axel', 'Triple Kick']:
                user.multi_count += 1

            if move['name'] == 'Rapid Spin':
                env.clear_field(players[user.pid], type='spike', log=self.log)

            if user.item == 'Shell Bell':
                emit(self.log, actor=user, event='shellbell', players=players)
                heal(self.log, user, env, players, total_damage / 8)

            if move['name'] == 'Burn Up':
                change_type(self.log, user, env, players, attr='Fire', add=-1)

            if move['name'] == 'Incinerate' and target.item and ('Berry' in target.item or 'Gem' in target.item):
                emit(self.log, actor=target, event='burn_item', val=target.item, players=players)
                lose_item(self.log, target, env, players)

        # status move
        else:
            # includes info, e.g.duration
            cond = move['condition'] if 'condition' in move else None

            if 'boosts' in move:
                boosts = move['boosts']
                for stat in boosts:
                    val = boosts[stat]

                    if move['target'] == 'self':
                        boost(self.log, user, env, players, stat, val)
                    else:
                        boost(self.log, target, env, players, stat, val)

            if 'status' in move:
                status = move['status']
                if not add_status(self.log, target, env, players, status, user):
                    emit(self.log, event='fail')

            if 'volatileStatus' in move:
                vstatus = move['volatileStatus']
                if not add_vstate(self.log, target, env, players, vstatus, cond, user):
                    emit(self.log, event='fail')

            if 'weather' in move:
                weather = move['weather']
                env.set_weather(weather, user.item, self.log)

            if 'pseudoWeather' in move:
                pseudo_weather = move['pseudoWeather']
                env.set_pseudo_weather(pseudo_weather, self.log)

            if 'terrain' in move:
                terrain = move['terrain']
                env.set_terrain(terrain, user.item, self.log)

            if 'sideCondition' in move:
                sidecond = move['sideCondition']
                if not env.add_sidecond(sidecond, target, cond, self.log, players):
                    emit(self.log, event='fail')

            if 'slotCondition' in move:
                if not env.add_slotcond(move['slotCondition'], user):
                    emit(self.log, event='fail')

            # other types of effects
            if move['name'] == 'Belly Drum':
                if user.HP > user.maxHP / 2:
                    if user.stat_lv['atk'] == 6:
                        emit(self.log, actor=user, event='belly_fail_atk', players=players)
                    else:
                        damage(self.log, user, env, players, 0, perc=1 / 2)
                        boost(self.log, user, env, players, 'atk', 6)
                else:
                    emit(self.log, actor=user, event='belly_fail_hp', players=players)

            if move['name'] == 'Topsy-Turvy':
                for stat in target.stat_lv:
                    target.stat_lv[stat] = -target.stat_lv[stat]

            if move['name'] == 'Psych Up':
                user.stat_lv = copy.deepcopy(target.stat_lv)

            if move['name'] == 'Defog':
                boost(self.log, target, env, players, 'evasion', -1)
                env.clear_field(players[user.pid], type='spike', log=self.log)
                env.clear_field(players[target.pid], type='spike', log=self.log)
                env.clear_field(players[target.pid], type='wall', log=self.log)

            if move['name'] == 'Trick':
                emit(self.log, actor=user, event='trick', target=target, players=players)
                item = lose_item(self.log, user, env, players, target.item)
                if item != False:
                    lose_item(self.log, target, env, players, item)
                else:
                    emit(self.log, event='fail')

            if move['name'] == 'Heart Swap':
                emit(self.log, actor=user, event='heartswap', target=target, players=players)
                user.stat_lv, target.stat_lv = target.stat_lv, user.stat_lv

            if move['name'] == 'Power Swap':
                emit(self.log, actor=user, event='powerswap', target=target, players=players)
                user.stat_lv['atk'], target.stat_lv['atk'] = target.stat_lv['atk'], user.stat_lv['atk']
                user.stat_lv['spa'], target.stat_lv['spa'] = target.stat_lv['spa'], user.stat_lv['spa']

            if move['name'] == 'Guard Swap':
                emit(self.log, actor=user, event='guardswap', target=target, players=players)
                user.stat_lv['def'], target.stat_lv['def'] = target.stat_lv['def'], user.stat_lv['def']
                user.stat_lv['spd'], target.stat_lv['spd'] = target.stat_lv['spd'], user.stat_lv['spd']

            if move['name'] == 'Speed Swap':
                emit(self.log, actor=user, event='speedswap', target=target, players=players)
                user.stats['spe'], target.stats['spe'] = target.stats['spe'], user.stats['spe']

            if move['name'] == 'Conversion':
                change_type(self.log, user, env, players, attr=user.move_infos[0]['type'])

            if move['name'] == 'Conversion2':
                attr = Moves[move_to_key[target.last_move]]['type']
                new_attr = gen_def_type(attr)
                if [new_attr] != user.attr:
                    emit(self.log, event='fail')
                    return
                else:
                    change_type(self.log, user, env, players, new_attr)

            if move['name'] == 'Pain Split':
                emit(self.log, actor=user, event='painsplit', target=target, players=players)
                avg_hp = (user.HP + target.HP) / 2
                user.HP = min(user.maxHP, avg_hp)
                target.HP = min(target.maxHP, avg_hp)

            if move['name'] == 'Haze':
                emit(self.log, event='haze')
                user.reset_stat_lv()
                target.reset_stat_lv()

            if move['name'] == 'Curse':
                if 'Ghost' in user.attr:
                    damage(self.log, user, env, players, perc=1 / 2)
                    add_vstate(self.log, target, env, players, 'curse')
                else:
                    boost(self.log, user, env, players, 'atk', 1)
                    boost(self.log, user, env, players, 'def', 1)
                    boost(self.log, user, env, players, 'spe', -1)

            if move['name'] == 'Heal Bell':
                emit(self.log, event='healbell')
                players[user.pid].cure_all()

            if move['name'] == 'Aromatherapy':
                emit(self.log, event='aromatherapy')
                players[user.pid].cure_all()

            if 'heal' in move or 'heal' in move['flags']:
                perc = 0
                if move['name'] in ['Sunlight', 'Moonlight', 'Synthesis']:
                    if env.weather == 'sunnyday':
                        perc = 2 / 3
                    elif env.weather:
                        perc = 1 / 4
                    else:
                        perc = 1 / 2
                elif move['name'] == 'Shore Up':
                    if env.weather == 'Sandstorm':
                        perc = 2 / 3
                    else:
                        perc = 1 / 2
                elif 'heal' in move:
                    perc = move['heal'][0] / move['heal'][1]
                if perc:
                    if heal(self.log, target, env, players, perc=perc, move=True) and move['name'] == 'Roost':
                        add_vstate(self.log, target, env, players, 'roost')

            if move['name'] == 'Rest':
                if user.HP == user.maxHP:
                    emit(self.log, actor=user, event='0heal', players=players)
                elif add_status(self.log, user, env, players, 'slp'):
                    heal(self.log, user, env, players, perc=1)

            if move['name'] == 'Strength Sap':
                heal(self.log, user, env, players, target.Atk)
                boost(self.log, target, env, players, 'atk', -1)

            if move['name'] == 'Soak':
                change_type(self.log, target, env, players, 'Water')

            if move['name'] == 'Forest\'s Curse':
                change_type(self.log, target, env, players, 'Grass', add=True)

            if move['name'] == 'Trick-or-Treat':
                change_type(self.log, target, env, players, 'Ghost', add=True)

            if move['name'] in ['Roar', 'Whirlwind']:
                if can_force_switch(self.log, target, env, players):
                    return Switch(target.pid)

            if move['name'] == 'Skill Swap':
                ability = set_ability(self.log, user, env, players, move='Skill Swap', sub=target.ability)
                if ability is not False:   # an ability that cannot be swapped: the move fails, and nobody changes
                    set_ability(self.log, target, env, players, sub=ability)

            if move['name'] == 'Simple Beam':
                set_ability(self.log, target, env, players, move='Simple Beam', sub='Simple')

            if move['name'] == 'Worry Seed':
                set_ability(self.log, target, env, players, move='Worry Seed', sub='Insomnia')

            if move['name'] == 'Gastro Acid':
                set_ability(self.log, target, env, players, move='Gastro Acid')

            if move['name'] in ['Mean Look', 'Spider Web', 'Block']:
                add_vstate(self.log, target, env, players, 'cantescape')

        # contact move
        # TODO: Multi-count move should judge each time!

    def check_useful(self, env, players, user, target, move, last):
        """Whether ``move`` of ``user`` reaches ``target`` on this hit: ``Hit`` (the hit goes on), ``Miss``,
        ``NoEffect`` (the target turns it away), ``Onhold`` (the first turn of a charge move) or ``NoLog``
        (a protect).  What is asked of the battle is in ``engine/queries.py`` (``always_hits``,
        ``turned_away``, ``accuracy``) and nothing is changed there; what changes the battle happens here:
        the charge and the move off the field going on, the protect, what the target's ability does about a
        move it turns away, and the roll of the accuracy."""
        sk_name = move['name']

        # check charge move
        if 'charge' in move['flags']:
            if user.charge is None:
                user.charge = move['name']
                if move['name'] in ['Solar Beam', 'Solar Blade']:
                    emit(self.log, actor=user, event='solar', players=players)
                    if env.weather is 'sunnyday':
                        user.charge = None
                if user.charge is not None:
                    return Onhold
            else:
                user.charge = None

        # check off field
        if sk_name in ['Shadow Force', 'Phantom Force', 'Fly', 'Dig', 'Bounce']:
            if not user.off_field:
                user.off_field = sk_name
            else:
                user.off_field = None

        # check protect
        if target.protect_move:
            env.outlet('move',target.protect_move)
            if target is not user and 'protect' in move['flags']:
                if sk_name == 'Feint':
                    emit(self.log, actor=user, event='feint', target=target, players=players)
                    target.vstatus[target.protect_move] = 0
                elif 'is_z_move' in move:
                    emit(self.log, actor=user, event='zprotect', players=players)
                else:
                    emit(self.log, actor=target, event='+protect', players=players)
                    user.off_field = None
                    if 'contact' in move['flags']:
                        if target.protect_move == 'banefulbunker':
                            add_status(self.log, user, env, players, 'psn', user)      # the call the contact abilities make
                        elif target.protect_move == 'spikyshield':
                            damage(self.log, user, env, players, perc=1 / 8)
                        elif target.protect_move == 'kingsshield':
                            boost(self.log, user, env, players, 'atk', -1)
                    return NoLog

        always_hit = queries.always_hits(user, target)

        # what turns the move away (off the field, a type, an ability), and what the ability does about it
        turned_away = queries.turned_away(user, target, move, env, always_hit)
        if turned_away is not None:
            return self._turned_away(turned_away, target, env, players)

        # no guard: it comes back as 1, which is Miss, as it always has (pending issue 40)
        if always_hit:
            return True

        # accuracy
        final_acc = queries.accuracy(user, target, move, env, last)
        if final_acc is None or final_acc >= 1:
            return Hit
        return env.rng.choices([0, 1], [final_acc, 1 - final_acc])[0]

    def _turned_away(self, turned_away, target, env, players):
        """A move that cannot reach its target (``engine/queries.py: turned_away`` names why): what the
        target's ability does about it is done here, and the ability is told of as it was told: before
        what it does, or after it (Dry Skin heals first)."""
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
        first), and the roll of 0.85 to 1 is drawn."""
        asked = queries.damage(user, target, move, env, last)
        if asked.fixed is not None:
            return asked.fixed
        if asked.type_buff > 1:
            emit(self.log, event='effect')
        if asked.type_buff < 1:
            emit(self.log, event='neffect')
        crit = env.rng.choices([asked.crit, 1], [asked.crit_rate, 1 - asked.crit_rate])[0]
        if target.ability in ['Shell Armor', 'Battle Armor']:
            crit = 1
        if crit > 1:
            emit(self.log, event='ct')
        for pkm, item in asked.spends:
            if pkm is not user:
                emit(self.log, actor=pkm, event=item, players=players)
                use_item(self.log, pkm, env, players, add_log=False)
            else:
                use_item(self.log, pkm, env, players)
        return asked.roll(crit, env.rng.uniform(0.85, 1))


if __name__ == '__main__':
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
