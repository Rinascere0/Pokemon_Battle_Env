import random

from engine.env import Env
# import your own player class
from ai.players import RandomPlayer, AlphaPlayer, BetaPlayer, SmartPlayer, GeniusPlayer
from ui.ui_player import myPlayer
from session.log import BattleLog
from ui import beats
from engine.utils import Utils
from engine.project import project
from engine.events import emit
from net.ids import Signal
from ai import gallery
from ai.genius_ai.temperament import LEAGUE, STYLES

from threading import Lock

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
#   'net'    - NetPlayer: a trained network, one of the archived networks of the
#              default series (ai/models, ai/gallery.py), drawn at random from
#              its seeds when the player is built; on offer only when the
#              archived networks are checked out
#   'net-<name>' - the archived network of that name, e.g. 'net-newx16_s3'
#   'search'     - the search player of the deployment default k4s2_b2: the
#              archive's b2 policy with the value net of the same seed, one pair
#              drawn at random when the player is built (docs/ai/DNN_AI.md 25)
#   'qsearch'    - the same search with the selective second layer, the
#              high-strength q2ply preset (docs/ai/DNN_AI.md 28); both are on
#              offer only when the archived networks are checked out
AI_LEVEL = 'genius'

# The levels a player can pick for the computer opponent in the game: the setup
# dialog of the '1p' mode offers these.  AI_LEVEL stays the default.  'beta' is left
# out on purpose, it crashes in about four random games out of ten (PENDING_ISSUES.md,
# issue 76); the genius characters are left out to keep the list short; 'net',
# 'search' and 'qsearch' are here when the archived networks are checked out
# (ai/models, a submodule) -- 'net' plays the archive's default series, the search
# levels the line's confirmed deployment tiers over its b2 and value series.
AI_LEVELS = ('genius', 'smart', 'alpha', 'random') + \
            (('net', 'search', 'qsearch') if gallery.available() else ())

# old switch, kept for existing code: True is the same as AI_LEVEL = 'beta'
BETA = False


def genius_style(level, rng=None):
    """The character of the reading AI that ``level`` asks for, None if it asks for none.

    ``'genius'`` is a character drawn at random from the league, ``'genius-gambler'``
    (or just ``'gambler'``) that one.  Case and blanks do not matter.  The draw comes
    from ``rng``, a private generator by default: drawing from the module's random
    moved the whole seeded stream by building a player (pending issue 75).
    """
    level = str(level).strip().lower()
    if level.startswith('genius'):
        level = level[len('genius'):].lstrip('-:@_ ')
        if not level:
            return (rng or random.Random()).choice(LEAGUE)
    return level if level in STYLES else None


def net_model(level, rng=None):
    """The name of the archived network that ``level`` asks for, None if it asks for none.

    ``'net'`` is one drawn at random from the default series, ``'net-newx16_s3'``
    that one.  Case and blanks do not matter.  The draw comes from ``rng``, a
    private generator by default (pending issue 75).
    """
    level = str(level).strip().lower()
    if level == 'net':
        return (rng or random.Random()).choice(gallery.default())
    return level[len('net-'):].strip() if level.startswith('net-') else None


def search_player(level, rng=None):
    """A search player of ``level`` over the archive's b2 policy and value nets (``session.game.AI_LEVELS``).

    ``'search'`` is the deployment default ``k4s2_b2`` the line confirmed (the policy's best 4 candidates, 2
    simulated turns a candidate, the value net at the leaf, ``docs/ai/DNN_AI.md`` 25), ``'qsearch'`` the
    high-strength selective 2-ply ``q2ply`` on top of it (``docs/ai/DNN_AI.md`` 28).  The policy and the value
    net are one pair of the same seed, drawn at random when the player is built, as ``net`` draws its model --
    from ``rng``, a private generator by default (pending issue 75).
    """
    seeds = sorted(set(gallery.seeds('b2')) & set(gallery.seeds('value')))
    if not seeds:
        raise ValueError('the archive holds no b2 policy with a matching value net: bring it to the commit the '
                         'repository names (git submodule update --init ai/models)')
    seed = (rng or random.Random()).choice(seeds)
    policy, value = 'b2_s%d' % seed, 'value_s%d' % seed
    if level == 'search':
        from ai.neural.search import SearchPlayer
        return SearchPlayer(policy, value, candidates=4, samples=2)          # k4s2_b2: the confirmed default
    from ai.neural.search2 import TwoPlySearchPlayer
    return TwoPlySearchPlayer(policy, value, candidates=4, samples=2, top2=2, k2=2, s2=1)   # q2ply: the preset


