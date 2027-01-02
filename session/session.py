"""One thread drives a game: the session.

Until batch 4e of the refactor (2026-12-09) the game was driven by ``Game.mainloop`` on one thread, with a thread per
player that polled its signal and handed its answer in.  The session is the same game driven from one thread: it asks
for what the battle waits for (``Battle.pending``, ``engine/battle.py``), takes the answers through a mailbox
(``session/human.py``) and hands them to ``Battle.step``.  The seats are of two kinds (``agents``, by seat): a
``Computer`` answers where it is asked, as its thread used to (``session/agents.py``); a ``Person`` answers from the
thread of its client.

What is as the threaded game had it:

* the messages.  They are made and sent by the game itself (``Game.send_log``, ``send_beat``, ``update``); the session
  only is what the game tells: from its making on ``game.client`` holds a receiver per seat, which hands each message
  to the subscriber of that seat (``subscribe``), on the session's thread, as it is sent.
* how a seat is asked.  The session signals every seat of the request, as the threaded game's ``_asked`` and
  ``_switch_in_turn`` did: a person's seat (``UI_Player``) passes the signal on to its client as a message; a computer's only notes it.
* the order of the answers.  They reach the engine in the order they arrive (PENDING_ISSUES 157).  A computer's answer
  arrives where it is made: after what came in before it, in the order the request names the computer's seats (the
  order ``BattleEnv`` hands answers in; batch 4c of the refactor declares it for two computer seats).
* the pauses between the lines (``BattleLog``), how a surrender ends a game (``Game.surrender``), how the game is
  ended from outside (``Game.force_end``), where the wins are counted (``Game._count_win``) and the server told
  (``game_end``).  (The pauses left ``BattleLog`` with batch 4j: they are the seats' own now, ``session/play.py``.)

What is the session's own: an answer counts for the request it names and for no other (``Mailbox``); a cancel, a
surrender and a seat's answers are only handed in (``submit``, ``surrender``, ``cancel``) and seen to by the session's
thread, the one thread that writes the game; an exception of the engine ends the game as a crash instead of killing
the thread; the end is wound up once: the outcome is kept, and the subscribers are told it once.

    session = Session(game, agents=[Computer(game.players[0]), Person()], games=1)
    session.subscribe(client.recv_msg, seat=1, ended=lambda outcome: ...)   # before the session runs
    session.start()                             # a thread of the session's own; run() plays on the calling thread
    session.submit(seat, request_id, action)    # a person's answer: Person.answer does it with the request it was asked
    session.surrender(seat)
    session.cancel()                            # the window closed: whoever waits is woken, the end is wound up once
    session.join(10)
    session.outcome, session.outcomes, session.win_loss

The battles on this machine are played by it since batch 4c of the refactor (``session/match.py``: the desktop window,
the page and the terminal), and a server's online games since batch 4d (``net/server.py``).  A server's game is
looked at between two events as well (``between_events``): its surrender used to be written into the log the moment the
server heard of it.
"""
import threading
import traceback
from typing import NamedTuple, Optional

from engine.battle import Battle, Refused
from engine.turn import IN_TURN, TURN

from net.ids import Signal

from session.game import OFFLINE, START
from session.agents import Computer
from session.human import ANSWER, CANCEL, GIVE_UP, Mailbox, Person

DECIDED, SURRENDER, ABORTED, CRASH, CANCELLED = 'decided', 'surrender', 'aborted', 'crash', 'cancelled'


class Outcome(NamedTuple):
    """How a game of the session ended.

    ``kind``: ``DECIDED`` (a side lost: the battle's result), ``SURRENDER`` (seat ``by`` gave the battle up and its side
    lost), ``ABORTED`` (seat ``by`` could not hand in an answer: nobody lost, nothing is counted), ``CRASH`` (the engine,
    a seat or a subscriber raised ``error``: nothing is counted), ``CANCELLED`` (``cancel()``: nothing is counted).
    ``winner`` and ``loser`` are the seats, None where there is none; ``rounds`` is the round the game was in.
    """

    kind: str
    winner: Optional[int]
    loser: Optional[int]
    rounds: int
    by: Optional[int]
    error: Optional[BaseException]


