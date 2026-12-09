from lib.const import *
from lib.read_team import read_team, read_team_by_id, parse_team_sheet, preset_tier

from main.player import Player


class UI_Player(Player):
    """A person's seat: asked through its window, answered through the session.  It has no thread of its own.

    What the game asks the seat (``signal``) goes to the seat's client as the message that asks it
    (``Game.update``); the answer comes back through the session (``session/human.py``), which hands it in after
    the seat's own check (``check_valid_action``, ``check_valid_switch``).  Until batch 4e of the refactor
    (2026-12-09) a thread of the player's polled its signal and waited for the window to set an action.
    """

    def set_game(self, game, pid, env, log, name=None):
        self.game = game
        self.pid = pid
        self.log = log
        self.env = env
        self.name = name if name else names[pid]

    def check_valid_switch(self, action, common_action=False):
        try:
            pivot = action['item']
            if action['type'] != ActionType.Switch:
                raise ValueError('Invalid switch action type!')
            elif not 0 <= action['item'] < 6:
                raise ValueError('Invalid switch action index!')
            elif action['item'] == self.pivot and sum(self.alive) > 1:
                raise ValueError('Cannot switch to the pokemon on field!')
            elif not self.alive[action['item']]:
                raise ValueError('Cannot switch to exhausted pokemon!(' + self.pkms[pivot].name + ')')
            elif not self.get_pivot().can_switch and common_action:
                raise ValueError(self.get_pivot().name + ' cannot switch now！')
        except ValueError as e:
            print(repr(e))
            return False
        else:
            return True

    def signal(self, sign):
        if sign != Signal.End and getattr(self.game, 'end', False):
            return                      # a game that has ended asks its players for nothing more
        self.status = sign
        self.game.update(self.pid, self.status)

    # Change tid into your own team name!
    def set_team(self):
        self.load_team(self.random_preset_team())


class myPlayer(UI_Player):
    def __init__(self):
        super(myPlayer, self).__init__()
        self.action = None
        self._team_configured = False
        self._team_load_mode = None
        self._team_preset_id = None
        self._team_showdown_text = None
        # the preset the setup dialog drew for a random team: ``set_team`` plays it when the
        # game is of its tier (the string a server hands around carries none)
        self._team_drawn_id = None
        # the tier chosen in the setup dialog: the game is asked to be of it (``team_tiers``)
        self._team_tier = None

    def apply_team_choice(self, choice):
        """由客户端 UI 在开局前注入（离线）；在线由 apply_team_wire_to_my_player 设置。"""
        if choice.mode == 'text':
            self._team_load_mode = 'text'
            self._team_showdown_text = choice.showdown_text
            self._team_preset_id = None
        elif choice.mode == 'preset':
            self._team_load_mode = 'preset'
            self._team_preset_id = choice.preset_id
            self._team_showdown_text = None
        else:
            self._team_load_mode = 'random'
            self._team_preset_id = None
            self._team_showdown_text = None
        self._team_drawn_id = getattr(choice, 'preset_id', None) if self._team_load_mode == 'random' else None
        self._team_tier = getattr(choice, 'tier', None)
        self._team_configured = True

    def team_tiers(self):
        """The preset the player chose names the tier of the game; a random team, or a custom
        one, asks for the tier chosen in the dialog."""
        if self._team_load_mode == 'preset' and self._team_preset_id is not None:
            return preset_tier(self._team_preset_id), None
        return None, self._team_tier

    def set_team(self):
        """The team chosen in the setup dialog.  A random team is drawn from the tier the game
        dealt; the one the dialog drew and the player saw is played instead when the game is of
        its tier.  It does not name the tier of the game (``team_tiers``), so a game whose tier
        is another's, say the fixed team of an old AI, still gets a team of its own tier."""
        tier = self.team_tier or self._team_tier
        if self._team_load_mode == 'text' and self._team_showdown_text:
            self.load_team(parse_team_sheet(self._team_showdown_text))
        elif self._team_load_mode == 'preset' and self._team_preset_id is not None:
            self.load_team(read_team_by_id(self._team_preset_id))
        elif self._team_drawn_id is not None and preset_tier(self._team_drawn_id) == tier:
            self.load_team(read_team_by_id(self._team_drawn_id))
        else:
            self.load_team(read_team(tid=0, tier=tier))
        for pkm in self.pkms:
            pkm.calc_stat(self.env)

    def set_action(self, action_type, item):
        """What the window wrote while the battle had no session yet (a server's, its opponent still waited for):
        the session's seat hands it in for the first ask (``session.human.Unnumbered``)."""
        self.action = {'type': action_type, 'item': item}

    # abstract in ``Player``: a window's seat is not asked through these
    def gen_action(self):
        raise NotImplementedError('a window\'s seat answers through the session')

    def gen_switch(self, switch_type):
        raise NotImplementedError('a window\'s seat answers through the session')
