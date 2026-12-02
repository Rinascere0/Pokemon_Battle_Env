import random
import time

from main.env import Env
# import your own player class
from main.player import RandomPlayer, AlphaPlayer, BetaPlayer, SmartPlayer, GeniusPlayer
from main.ui_player import myPlayer
from main.log import BattleLog
from main.utils import Utils
from engine.turn import IN_TURN, TURN, TurnFlow
from lib.functions import *
from lib.read_team import TIERS
from ai.genius_ai.temperament import LEAGUE, STYLES

from threading import Lock, Thread

# set total game nums
game_nums = 10

# whether show log in terminal or save log in file
save_log = False

ONLINE, OFFLINE = 0, 1
WAIT, START,END = 0, 1, 2

# Computer opponent of the '1p' and 'test' modes:
#   'genius'        - GeniusPlayer: SmartPlayer plus a model of the opponent.  It
#                     predicts the foe's next move and weighs the naive play against
#                     the read (ai/genius_ai), with a character drawn at random
#                     from its league when the player is built
#   'genius-<name>' - the same with one given character, e.g. 'genius-gambler'
#                     (the league: balanced, gambler, steady, fox, chameleon in
#                     ai/genius_ai/temperament.py; the bare name works too)
#   'smart'  - SmartPlayer: replays the candidate turns on the battle engine and
#              picks the best outcome (ai/smart_ai)
#   'alpha'  - AlphaPlayer: the previous default, a random mix of simple heuristics
#   'beta'   - BetaPlayer, 'random' - RandomPlayer
AI_LEVEL = 'genius'

# The levels a player can pick for the computer opponent in the game: the setup
# dialog of the '1p' mode offers these.  AI_LEVEL stays the default.  'beta' is left
# out on purpose, it crashes in about four random games out of ten (PENDING_ISSUES.md,
# issue 76); the genius characters are left out to keep the list short.
AI_LEVELS = ('genius', 'smart', 'alpha', 'random')

# old switch, kept for existing code: True is the same as AI_LEVEL = 'beta'
BETA = False


def genius_style(level):
    """The character of the reading AI that ``level`` asks for, None if it asks for none.

    ``'genius'`` is a character drawn at random from the league, ``'genius-gambler'``
    (or just ``'gambler'``) that one.  Case and blanks do not matter.
    """
    level = str(level).strip().lower()
    if level.startswith('genius'):
        level = level[len('genius'):].lstrip('-:@_ ')
        if not level:
            return random.choice(LEAGUE)
    return level if level in STYLES else None


def build_ai(level=None):
    """A new computer player of ``level``, the level set by ``AI_LEVEL`` when none is given."""
    if level is None:
        level = 'beta' if BETA else str(AI_LEVEL).lower()
    else:
        level = str(level).lower()
    try:
        return {'smart': SmartPlayer, 'alpha': AlphaPlayer, 'beta': BetaPlayer, 'random': RandomPlayer}[level]()
    except KeyError:
        pass
    style = genius_style(level)
    if style is None:
        raise ValueError('unknown AI level: %r (genius, genius-<character>, smart, alpha, beta, random)'
                         % (level,))
    return GeniusPlayer(style=style)