class _Receiver(object):
    """What the game sends a seat (``Game.client[seat]``): handed to the subscriber of that seat."""

    def __init__(self, session, seat):
        self._session, self._seat = session, seat

    def recv_msg(self, msg):
        self._session._told(self._seat, msg)


class Session(object):
    """``games`` battles of ``game`` in a row, played on one thread by ``agents``.

    ``game`` is the shell of the battle (a ``Game``): what the engine reads off it and what sends the messages.  The
    session takes the place of the threaded game (``Game.mainloop``, deleted by batch 4e of the refactor): ``status`` set
    to START, and for every
    game the teams dealt and the log and the field reset as there, the battle (``Battle``, ``self.battle``) driven
    request by request, between two rounds stopped for the session to look at what was handed in.

    The session is what the game tells from its making on (``game.client``, and ``game.mode`` says a local game: a local
    game is what sends beats, ``Game.watch``); a game that still has clients of the old kind loses them here.

    ``between_events``: what the seats' side hands in is looked at between two events as well, while the engine plays a
    step -- the session's thread calls ``game.between_events`` from ``BattleLog.add`` (``session/log.py``), once an event
    was told to the seats.  A server's game (``net/server.py``): a surrender asked for meanwhile lands
    after that event and before the next, and the End follows it at once, where the server's own thread used to write
    it the moment it heard of it.  Without it nothing is looked at from the moment the answers are handed to
    ``Battle.step`` until it returns.

    The pace is the seats' own (stage 4, batch 4j): the thread of the engine waits for no seat.  A seat that is played
    its messages (``subscribe`` with ``play``, the seat's play queue of ``session/play.py``) is shown an ask only when
    what was told before it was shown; its answer counts from then (``ask_shown``), and when the game is given up,
    aborted or cancelled what the seat still holds is shown at once before how the game ended (``_wind_up``).
    """

    def __init__(self, game, agents, games=1, between_events=False):
        agents = list(agents)
        if sorted(player.pid for player in game.players) != [0, 1]:
            raise ValueError('a session plays a game of two seats, 0 and 1: this one has %d' % len(game.players))
        if len(agents) != 2 or not all(isinstance(agent, (Computer, Person)) for agent in agents):
            raise ValueError('agents names the seat of 0 and that of 1: a Computer or a Person each')
        if games < 1:
            raise ValueError('a session plays at least one game')
        for seat, agent in enumerate(agents):
            if isinstance(agent, Computer) and agent.player is not game.players[seat]:
                raise ValueError('the Computer of seat %d is not the player in that seat of the game' % seat)
            if isinstance(agent, Person):
                agent._bind(self, seat)
        self.game, self.agents, self.games = game, agents, games
        self.mailbox = Mailbox()
        self.win_loss = [0, 0]              # the battles each seat won, counted as ``Game._count_win`` counts them
        self.outcomes = []                  # an ``Outcome`` a game, in order
        self.battle = None                  # the battle of the game being played, the last one afterwards
        self._listeners, self._ended = [None, None], [None, None]
        self._plays = [None, None]           # the play queue of each seat that is played its messages (``subscribe``)
        self._later = []                    # gives-up asked for while no battle was on: seen to at the next ask
        self._open = False                  # a game is begun and not wound up
        self._on = False                    # a battle is on: its teams are dealt and its log reset
        self._outcome = None
        self._in_between = False            # ``_between`` is at it: the line of a surrender calls it again from within
        self._thread, self._state = None, 'new'         # new, running, done
        self._over = threading.Event()                  # set once the session is over and its end is wound up
        self._lock = threading.Lock()
        game.mode = OFFLINE
        game.client = [_Receiver(self, 0), _Receiver(self, 1)]
        if between_events:
            game.between_events = self._between

    # ---------------------------------------------------------------- what the use gives and gets
    def subscribe(self, listener, seat, ended=None, play=None):
        """``listener(msg)`` for every message the game sends seat ``seat``, on the session's thread as the game sends
        it (the message of today as it is, not a copy).  ``ended(outcome)`` once, when the session is over, with the
        outcome of the game that ended last -- after the seats were told that it is over.  To be called before the
        session runs.

        ``play``: the seat's play queue (``session/play.py``), when the seat is shown what it is told at its own pace
        -- the listener then hands each message to the queue, and the queue shows it.  Such a seat is taken to be
        asked only once it was shown the ask (``ask_shown``): an answer of it before that is neither taken nor kept.
        When the game is given up, aborted or cancelled, what the seat still holds is shown at once."""
        with self._lock:
            if self._state != 'new':
                raise RuntimeError('a session that runs or ran takes no subscriber any more')
        self._listeners[seat], self._ended[seat], self._plays[seat] = listener, ended, play

    def start(self):
        """Play the games on a thread of the session's own; ``join`` waits for its end.  The thread is a daemon one: a
        session that was never cancelled (``cancel``) does not keep the interpreter from exiting -- a program that has
        nothing else to do waits for it with ``join``."""
        with self._lock:
            if self._state != 'new':
                raise RuntimeError('a session runs once')
            self._state = 'running'
            self._thread = threading.Thread(target=self._play, name='session', daemon=True)
            self._thread.start()

    def run(self):
        """Play the games on the calling thread; returns when they are over (``outcome`` says how the last one ended)."""
        with self._lock:
            if self._state != 'new':
                raise RuntimeError('a session runs once')
            self._state = 'running'
            self._thread = threading.current_thread()
        self._play()

    def join(self, timeout=None):
        """Wait for the session's end -- that being when its end is wound up, whoever's thread played it (``start`` or
        ``run``), not when that thread is gone -- and say whether it has ended (``False``: ``timeout`` ran out first).
        From the thread that plays it (``run``) nothing can be waited for: ended or not as it is, so that
        ``Game.shutdown_and_join`` closes such a game too (the terminal's, batch 4c of the refactor)."""
        if self._thread is None:
            return True
        if self._thread is threading.current_thread():
            return not self.running
        return self._over.wait(timeout)

    @property
    def running(self):
        """Whether the session's thread is at it."""
        return self._state == 'running'

    @property
    def thread(self):
        """The thread that plays the games: the session's own since ``start``, the caller's under ``run``, None before
        either.  What ``Game.thread`` is for a server's game (``net/server.py``)."""
        return self._thread

    @property
    def outcome(self):
        """The ``Outcome`` of the game that ended last, None before one did."""
        return self._outcome

    def request_of(self, seat):
        """The number of the request seat ``seat`` is asked now; None while it is asked for nothing, and -- a seat that
        is played its messages -- until it was shown the ask (``ask_shown``)."""
        return self.mailbox.current(seat)

    def ask_shown(self, seat):
        """Seat ``seat`` is shown the request it is asked now: from here its answer to it counts.  Called by whoever
        plays the seat's messages to it, on any thread, as the ask is shown (``session/play.py``).  Nothing comes of
        it while the seat is asked for nothing -- the End of the battle is shown like an ask, and ends one."""
        self.mailbox.shown(seat)

    def submit(self, seat, request_id, action):
        """A person's answer (``Person.answer``): seat ``seat`` hands ``action`` in for the request number
        ``request_id``.  True when it is taken -- the request the seat is asked now is that one, the seat was shown
        it, and it is the seat's first answer to it --; a late answer, a second one, a click while the seat is asked
        for nothing or before it was shown the ask, and anything for a computer's seat are neither taken nor kept.
        A taken answer is looked at by the session where it looks
        next: one the seat cannot hand in ends the game there, as aborted."""
        if not (isinstance(seat, int) and 0 <= seat < 2 and isinstance(self.agents[seat], Person)):
            return False
        return self.mailbox.answer(seat, request_id, action)

    def surrender(self, seat):
        """Seat ``seat`` gives the battle up (``Person.give_up``; a server, for a client that asked).  The session sees
        to it where it looks next, while a battle is on.  False once the session is cancelled."""
        return self.mailbox.give_up(seat)

    def cancel(self):
        """The session is to stop (a window that closed, a seat taken away, the server stopped).  Whoever waits is
        woken; a decision a computer is making is finished first (it cannot be interrupted, and could not be before);
        the game is ended from outside where the session looks next and wound up once, as cancelled, counting
        nothing.  True when this call did it, False when the session was cancelled already."""
        return self.mailbox.cancel()

    # ---------------------------------------------------------------- the game
    def _play(self):
        try:
            game = self.game
            game.status = START
            for _ in range(self.games):
                if self._game() != DECIDED:
                    break
        except Exception as exc:
            self._crashed(exc)
        finally:
            try:
                self._finish()
                with self._lock:
                    self._state = 'done'
            finally:
                self._over.set()                       # whoever waits with ``join`` wakes, however this ended

    def _game(self):
        """One game, from the teams to the end: how it ended.  What the threaded game (``Game.mainloop``, until batch 4e of
        the refactor deleted it) did for one of its games, with the driving of the flow done here."""
        game = self.game
        self._open = True
        while not all(getattr(player, '_team_configured', True) for player in game.players):
            # as the threaded game's ``Player.wait_team_config_if_needed`` waited, with a look for a cancel here
            if self._look():
                return self.outcomes[-1].kind
            self.mailbox.wait(0.05)
        game.give_tier()
        for player in game.players:
            player.set_team()
        game.log.reset(game.players)
        game.log_text = ''
        game.ended_outside = False
        game.env.reset()
        game.Round = 0                          # multi-game sessions start each game at round 0 (pending 158)
        battle = self.battle = Battle(game, game.env, game.players)
        battle.stop_between_rounds = True
        self._on = True
        battle.start()
        while True:
            request = battle.pending
            if request is None:                            # a round just ended: the session looks before the next opens
                if battle.done:
                    # A side lost.  Nothing is counted when the game was ended from outside while the step that
                    # decided it was played (``Game.force_end`` from another thread: a window that closed then) or a
                    # cancel was asked for meanwhile: as the threaded game counted no game it did not play to its end.
                    if game.ended_from_outside():
                        self._wind_up(Outcome(CANCELLED, None, None, game.Round, None, None))
                        return CANCELLED
                    if self._look():
                        return self.outcomes[-1].kind
                    self._decided()
                    return DECIDED
                if self._look():
                    return self.outcomes[-1].kind
                battle.next_round()                        # tells the line that opens the round: an event
                if not self._open:                         # given up or ended between its events (``_between``): that end
                    return self.outcomes[-1].kind         # stands and nobody is asked for the round
                request = battle.pending
            if self._answers(request):                     # ended while it waited for the answers
                return self.outcomes[-1].kind
            if not self._open:                             # given up or ended between two events of the step (``_between``):
                return self.outcomes[-1].kind             # that end stands -- wound up once, counted there if at all
            if game.ended_from_outside():
                # ended by somebody else while the step was played (``Game.force_end`` from another thread): nothing is
                # counted then, as the threaded game did
                self._wind_up(Outcome(CANCELLED, None, None, game.Round, None, None))
                return CANCELLED

    def _answers(self, request):
        """Ask the seats of ``request`` for their answers, collect them as they arrive and hand them to the battle in
        that order.  True when the game was ended while it waited (and wound up there)."""
        game, battle = self.game, self.battle
        # first: an answer counts from the moment the seat is shown the ask.  A seat that is played its messages is
        # shown it by its play queue, which tells the session so (``ask_shown``); the others are taken as shown here
        self.mailbox.asking(request, [seat for seat in request.seats if self._plays[seat] is None])
        game.log.flush()                                  # what was told of the battle comes before a seat is asked
        sign = Signal.Switch_in_turn if request.kind == IN_TURN else Signal.Move if request.kind == TURN else Signal.Switch
        for seat in request.seats:
            game.players[seat].signal(sign)
        actions = {}
        computers = [seat for seat in request.seats if isinstance(self.agents[seat], Computer)]
        while True:
            if self._seen(request, actions):              # looked at before anything is handed in: a cancel that came
                self.mailbox.set_aside(request)           # while a computer decided is seen before its answer is used
                return True
            if len(actions) == len(request.seats):
                break
            if computers:                                 # a computer answers where it is asked, after what came in
                seat = computers.pop(0)
                action = self.agents[seat].answer(request)
                if action is None:                        # its own check ended the game (``Player.gen_valid_action``)
                    self.mailbox.set_aside(request)
                    self._aborted(seat)
                    return True
                actions[seat] = action
            else:
                self.mailbox.wait()
        self.mailbox.set_aside(request)
        try:
            battle.step(request.id, actions)
        except Refused as refused:
            # Every answer was taken by its seat's own check, as a player's always was; the battle asks the same of
            # the batch.  Found otherwise, it is what a refused action always brought: the game is aborted.
            print(repr(refused))
            self._aborted(None)
            return True
        return False

    def _seen(self, request, actions):
        """Look at what the seats' side handed in since the last look, oldest first: the answers to ``request`` are
        taken into ``actions``; a give-up or a cancel ends the game here.  True when the game ended here.  With no
        ``request`` (between two rounds, while the teams are waited for) nothing but a give-up or a cancel can be
        there, and a give-up waits for the next ask while no battle is on (before the teams, as it did for
        the threaded game)."""
        entries, self._later = self._later, []
        entries.extend(self.mailbox.take())
        for entry in entries:
            if entry[0] == CANCEL:
                self._cancelled()
                return True
            if entry[0] == GIVE_UP:
                if not self._on:
                    self._later.append(entry)
                elif self._given_up(entry[1]):
                    return True
            elif request is not None:
                action = self._taken(entry[1], request, entry[2])
                if action is None:
                    return True
                actions[entry[1]] = action
        return False

    def _look(self):
        """Between two rounds or in the wait for the teams: see to what was handed in.  True when the game ended
        there."""
        return self._seen(None, None)

    def _between(self):
        """``between_events``: the engine told an event and the seats have it (``BattleLog.add`` calls this through the
        game).  What the seats' side handed in since is seen to now: a give-up lands after this event and before the
        next -- its line and the End are told here, the game is counted here --; the engine goes on with the step, whose
        later events the log takes none of, as it always did after a loss; the driver finds the game wound up when the
        step returns.  Only a give-up or a cancel can be there: nobody is asked while a step is played.

        The line of a surrender is an event too, and telling it calls this again from within: nothing is looked at
        there -- what came meanwhile is not seen to a second time (the game being over, there is no look of the
        session's own)."""
        if self._in_between:
            return
        self._in_between = True
        try:
            self._seen(None, None)
        finally:
            self._in_between = False

    def _taken(self, seat, request, action):
        """A person's answer, as the seat's own check takes it -- what ``Player.gen_valid_action`` and
        ``gen_valid_switch`` made of what a player handed in: the action to hand to the battle (a copy: the
        check writes the move into it), or None when the seat cannot hand it in, which ends the game as aborted."""
        action = dict(action)
        player = self.game.players[seat]
        taken = player.check_valid_action(action) if request.kind == TURN else player.check_valid_switch(action)
        if taken:
            return action
        self._aborted(seat)
        return None

    # ---------------------------------------------------------------- the ends
    def _decided(self):
        """A side lost: counted for the other one and told to the server, as the threaded game did."""
        game, result = self.game, self.battle.result
        game._count_win(self.win_loss)
        if game.server is not None:
            game.server.game_end(game.game_id, self.win_loss, game.log_text)
        winner = None if result.loser is None else 1 - result.loser
        self._wind_up(Outcome(DECIDED, winner, result.loser, result.rounds, None, None))

    def _given_up(self, seat):
        """Seat ``seat`` gave the battle up: ``Game.surrender`` tells the log and the seats; the game is wound up as
        one a side lost, as the threaded game's ``_finalize_aborted_round`` did.  True when the game ended here."""
        game = self.game
        game.surrender(seat)
        if not game.end:                                  # nothing is left to give up: a side lost already
            return False
        if game.log.loser is not None:
            game._count_win(self.win_loss)
            if game.server is not None:
                game.server.game_end(game.game_id, self.win_loss, game.log_text)
        loser = self.battle.loser
        self._wind_up(Outcome(SURRENDER, None if loser is None else 1 - loser, loser, game.Round, seat, None))
        return True

    def _aborted(self, seat):
        """Seat ``seat`` could not hand in an answer: the game is ended (``force_end``, as ``Player.gen_valid_action``
        ends it) and wound up as aborted; nobody lost and nothing is counted."""
        self.game.force_end()
        self._wind_up(Outcome(ABORTED, None, None, self.game.Round, seat, None))

    def _cancelled(self):
        """``cancel()`` was asked for: the game is ended from outside (``force_end``: the seats are told it is over and
        get nothing more) and wound up as cancelled; nothing is counted and the server is not told a result."""
        self.game.force_end()
        self._wind_up(Outcome(CANCELLED, None, None, self.game.Round, None, None))

    def _crashed(self, exc):
        """The engine (or a seat, or a subscriber) raised in the game: the game is a crash.  The traceback goes where
        Python prints that of a thread that died (stderr) and the exception stays with the outcome; the seats are told
        the game is over (``_finish`` ends the game) -- for the desktop window too since batch 4c of the refactor,
        where the thread of the battle used to die and tell it nothing (PENDING_ISSUES 73); nothing is counted."""
        traceback.print_exc()
        if not self._open:            # given up or cancelled between two events a moment before: that end stands
            return
        self._wind_up(Outcome(CRASH, None, None, self.game.Round, None, exc))

    def _wind_up(self, outcome):
        """A game is over: its outcome is kept here, once.  Given up, aborted, cancelled or a crash: a seat that is
        played its messages is shown what it still holds at once -- the rest of the step, and how the game ended
        with it --, as the battle used to stop at the next event.  A side that lost on the field: the last of the
        battle is played as the rest was."""
        self._open = self._on = False
        if outcome.kind != DECIDED:
            for play in self._plays:
                if play is not None:
                    play.drain()
        self.outcomes.append(outcome)
        self._outcome = outcome

    def _finish(self):
        """The session is over: a game that was begun and not wound up (the thread is leaving on something that is not
        an exception of the game) is ended as cancelled; the seats are told that it is over (``Game.force_end``: after
        a game's end they get nothing more than what the game told them), as the threaded game did at its end; and each
        subscriber's ``ended`` is called once, with the outcome of the game that ended last.  What the game or a
        subscriber raises here is printed and does not stop this."""
        game = self.game
        if self._open:
            self._wind_up(Outcome(CANCELLED, None, None, game.Round, None, None))
        try:
            game.force_end()
        except Exception:
            traceback.print_exc()
        for tell in self._ended:
            if tell is not None and self._outcome is not None:
                try:
                    tell(self._outcome)
                except Exception:
                    traceback.print_exc()

    def _told(self, seat, msg):
        """The game sent seat ``seat`` a message: its subscriber takes it, here and now."""
        listener = self._listeners[seat]
        if listener is not None:
            listener(msg)
