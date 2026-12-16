import random
from abc import ABC, abstractmethod

from data.teams import preset_tier, read_team
from engine.ids import ActionType, SwitchType
from engine.rules.items import MEGA_STONES as mega_stones, z_move_compatible
from net.ids import Signal
from ui.display import names
from ai.legacy import tool, tool2
from engine import actions
from engine.events import emit
from engine.mon import cure_status, switch

Common, Mega, Z_Move = range(3)

test_team = 0

class Player(ABC):
    def __init__(self):
        self.pkms = []
        self.pivot = -1
        self.alive = [1 for _ in range(6)]
        self.status = Signal.Wait
        self.name = None
        self.game = None
        self.pid = -1
        self.log = None
        self.env = None
        self.mega = [0 for _ in range(6)]
        self.zmove = [[0 for _ in range(4)] for _ in range(6)]
        self._team_configured = True
        # the tier of the game, dealt by ``Game.give_tier`` before ``set_team``: a random team
        # is drawn from it
        self.team_tier = None

    def team_tiers(self):
        """``(named, chosen)``: the tier this player asks of the game.  ``named`` is the tier of
        the preset team it plays by number, which cannot change; ``chosen`` the tier its random
        team is to come from.  ``None`` where it asks for nothing."""
        return None, None

    def random_preset_team(self):
        """A random preset team of ``team_tier``, the tier the game dealt; of any tier when no
        game did."""
        return read_team(tid=0, tier=self.team_tier)

    def load_team(self, team):
        self.pkms = team
        self.alive = [1 for _ in range(6)]
        self.pivot = -1
        self.mega = [0 for _ in range(6)]
        self.zmove =[[0 for _ in range(4)] for _ in range(6)]
        for pkm_id, pkm in enumerate(self.pkms):
            pkm.setup(pkm_id, self.pid)
            if pkm.item in mega_stones and pkm.name == mega_stones[pkm.item]:
                self.mega[pkm_id] = 1
            for move_id, move in enumerate(pkm.move_infos):
                if z_move_compatible(pkm.item, pkm.name, move):
                    self.zmove[pkm_id][move_id] = 1

    @property
    def outlet(self):
        """Where the engine's reports go: the outlet of the battle the player is part of."""
        return self.env.outlet if self.env is not None else print

    def set_game(self, game, pid, env, log, name= None):
        self.game = game
        self.pid = pid
        self.log = log
        self.env = env
        self.name = names[pid]

    def get_last_alive(self):
        for pkm in reversed(self.pkms):
            if pkm.alive:
                return pkm

    def signal(self, sign):
        """What the game asks the seat: the leads and the replacements with ``Switch``, the actions of a turn with
        ``Move``, a switch inside the turn with ``Switch_in_turn``, ``End`` when the battle is over.  A seat that
        answers through a window passes it on to the window (``UI_Player.signal``); a computer is told the same
        way (its status is set) and answers through the session (``session.agents.Computer``)."""
        if sign != Signal.End and getattr(self.game, 'end', False):
            return                      # a game that has ended asks its players for nothing more
        self.status = sign

    def get_pivot(self):
        return self.pkms[self.pivot]

    def lose(self):
        return not any(self.alive)

    def get_opponent_pivot(self):
        return self.game.players[1 - self.pid].get_pivot()

    def faint(self, pkm_id):
        self.alive[pkm_id] = False

    def use_mega(self):
        self.mega = [0 for _ in range(6)]

    def use_z(self):
        for pkm in self.pkms:
            pkm.z_mask = [False for _ in range(4)]

    def cure_all(self):
        for pkm in self.pkms:
            if pkm.alive:
                cure_status(self.log, pkm, self.env, self.game.players)

    def check_valid_action(self, action):
        """Whether ``action`` may be handed in for a turn: the engine's rule (``engine/actions.py``).  A move
        given by its slot is written into the action as the move itself, or as Struggle; what is refused is said
        through the outlet, and ``False`` is the answer."""
        try:
            if action['type'] == ActionType.Switch:
                return self.check_valid_switch(action, common_action=True)
            actions.take_move(self, action)
        except actions.Refused as refused:
            self._say(refused)
            return False
        else:
            return True

    def check_valid_switch(self, action, common_action=False):
        """Whether the switch ``action`` may be handed in (``engine/actions.py``); as the seat's action of a turn
        when ``common_action``, which asks too whether the Pokemon on the field may be switched out."""
        try:
            actions.take_switch(self, action, as_an_action_of_a_turn=common_action)
        except actions.Refused as refused:
            self._say(refused)
            return False
        else:
            return True

    def _say(self, refused):
        """Say what the engine refused, as the checks always did: what it printed first, when there is such a
        thing, then the error."""
        if refused.said is not None:
            self.outlet(refused.said)
        self.outlet(repr(ValueError(refused.why)))

    def gen_valid_action(self):
        action = self.gen_action()
        if self.check_valid_action(action):
            return action
        else:
            self.game.force_end()

    def gen_valid_switch(self, switch_type):
        action = self.gen_switch(switch_type)
        if self.check_valid_switch(action):
            return action
        else:
            self.game.force_end()

    def switch(self, env, pivot, foe=None, withdraw=False, baton=False):
        if withdraw:
            emit(self.log, actor=self, event='withdraw', val=self.get_pivot().name)
        emit(self.log, actor=self, event='switch', val=self.pkms[pivot].name)
        if self.pivot == -1:
            switch(self.log, self.pkms[pivot], env, self.game.players, None, foe, boton=baton)
        else:
            switch(self.log, self.pkms[pivot], env, self.game.players, self.get_pivot(), foe, boton=baton)
        self.pivot = pivot

    # Change tid into your own team name!
    def set_team(self):
        self.load_team(self.random_preset_team())

    @abstractmethod
    # You should return a dict:{'type':ActionType.Switch,'item':pivot}
    # where pivot represents the index of pkm in team you want to switch: range (0,6), type Int
    def gen_switch(self, switch_type):
        # TODO
        return

    @abstractmethod
    # You should return a dict:{'type':your action_type,'item':move_id}
    # where action_type includes ActionType.mega, ActionType.z_move and ActionType.common representing not using former two
    # and move_id represents the index of move you want to use in your pkm on field: range (0,4), type Int
    def gen_action(self):
        # TODO
        return

    # functional methods for AI

    # get current state in your view
    def get_state(self):
        return self.game.get_state(self.pid)

    # get masks for action
    def get_masks(self):
        return {
            # np(4), representing which move of pkm on field could use
            'move_mask': self.get_pivot().move_mask,
            # np(6), representing which pkm in team can mega
            'mega_mask': self.mega,
            # np(6,4), representing which move of which pkm can use-z
            'z_mask': self.zmove,
            # bool, representing whether you can switch as an action of turn
            # notice that, switch forced by foe(roar) or as side effect of skill(u-turn) are not effected
            'can_switch': self.get_pivot().can_switch,
        }