def build_ai(level=None, rng=None):
    """A new computer player of ``level``, the level set by ``AI_LEVEL`` when none is given.

    The draws of the build (a genius's character, a net or a search pair of seeds) come from
    ``rng``, a private generator by default: building a player used to draw them from the
    module's random, so how many players had been built moved the whole seeded stream
    (pending issue 75).  Give the same ``rng`` to build seats that are to agree."""
    if level is None:
        level = 'beta' if BETA else str(AI_LEVEL).lower()
    else:
        level = str(level).lower()
    try:
        return {'smart': SmartPlayer, 'alpha': AlphaPlayer, 'beta': BetaPlayer, 'random': RandomPlayer}[level]()
    except KeyError:
        pass
    model = net_model(level, rng)
    if model:                              # 'net-' with no name is no level, as below
        from ai.neural.player import NetPlayer
        return NetPlayer.load(model)
    if level.strip() in ('search', 'qsearch'):
        return search_player(level.strip(), rng)
    style = genius_style(level, rng)
    if style is None:
        raise ValueError('unknown AI level: %r (genius, genius-<character>, smart, alpha, beta, random, net, '
                         'net-<model>, search, qsearch)' % (level,))
    return GeniusPlayer(style=style)

class Game:
    def __init__(self, game_id=0,mode='test', ai_level=None):
        """``ai_level`` is how strong the computer players are (see ``build_ai``);
        ``None`` leaves that to ``AI_LEVEL``, as before."""
        self.env = Env()
        self.log = BattleLog(self, save_log, mode)
        self.utils = Utils(self.log)
        self.players = []
        self.Round = 0
        self.end = False
        self.status = WAIT
        self.ended_outside = False      # set by force_end: see ended_from_outside
        self.game_id = game_id
        self.uid = [0,0]
        self._seats_lock = Lock()         # remove_player: the seats of a battle are taken out one at a time
        self.log_text = ''
        # the tier both teams come from, dealt before every game (``give_tier``);
        # ``_fixed_match_tier`` is set only when online tier matchmaking locks a queue tier
        self.match_tier = None
        self._fixed_match_tier = None

        self.client = []
        self.server = None
        self.session = None             # the session that plays this game (session/match.py for a local game, net/server.py
                                        # for a server's)
        # a server's game: what its session looks at between two events (``Session``'s ``between_events``), called by
        # ``BattleLog.add`` once an event was told; None for any other game
        self.between_events = None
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
                session = self.session
                if session is not None:
                    session.cancel()        # what plays it is woken; it winds the battle up where it looks next
                return
            for place, player in enumerate(self.players):
                if player.pid == uid:
                    del self.players[place]
                    break
            self.uid[uid] = 0
            self.env.outlet(f'remove player {uid}')

    # used in online mode
    def set_server(self, server):
        self.server = server

    # used in local mode
    def set_client(self, client):
        self.client.append(client)
        client.set_game(self)

    def ended_from_outside(self):
        """The battle was ended from outside its own thread (``force_end``: a window that
        closed, a seat taken out, the server being stopped), which can be while that thread is in the middle
        of a turn.  From there the thread sends nothing more: the clients were told that it is
        over, and a line after the End is read by a client as the battle going on."""
        return self.ended_outside

    def send_log(self, log):
        """A line of the log to each seat, with the state as it is now (the message of a seat: ``state``, ``log``,
        ``action_required``).  Told at once and not waited for: a seat shows what it is told at its own pace
        (``session/play.py``)."""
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
                self.server.send_message(msg, self.game_id, uid)      # made a frame of there (net/protocol.py)
        self.log_text += log +'\n'

    def send_beat(self, beat):
        """What a seat that animates the battle takes for a number of events (``ui/beats.py``): the state
        as it is now, the lines of the beat as one text, and the beat as each seat sees it (``action_required``
        is nothing: the seats are asked through ``update``, after a ``BattleLog.flush``).  Sent, and not waited
        for: how long a seat takes to show it is ``beat_seconds``, which the seat's play queue waits."""
        if self.ended_from_outside():
            return
        clips = self.log.beats.director.clips
        if self.mode == OFFLINE:
            for uid, client in enumerate(self.client):
                end = self.get_state(uid)                # the state of the beat's end: what its cues say is told against it
                msg = {'state': end, 'log': beats.text_of(beat), 'action_required': None,
                       'beat': beats.for_seat(beat, uid, clips, self._pivot, end)}
                client.recv_msg(msg)
        else:
            for uid in range(2):
                msg = {'state': self.get_state(uid), 'log': beats.text_of(beat), 'action_required': None}
                self.server.send_message(msg, self.game_id, uid)
        self.log_text += beats.text_of(beat) + '\n'

    def beat_seconds(self, beat):
        """How long a seat takes to show ``beat`` (``Director.seconds``): what a seat's play queue waits for the
        seat to say it was shown.  None when the battle has no director (no seat animates it)."""
        return self.log.beat_seconds(beat)

    def watch(self, clips):
        """A seat animates the battle from now on: the events reach it in beats (``ui/beats.py``).
        ``clips`` is the catalog of what can be played (``beats.catalog``); ``None`` ends it."""
        self.log.watch(None if clips is None else beats.Director(
            clips, lambda seat: self._pivot(seat), getattr(self.log, 'latency', 0.2), self.standing))

    def standing(self):
        """What each seat of a local game is told of the battle as it is now -- ``get_state``, a state a seat, made
        so that nothing of it changes with the engine (``beats.detached``) -- asked by the director as each event is
        told: what the window of a seat that animates is set to at the cues of its beat (``ui/beats.py``).  None
        while a seat has no team.  Nothing is asked of it where no seat animates: the director is made by ``watch``."""
        if self.mode != OFFLINE or not self.client or not all(player.pkms for player in self.players):
            return None                      # no seat takes beats (a server's game), or a seat has no team yet
        return tuple(beats.detached(self.get_state(uid)) for uid in range(len(self.client)))

    def _pivot(self, seat):
        """Which Pokémon of seat ``seat`` is on the field (its place in the team), -1 before the lead is sent
        out: what the beats need to know who a step is played on."""
        pivot = self.players[seat].pivot
        return pivot if 0 <= pivot < len(self.players[seat].pkms) else -1

    def force_end(self, rmv=True):
        """End the battle from outside its own thread.  The seats are told that it is over (``Signal.End``) and
        get nothing more from the thread of the battle; nothing is waited for on the seat's side -- a seat shows
        what it was told at its own pace, up to the end (``session/play.py``)."""
        if not self.end:
            self.status = END
            self.end = True
            self.ended_outside = True    # by somebody else than the thread of the battle
            for player in self.players:
                player.signal(Signal.End)
        if rmv and self.server is not None and self.game_id in self.server.games:
            self.server.remove_game(self.game_id)

    def shutdown_and_join(self, timeout=5.0):
        """Stop the battle and wait for the game to be over (e.g. on GUI close).

        The game is ended from outside first (``force_end``), whoever drives it: the seats are told that it is
        over at once and nothing more is sent.  The session that plays it (``session/match.py`` for a battle on this
        machine, ``net/server.py`` for a server's) is then cancelled -- its thread winds the battle up where it
        looks next -- and waited for."""
        self.force_end()
        session = self.session
        if session is not None:
            session.cancel()
            session.join(timeout)

    def surrender(self, uid):
        """Seat ``uid`` gives the battle up: the log is told and the seats that it is over (``Signal.End``).  The
        session that plays the game calls it when a seat's client asks (``Session._given_up``) and counts the game
        there; nothing comes of it once the battle is over or is not on."""
        if self.status != START or self.end or self.log.loser:
            return
        if uid < 0 or uid >= len(self.players):
            return
        player = self.players[uid]
        emit(self.log, actor=player, event='surrender')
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

    def update(self, uid, status):
        """What a seat is asked through (``Player.signal`` passes the signal on): the state as it is now, an empty log
        line and the ``Signal`` -- to the client of that seat in a local game, to the server for a server's.  What was
        told of the battle comes before it (``BattleLog.flush`` sends what was kept); a seat that plays what it is
        told at its own pace shows this one in its turn, and its answer counts from then (``session/play.py``)."""
        if not all(player.pkms for player in self.players):
            return              # a seat has not been given its team: there is no state to send
        self.log.flush()        # what was kept of a beat is sent before the seat is asked for anything
        msg = {'state': self.get_state(uid),
               'log': '',
               'action_required': status}
        if self.mode == OFFLINE:
            self.client[uid].recv_msg(msg)
        else:
            self.server.send_message(msg, self.game_id, uid)

    def give_tier(self):
        """Deal the tier of this game's teams: every player's random preset team is drawn from it
        from now on, so both sides always play teams of one tier.

        When the server's tier matchmaking already locked ``self._fixed_match_tier`` (pending issue 89),
        that queue tier is preserved so a lower-tier team playing up does not pull the match tier
        down.  Otherwise the tier is that of a team a player plays by its preset number (that team
        cannot change), else the tier a player chose for its random team, else one drawn at random.
        The rule is ``session.match.deal_tier``'s, where a session asks for it too.
        """
        from session.match import deal_tier            # here, not above: the session imports this module
        self.match_tier = deal_tier(self.players, match_tier=self._fixed_match_tier)

    def get_state(self, pid):
        """What player ``pid`` is told of the battle (``engine.project.project``, under the information
        contract): the dictionary every player and every window reads."""
        return project(self, pid)


def run():
    """A battle of the computer against the computer, printed in the terminal: the menu's 0 (``app.desktop.
    run_client_test``), played by a session on this thread; it returns when the games are over."""
    from app.desktop import run_client_test # here, not above: app.desktop imports this module
    run_client_test()


if __name__ == '__main__':
    run()