class Game:
    def __init__(self, game_id=0,mode='test', ai_level=None):
        """``ai_level`` is how strong the computer players are (see ``build_ai``);
        ``None`` leaves that to ``AI_LEVEL``, as before."""
        self.env = Env()
        self.log = BattleLog(self, save_log, mode)
        self.utils = Utils(self.log)
        self.players = []
        self.moves = []
        self.move_exist_pid = -1
        self.round_players = []
        self.switch_in_turn = []
        self.Round = 0
        self.end = False
        self.status = WAIT
        self.ended_outside = False      # set by force_end: see ended_from_outside
        self.game_id = game_id
        self.uid = [0,0]
        self._seats_lock = Lock()         # remove_player: the seats of a battle are taken out one at a time
        self.log_text = ''
        # the tier both teams come from, dealt before every game (``give_tier``)
        self.match_tier = None

        self.client = []
        self.server = None
        self.surrender_requested_uid = None
        # change to your own player class!
        if mode == '2p':
            self.add_player(myPlayer())
            self.add_player(myPlayer())
            self.game_nums = 1
        elif mode != 'online':
            self.add_player(build_ai(ai_level))
            if mode == '1p':
                self.add_player(myPlayer())
                self.game_nums = 1
            else:
                self.add_player(build_ai(ai_level))
                self.game_nums = game_nums
        else:
            self.game_nums = 1
        self.mode = ONLINE if mode == 'online' else OFFLINE
        self.play_mode = mode


    def get_status(self):
        return self.status

    def get_player(self, uid):
        return self.players[uid]

    def add_player(self, player=None, name=None):
        # online mode
        if player is None:
            player = myPlayer()
        uid = 0 if self.uid[0] == 0 else 1
        if sum(self.uid) == 1:
            self.uid=[0,0]
        else:
            self.uid[uid] = 1
        player.set_game(self, uid, self.env, self.log, name)
        self.env.outlet(f'add player {uid}')
        # which character of the reading AI a computer player was given (it may have been drawn)
        style = getattr(getattr(getattr(player, 'ai', None), 't', None), 'name', None)
        if style:
            self.env.outlet(f'player {uid} plays genius/{style}')
        self.players.insert(uid,player)
        self.env.outlet('player num:', len(self.players))
        return uid

    def remove_player(self, uid):
        """Take seat ``uid`` out of the battle: a client that left and did not come back.

        A battle that is on ends here, and so does one whose two clients have come (that
        can be a moment before ``status`` says START): a battle that had both and lost one
        could not go on, and used to die in its thread.  Its players stay where they are:
        the thread of the battle may be in the middle of a turn, and finds them by their
        place in ``players`` (``get_state``).  The seat was taken out as well: before the
        battle was ended, which raised IndexError whenever seat 0 was the one that left;
        after it, which raised IndexError in the thread of the battle while a turn was
        being played.

        A battle that still waits for its second client stays there, empty, for whoever
        comes next.  Its seat is found by its number, not by its place: the two seats of
        a battle that was left are taken out within a moment of each other.
        """
        with self._seats_lock:
            if self.status == START or len(self.players) > 1:
                self.force_end()
                return
            for place, player in enumerate(self.players):
                if player.pid == uid:
                    del self.players[place]
                    break
            self.uid[uid] = 0
            self.env.outlet(f'remove player {uid}')

    # decprated
    def set_ui(self, ui):
        self.ui.append(ui)

    # used in online mode
    def set_server(self, server):
        self.server = server

    # used in local mode
    def set_client(self, client):
        self.client.append(client)
        client.set_game(self)

    def get_ui_player(self, uid=1):
        # print('uid',uid)
        # print('nums',len(self.players))
        return self.players[uid]

    def ended_from_outside(self):
        """The battle was ended from outside its own thread (``force_end``: a window that
        closed, a seat taken out, 停止服务器), which can be while that thread is in the middle
        of a turn.  From there the thread sends nothing more: the clients were told that it is
        over, and a line after the End is read by a client as the battle going on."""
        return self.ended_outside

    def send_log(self, log):
        if self.ended_from_outside():
            return
        if self.mode == OFFLINE:
            for uid, client in enumerate(self.client):
                # print('log:',log)
                msg = {'state': self.get_state(uid),
                       'log': log,
                       'action_required': None}
                client.recv_msg(msg)
        else:
            for uid in range(2):
                # print('log:',log)
                msg = {'state': self.get_state(uid),
                       'log': log,
                       'action_required': None}
                self.server.send_message(str(msg), self.game_id, uid)
        self.log_text += log +'\n'

    def force_end(self, rmv=True):
        if not self.end:
            self.status = END
            self.end = True
            self.ended_outside = True    # by somebody else than the thread of the battle
            for player in self.players:
                player.signal(Signal.End)
        if rmv and self.server is not None and self.game_id in self.server.games:
            self.server.remove_game(self.game_id)

    def shutdown_and_join(self, timeout=5.0):
        """Stop battle threads and wait for the game mainloop to exit (e.g. on GUI close)."""
        self.force_end()
        t = getattr(self, 'thread', None)
        if t is not None and t.is_alive():
            t.join(timeout=timeout)

    def request_surrender(self, uid):
        if self.status != START or self.end:
            return
        self.surrender_requested_uid = uid

    def _drain_surrender_request(self):
        if self.surrender_requested_uid is None:
            return
        uid = self.surrender_requested_uid
        self.surrender_requested_uid = None
        self.surrender(uid)

    def surrender(self, uid):
        if self.status != START or self.end or self.log.loser:
            return
        if uid < 0 or uid >= len(self.players):
            return
        player = self.players[uid]
        self.log.add(actor=player, event='surrender')
        self.status = END
        self.end = True
        for p in self.players:
            p.signal(Signal.End)

    def _count_win(self, win_loss):
        """Count the battle for ``Server.game_end``, which adds ``win_loss[seat]`` to the
        seat's ``win`` in Redis: the win goes to the seat that did not lose.  It used to be
        counted for the seat that lost, so the online records had wins and losses the other
        way round, and a battle that nobody lost (the round limit) was a win for seat 1."""
        if self.log.loser is not None:
            win_loss[1 if self.log.loser == self.players[0].name else 0] += 1

    def _finalize_aborted_round(self, win_loss, game_id):
        if self.log.loser:
            self._count_win(win_loss)
            if self.server:
                self.server.game_end(self.game_id, win_loss, self.log_text)
        self.force_end()

    def force_wait(self):
        for player in self.players:
            player.signal(Signal.Wait)

    def send_action(self, uid, action):
        self.players[uid].set_action(action['type'], action['item'])

    def update(self, uid, status):
        if not all(player.pkms for player in self.players):
            return              # a seat has not been given its team: there is no state to send
        msg = {'state': self.get_state(uid),
               'log': '',
               'action_required': status}
        if self.mode == OFFLINE:
            self.client[uid].recv_msg(msg)
        else:
            self.server.send_message(str(msg), self.game_id, uid)

    def append_move(self, pid, move):
        if self.move_exist_pid == pid:
            self.moves[0] = move
        else:
            self.moves.append(move)
            self.round_players.append(self.players[pid])
            self.move_exist_pid = pid
        # self.env.outlet('moves',len(self.moves))
        self.env.outlet(self.moves)

    def send(self, pid, move, in_turn=False):
        """What a player's thread hands in (``Player.mainloop``).  An action of a turn or a lead is kept for
        the flow to take (``_asked``); a switch inside the turn for ``_switch_in_turn``, or for
        ``call_switch``.  A Z move is converted by the flow, not here.  Nothing handed in ends the game."""
        self.env.outlet(f'new move from {pid}:{move}')
        if not move:
            self.end = True
            return
        if move['type'] == ActionType.Switch:
            # in turn switch
            if in_turn:
                self.switch_in_turn.append(move)
                self.env.outlet('in turn')
            else:
                self.append_move(pid,move)
        else:
            # use move
            self.append_move(pid,move)

    def reset_round(self):
        self.round_players = []
        self.moves = []
        self.move_exist_pid = -1

    def call_switch(self, player):
        """The one switch the engine still asks for by calling back (Emergency Exit, ``Pokemon.damage``):
        ask ``player`` for the Pokémon that comes in, inside the turn, and wait here for it.  The switches
        the flow asks for as requests (U-turn, Roar, the Eject Button ...) are answered by ``_play``."""
        if sum(player.alive) <= 1:
            return
        player.signal(Signal.Switch_in_turn)
        while len(self.switch_in_turn) == 0:
            if self.end:
                # The battle was given up or ended while the choice was waited for: the
                # player's thread hands nothing in then, and this thread used to wait for
                # ever (and so did every process that had started the battle).
                return
            time.sleep(0.01)
        self.switch_in_turn.append(None)
        self.utils.check_switch(self.env, [player, self.players[1 - player.pid]], self.switch_in_turn,
                                check=False)
        self.switch_in_turn = []

    def _play(self, flow, win_loss, game_id):
        """Drive ``flow`` for this game until the battle is over.  Returns False when the game was ended while
        the flow waited for an answer (``_finalize_aborted_round`` was called then, and the caller has nothing
        left to do); True otherwise: a side lost, or the game was ended from outside while a turn was played
        or between two rounds (the caller tells those apart).

        What is asked for, and how: the leads and the replacements are asked for with ``Signal.Switch``, the
        actions of a turn with ``Signal.Move``, and the answers are taken in the order the seats handed them
        in, as this game always took them.  A switch the engine forces inside a turn is asked for as
        ``call_switch`` asks (``Signal.Switch_in_turn``); when the game is ended while it is waited for, the
        engine goes on without the switch.
        """
        while True:
            request = flow.pending
            if request is None:                            # a round just ended: go on, unless the game was ended
                if flow.done or self.status == END:
                    return True
                self._drain_surrender_request()
                flow.next_round()
                request = flow.pending
            if request.kind == IN_TURN:
                action = self._switch_in_turn(request.seats[0])
                if action is None:
                    flow.served()                          # the game was ended: nobody switches
                else:
                    flow.submit({request.seats[0]: action}, request.id)
                continue
            self.reset_round()
            actions = self._asked(request)
            if actions is None:
                self._finalize_aborted_round(win_loss, game_id)
                return False
            flow.submit(actions, request.id)

    def _asked(self, request):
        """Ask the seats of ``request`` for their answers and wait for them (a surrender asked for meanwhile is
        seen to).  ``{pid: action}``, in the order the seats answered; None when the game was ended while it
        waited."""
        seats = set(request.seats)
        sign = Signal.Move if request.kind == TURN else Signal.Switch
        for pid in request.seats:
            self.players[pid].signal(sign)
        while True:
            self._drain_surrender_request()
            time.sleep(0.01)
            if self.end:
                return None
            actions = dict((player.pid, move) for player, move in zip(self.round_players, self.moves))
            if seats <= set(actions):
                return dict((pid, action) for pid, action in actions.items() if pid in seats)

    def _switch_in_turn(self, pid):
        """Ask seat ``pid`` for the Pokémon that comes in, inside the turn, and wait for it as ``call_switch``
        does.  The action, or None when the game was ended while it waited."""
        self.players[pid].signal(Signal.Switch_in_turn)
        while len(self.switch_in_turn) == 0:
            if self.end:
                return None
            time.sleep(0.01)
        action, self.switch_in_turn = self.switch_in_turn[0], []
        return action

    def start(self):
        self.thread = Thread(target=self.mainloop, args=())
        self.thread.start()

    def ui_init(self, uid):
        if hasattr(self.players[uid], 'ui_init'):
            self.players[uid].ui_init()

    def give_tier(self):
        """Deal the tier of this game's teams: every player's random preset team is drawn from it
        from now on, so both sides always play teams of one tier.

        The tier is that of a team a player plays by its preset number (that team cannot
        change), else the tier a player chose for its random team, else one drawn at random.
        """
        asked = [player.team_tiers() for player in self.players]
        tier = (next((named for named, _ in asked if named in TIERS), None)
                or next((chosen for _, chosen in asked if chosen in TIERS), None)
                or random.choice(TIERS))
        self.match_tier = tier
        for player in self.players:
            player.team_tier = tier

    def mainloop(self):
        self.env.outlet(self.players)
        while len(self.players) < 2:
            self._drain_surrender_request()
            if self.end:
                return              # given up while the second seat was still waited for
            time.sleep(0.01)

        for player in self.players:
            player.start()
        time.sleep(0.01)
        self.status = START

        for uid in range(len(self.players)):
            self.ui_init(uid)

        win_loss = [0, 0]

        for game_id in range(self.game_nums):
            self.env.outlet('Game', game_id)
            for player in self.players:
                player.wait_team_config_if_needed()
            if self.end:
                return              # given up before the teams were there: nothing to signal
            self.give_tier()
            for player in self.players:
                player.set_team()
            if self.end:
                return              # given up while the teams were dealt: no opening log either
            self.log.reset(self.players)
            self.log_text = ''
            self.ended_outside = False
            self.env.reset()

            # The battle is engine/turn.py's (``TurnFlow``): the leads, the turns and the replacements,
            # stopped at every request.  This game asks its players and hands their answers in (``_play``).
            # Between two rounds the flow stops, and whether the battle goes on is decided here.
            self.reset_round()
            self.flow = TurnFlow(self, self.env, self.players)
            self.flow.stop_between_rounds = True
            self.flow.begin()
            if not self._play(self.flow, win_loss, game_id):
                return              # given up or ended while an answer was waited for

            if self.ended_from_outside():
                # while the turn was being played (a window that closed, a seat taken out,
                # 停止服务器): the battle is off the server since then (force_end), and
                # counting it went on to look it up there: KeyError.
                return
            self._count_win(win_loss)

            if self.server:
                self.server.game_end(self.game_id,win_loss, self.log_text)
            if self.status == END:
                break
        self.force_end()
        self.env.outlet(win_loss)

    def get_state(self, pid):
        player = self.players[pid]
        foe = self.players[1 - pid]
        state = {}
        my_team = {}
        pkms = []
        for pkm_id, pkm in enumerate(player.pkms):
            pkm_info = {'name': pkm.name,
                        'id': pkm_id,
                        'lv': pkm.lv,
                        'type': pkm.attr,
                        'gender': pkm.gender,
                        'nature': pkm.nature,
                        'item': pkm.base_item,
                        'ability': pkm.current_ability,
                        'weight': pkm.weight,
                        'hp': pkm.HP,
                        'maxhp': pkm.maxHP,
                        'hp_perc': pkm.HP / pkm.maxHP,
                        'atk': pkm.Atk,
                        'def': pkm.Def,
                        'spa': pkm.Satk,
                        'spd': pkm.Sdef,
                        'spe': pkm.Spe,
                        'status': pkm.status,
                        'status_turn': pkm.status_turn,
                        'stat_lv': pkm.stat_lv,
                        'alive': pkm.alive,
                        'belong': pid,
                        'is_pivot': player.pivot == pkm_id}
            moves = []
            for move_id, move in enumerate(pkm.moves):
                moves.append(
                    {'move_id': move_id, 'name': move, 'pp': pkm.pp[move_id], 'maxpp': pkm.maxpp[move_id]})
            pkm_info['moves'] = moves
            #    total_vstatus = {}
            #    for vstatus, turn in pkm.vstatus.items():
            #        if turn:
            #            total_vstatus[vstatus] = turn
            pkm_info['vstatus'] = pkm.vstatus
            pkms.append(pkm_info)

        sideconds = {}
        for sidecond, turn in self.env.side_condition[pid].items():
            if turn > 0:
                sideconds[sidecond] = turn

        slotconds = {}
        for slotcond, turn in self.env.slot_condition[pid].items():
            if turn:
                slotconds[slotcond] = turn

        my_pivot_id = player.pivot
        my_pivot = player.get_pivot()
        masks = {'switch': my_pivot.can_switch, 'move': my_pivot.move_mask,
                 'mega': bool(player.mega[my_pivot_id]), 'z': my_pivot.z_mask}
        my_team['pkms'] = pkms
        my_team['pivot'] = player.pivot
        my_team['masks'] = masks

        foe_team = {}
        foe_pkms = []
        for pkm_id, pkm in enumerate(foe.pkms):
            pkm_info = {'name': pkm.name,
                        'gender': pkm.gender,
                        'id': pkm_id,
                        'type': pkm.attr,
                        'lv': pkm.lv,
                        'hp_perc': round(pkm.HP / pkm.maxHP, 2),
                        'status': pkm.status,
                        'status_turn': pkm.status_turn,
                        'stat_lv': pkm.stat_lv,
                        'weight': pkm.weight,
                        'alive': pkm.alive,
                        'belong': 1 - pid,
                        'is_pivot': player.pivot == pkm_id
                        }
            if True:
                pkm_info['item'] = 'unrevealed'

            if pkm.ability_revealed:
                pkm_info['ability'] = pkm.ability
            else:
                pkm_info['ability'] = 'unrevealed'

            moves = []
            for move_id, (move, pp, maxpp) in enumerate(zip(pkm.moves, pkm.pp, pkm.maxpp)):
                if pp < maxpp:
                    moves.append({'name': move, 'pp': pkm.pp[move_id], 'maxpp': pkm.maxpp[move_id]})
                else:
                    moves.append({'name': 'unrevealed'})
            pkm_info['moves'] = moves

            pkm_info['vstatus'] = pkm.vstatus
            foe_pkms.append(pkm_info)

        foe_sideconds = {}
        for sidecond, turn in self.env.side_condition[1 - pid].items():
            if turn > 0:
                foe_sideconds[sidecond] = turn

        foe_slotconds = {}
        for slotcond, turn in self.env.slot_condition[1 - pid].items():
            if turn:
                foe_slotconds[slotcond] = turn

        foe_team['pkms'] = foe_pkms
        foe_team['pivot'] = foe.pivot

        env = {'weather': {'name': self.env.weather, 'remain': self.env.weather_turn},
               'terrain': {'name': self.env.terrain, 'remain': self.env.terrain_turn},
               'slotcond': self.env.slot_condition,
               'sidecond': self.env.side_condition,
               'pseudo_weather': self.env.pseudo_weather}

        state['round'] = self.Round
        state['my_team'] = my_team
        state['foe_team'] = foe_team
        state['env'] = env
        state['loser'] = self.log.loser

        return state


def run():
    game = Game()
    game.start()


if __name__ == '__main__':
    run()