class AlphaPlayer(Player):
    def __init__(self):
        super(AlphaPlayer, self).__init__()

    def team_tiers(self):
        return (preset_tier(test_team) if test_team else None), None

    def set_team(self):
        self.load_team(read_team(tid=test_team, tier=self.team_tier))
        for pkm in self.pkms:
            pkm.calc_stat(self.env)

    def gen_action(self):
        state = self.game.get_state(self.pid)
        return tool.gen_action(state)

    def gen_switch(self, switch_type):
        state = self.game.get_state(self.pid)
        return tool.gen_switch(state, switch_type)


class BetaPlayer(Player):
    def __init__(self):
        super(BetaPlayer, self).__init__()

    def set_team(self):
        self.load_team(self.random_preset_team())
        for pkm in self.pkms:
            pkm.calc_stat(self.env)

    def gen_action(self):
        state = self.game.get_state(self.pid)
        return tool2.gen_action(state)

    def gen_switch(self, switch_type):
        state = self.game.get_state(self.pid)
        return tool2.gen_switch(state, switch_type)


class RandomPlayer(Player):
    def __init__(self):
        super(RandomPlayer, self).__init__()

    def set_team(self):
        self.load_team(self.random_preset_team())
        # for test
        for pkm in self.pkms:
            pkm.calc_stat(self.env)

    def gen_action(self):
        rnd = random.uniform(0, 1)
        if rnd >= 0.9 and sum(self.alive) > 1 and self.get_pivot().can_switch:
            return self.gen_switch(SwitchType.Common)
        else:
            return self.gen_move()

    def gen_switch(self, switch_type):
        p = list(self.alive)
        if self.pivot != -1:
            p[self.pivot] = 0
        if not any(p):
            return {'type': ActionType.Switch, 'item': self.pivot}
        else:
            return {'type': ActionType.Switch, 'item': random.choices(list(range(6)), [pr/sum(p) for pr in p])[0]}

    def gen_move(self):
        pivot = self.pkms[self.pivot]
        use_z = False
        if not any(pivot.move_mask):
            move_id = 0
        else:
            move_id = random.choices(list(range(4)), [p/sum(pivot.move_mask) for p in pivot.move_mask])[0]
            if pivot.z_mask[move_id] and random.uniform(0, 1) < 0.5:
                use_z = True

        if self.mega[self.pivot]:
            return {'type': ActionType.Mega, 'item': move_id}
        elif use_z:
            return {'type': ActionType.Z_Move, 'item': move_id}
        else:
            return {'type': ActionType.Common, 'item': move_id}


class SmartPlayer(Player):
    """Strategy AI: replays the candidate turns on the engine and picks the best outcome.

    See ``ai/smart_ai``.  Unlike AlphaPlayer / BetaPlayer it never picks an
    action at random: moves are valued by what they actually do in this engine
    (damage, KO, status, hazards, momentum, cost of switching ...).
    """

    def __init__(self, ai=None):
        super(SmartPlayer, self).__init__()
        if ai is None:
            from ai.smart_ai.brain import SmartAI
            ai = SmartAI()
        self.ai = ai

    def load_team(self, team):
        super(SmartPlayer, self).load_team(team)
        self.ai.on_team_loaded(self)

    def set_team(self):
        # a preset that does not parse: just take another one
        for attempt in range(6):
            try:
                team = self.random_preset_team()
                break
            except Exception:
                if attempt == 5:
                    raise
        self.load_team(team)
        for pkm in self.pkms:
            pkm.calc_stat(self.env)

    def gen_action(self):
        return self.ai.decide_action(self, self.get_state())

    def gen_switch(self, switch_type):
        return self.ai.decide_switch(self, self.get_state(), switch_type)


class GeniusPlayer(SmartPlayer):
    """Reading AI: the strategy AI with a model of what the opponent will do next.

    See ``ai.genius_ai``.  It predicts the foe's reply (stay, switch, and to
    which Pokemon), weighs the naive play against the read by expected value
    and learns from what the foe actually did.

    ``style`` is the character it plays with (``ai.genius_ai/temperament.py``:
    by default the balanced one), the keyword arguments replace single traits
    of it, and ``deep=False`` switches the second look off.
    """

    def __init__(self, ai=None, deep=None, style=None, **character):
        if ai is None:
            from ai.genius_ai.brain import GeniusAI
            ai = GeniusAI(deep=deep, style=style, **character)
        super(GeniusPlayer, self).__init__(ai)
