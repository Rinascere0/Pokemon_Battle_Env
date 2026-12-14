"""Tests of the session (``session/``): a game driven from one thread.

Run from the repository root::

    python -m unittest tests.test_session -v

They need what ``tests/test_equivalence.py`` needs (the engine, numpy, the strategy AI), and for the samples as seats
that animate the battle take them, the animations of the assets.

What is checked here:

* what the threaded game played is the counterpart (its record, ``tests/equivalence_threaded_game.json.gz``: batch 4e
  of the refactor deleted the game itself; ``tools/equivalence.play_sessioned`` plays a game by the session): the
  fixed scenarios and the nine samples of what the clients are sent, plain and animated, give the same messages seat
  by seat, the same points and the same end when the answers arrive in the order the record has; answers in the order
  of the request give the game ``BattleEnv`` plays;
* the order of the answers is the engine's: they reach ``Battle.step`` as they arrive, and with equal speed that
  decides who moves first (the reproduction of PENDING_ISSUES 157);
* an answer counts for the request it names: a late one, a second one, one given before the ask are neither taken nor
  kept; both seats are told before the session waits; what one seat answered is in nothing the other is told;
* a surrender at every kind of request, and between two rounds as the threaded game had it;
* a game a server has (``between_events``, batch 4d): looked at between two events of a step too -- a give-up lands
  between two lines with the End right after it, and what is handed in while its line is told is not seen to a second
  time; without it nothing is looked at until the step returns;
* ``cancel()``: whoever waits is woken, a decision a computer is making is finished first, the end is wound up once;
* an exception of the engine: a crash, its traceback on stderr, the subscribers told once;
* an answer a seat cannot hand in: the game is aborted and not counted -- a person's and a computer's;
* games in a row are counted as the threaded game counted them;
* a computer's seat is asked as its thread asked it; two computers decide in the order the request names them;
* the battles on this machine are played by the session since batch 4c (``session.match.play``): started as the window
  and the page start one, what the person is told is what the tool's records say a client is sent; closing it
  (``Game.shutdown_and_join``) cancels it -- before the teams, at an ask, while a computer decides -- and the person
  is told it is over once; a game ended from outside in the step that decided it is not counted;
* the differences batch 4c declares (the threaded game as it was is described, no longer run beside them: batch 4e
  deleted it): the person is told when the engine raises where the thread of the battle died and told nothing; a
  second answer to one ask counts for nothing where the threaded game kept the last; a surrender while a switch
  inside the turn is waited for ends the battle at once where the threaded game went on (the order of two
  computers' answers is above, ``ComputerSeats``);
* the terminal's games are played on the calling thread and their record printed; the tier of a game is dealt as it
  always was, with no draw before a game whose tier is named.
"""
import contextlib
import io
import json
import os
import random
import sys
import threading
import time
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import tools.equivalence as E                                                      # noqa: E402
import main.game as main_game                                                      # noqa: E402
import main.utils as utils_mod                                                     # noqa: E402
import session.match as match                                                       # noqa: E402
import session.session as session_mod                                              # noqa: E402
from lib.const import ActionType, Signal, SwitchType                                # noqa: E402
from lib.read_team import parse_team_sheet                                          # noqa: E402
from main.game import END, OFFLINE, START                                           # noqa: E402
from main.player import Player, RandomPlayer                                        # noqa: E402
from session import ABORTED, CANCELLED, CRASH, DECIDED, SURRENDER, Computer, Outcome, Person, Session   # noqa: E402
from tests.test_engine_turn import BREAKER, FODDER                                  # noqa: E402
from tests.test_tiers import pin_random_tier                                        # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(HERE, 'equivalence_scenarios.json'), encoding='utf-8') as _file:
    SCENARIOS = json.load(_file)['scenarios']
# the scenarios a battle is decided in (``tests/test_engine_turn.py`` compares the same ones)
DECIDED_SCENARIOS = ['both_in_turn', 'both_replacement', 'forced_by_foe', 'hazard_faint', 'mega_z', 'several_pauses',
                     'short_game', 'smart', 'struggle', 'u_turn', 'voluntary_switch']
ASSETS = os.path.join(ROOT, 'resource', 'assets', 'fx', 'index.json')
NO_ASSETS = 'the assets hold no animations (resource/assets is not checked out)'
LEAD_OR_SWITCH, MOVE, IN_TURN = Signal.Switch, Signal.Move, Signal.Switch_in_turn


G = E                                   # the session's play of the records is the tool's since batch 4c


class patched(object):
    """An attribute replaced for the duration of the ``with``."""

    def __init__(self, target, name, replacement):
        self.target, self.name, self.replacement = target, name, replacement

    def __enter__(self):
        self.saved = getattr(self.target, self.name)
        setattr(self.target, self.name, self.replacement)
        return self.replacement

    def __exit__(self, *exc):
        setattr(self.target, self.name, self.saved)


class Fixed(Player):
    """A computer's seat whose answers are a rule: the move ``move`` (as a Mega move with ``mega``), and the first
    Pokemon that may come in.  It notes what it was asked: ``(round, 'action')`` or ``(round, 'switch', the type)``;
    ``noted`` is shared by the seats of a game, the order they decided in."""

    noted = None

    def __init__(self, text, move=0, mega=False):
        Player.__init__(self)          # (``Player.mega`` is the seat's Mega flags: the rule's own is ``as_mega``)
        self.text, self.move, self.as_mega, self.asked_for = text, move, mega, []

    def team_tiers(self):
        return None, 'ou'                       # the tier is named: nothing is drawn before the teams

    def set_team(self):
        self.load_team(parse_team_sheet(self.text))
        for pkm in self.pkms:
            pkm.calc_stat(self.env)

    def gen_action(self):
        self.asked_for.append((self.game.Round, 'action'))
        if Fixed.noted is not None:
            Fixed.noted.append(self.pid)
        return {'type': ActionType.Mega if self.as_mega else ActionType.Common, 'item': self.move}

    def gen_switch(self, switch_type):
        self.asked_for.append((self.game.Round, 'switch', switch_type))
        if Fixed.noted is not None:
            Fixed.noted.append(self.pid)
        return {'type': ActionType.Switch, 'item': self.switch_to()}

    def switch_to(self):
        return next(place for place, alive in enumerate(self.alive) if alive and place != self.pivot)


class AtOnce(object):
    """A person's client for these tests: it takes every message the session sends its seat (``told``, and ``sink``
    keeps it as the tool keeps a seat's stream) and answers
    the moment it is asked (``asks``: the signal and the round) -- ``rule(client, asked)``, else the move ``move``, or
    the first Pokemon that may come in (``lead`` for the lead).  ``first(client, asked)`` runs before the answer and
    returns False for the client to answer nothing; ``silent`` answers nothing at all.  ``taken`` is what the session
    answered to each answer it handed in."""

    def __init__(self, session, seat, players, sink=None, move=0, lead=0, first=None, rule=None, silent=False):
        self.session, self.seat, self.players, self.sink = session, seat, players, sink
        self.move, self.lead, self.first, self.rule, self.silent = move, lead, first, rule, silent
        self.told, self.asks, self.taken, self.requests = [], [], [], []      # requests: the number of each ask

    def hear(self, msg):
        self.told.append(msg)
        if self.sink is not None:                       # what the game's server would be told, by seat (``_MessageSink``)
            self.sink.take(self.seat, msg)
        asked = msg.get('action_required')
        if asked not in G.ASKS:
            return
        self.asks.append((asked, self.players[self.seat].game.Round))
        self.requests.append(self.session.request_of(self.seat))
        if self.silent or (self.first is not None and self.first(self, asked) is False):
            return
        action = self.rule(self, asked) if self.rule is not None else None
        self.take(action or self.action(asked))

    def take(self, action):
        """Hand ``action`` in for the ask the seat has now; what the session answered is kept."""
        ok = self.session.submit(self.seat, self.session.request_of(self.seat), action)
        self.taken.append(ok)
        return ok

    def action(self, asked):
        player = self.players[self.seat]
        if asked == MOVE:
            return {'type': ActionType.Common, 'item': self.move}
        if asked == LEAD_OR_SWITCH and player.game.Round == 0:
            return {'type': ActionType.Switch, 'item': self.lead}
        return {'type': ActionType.Switch, 'item': Fixed.switch_to(player)}


class OnAShell(unittest.TestCase):
    """A game on a shell (``tools.equivalence.game_of``) driven by the session: its seats are scripted ones playing the
    team sheets ``seats`` (or whatever makers ``seats`` hold), persons to the session unless ``agents`` says else."""

    def play(self, seats=(BREAKER, FODDER), how=(None, None), agents=None, animated=False, server=None, thread=False,
             games=1, limit=120, between=False, told=None):
        """``how[seat]`` makes the client of that seat: ``None`` answers at once with the first move, ``'silent'`` is
        told and answers nothing, a dictionary is what ``AtOnce`` takes.  The session always runs on a thread of its
        own and is stopped when the test ends (a game that waits for an answer that never comes is a failure, not a
        hang).  Without ``thread`` the game is over when this returns: it must end within ``limit`` seconds; with
        ``thread`` this returns at once, the game on.  ``between`` is the session's ``between_events`` (a server's
        game); ``told(session, line)`` is called on the thread of the session as the game hands a line of the log to
        the seats.  Returns ``(session, clients, sink)``."""
        makers = [G.scripted(seat) if isinstance(seat, str) else seat for seat in seats]
        game, players, sink = G.game_of(makers, server)
        if agents is None:
            adapters = [Person(), Person()]
        elif agents == 'computer':
            adapters = [Computer(players[0]), Person()]
        else:
            adapters = [Computer(players[0]), Computer(players[1])]
        session = Session(game, adapters, games=games, between_events=between)
        self.session, self.game, self.players, self.sink = session, game, players, sink
        self.clients = []
        for seat in (0, 1):
            given = dict(how[seat]) if isinstance(how[seat], dict) else {}
            given.setdefault('silent', how[seat] == 'silent')
            self.clients.append(AtOnce(session, seat, players, sink=sink, **given))
        self.ends = [[], []]
        for seat in (0, 1):
            session.subscribe(self.clients[seat].hear, seat=seat, ended=self.ends[seat].append)
        if told is not None:
            send = game.send_log

            def send_log(line):
                send(line)
                told(session, line)
            game.send_log = send_log
        if animated:
            G.animated(game)
        quiet = open(os.devnull, 'w')                    # the engine prints a lot: not into the test's output
        redirect = contextlib.redirect_stdout(quiet)
        redirect.__enter__()
        self.addCleanup(self.end_the_game, session, redirect, quiet)
        session.start()
        if not thread:
            self.assertTrue(session.join(limit), 'the session did not end within %d s' % limit)
        return session, self.clients, sink

    def end_the_game(self, session, redirect, quiet):
        """At the end of a test: a session still running is cancelled and waited for; the engine's prints are let
        out again."""
        try:
            if session.running:
                session.cancel()
            self.assertTrue(session.join(30), 'the session did not end within 30 s of its cancel')
        finally:
            redirect.__exit__(None, None, None)
            quiet.close()

    def assert_told_it_is_over_once(self, seats=(0, 1)):
        """Every seat of ``seats`` (a person's: a computer's is told nothing) got the End once and nothing after it;
        both subscribers were told the outcome once."""
        outcome = self.session.outcome
        self.assertEqual(self.ends, [[outcome], [outcome]])
        for uid in seats:
            ends = [event for event in self.sink.streams[uid]
                    if event[0] == 'msg' and event[1]['action_required'] == Signal.End]
            self.assertEqual([(event[1]['log'],) for event in ends], [('',)], uid)
            self.assertIs(self.sink.streams[uid][-1], ends[-1], uid)
        self.assertEqual((self.game.end, self.game.status), (True, END))


# ---------------------------------------------------------------- the threaded game is the counterpart
_PLAYS = []


def plays():
    """``{scenario: (job, record, threaded, mine)}``: the decided scenarios, each recorded through ``BattleEnv``, played
    by the session with the answers in the order the record has; ``threaded`` is what the threaded game played each of
    them to -- its record (``E.threaded_record``), made before batch 4e of the refactor deleted it -- once for the
    whole run."""
    if not _PLAYS:
        recorded = E.threaded_record()['scenarios']
        out = {}
        for name in DECIDED_SCENARIOS:
            spec = SCENARIOS[name]
            job = E.job_of(spec['seats'], tuple(spec['presets']), spec['seed'], spec.get('samples'))
            played = G.quiet(E.play_env, job, spec.get('mode', 'engine'))
            record = {'points': played['points'], 'trace': played['trace'], 'final': played['final']}
            out[name] = (job, record, recorded[name], G.quiet(G.play_sessioned, [(record, job)]))
        _PLAYS.append(out)
    return _PLAYS[0]


_SAMPLES = []


def samples():
    """``(spec, jobs, threaded)``: the nine samples and what the threaded game played each of them to (its record,
    ``E.threaded_record``), once for the run."""
    if not _SAMPLES:
        spec, jobs = E._ui_spec(os.path.join(HERE, 'equivalence_ui_samples.json'),
                                os.path.join(HERE, 'equivalence_scenarios.json'))
        _SAMPLES.append((spec, jobs, E.threaded_record()['samples']))
    return _SAMPLES[0]


class TheThreadedGameIsTheCounterpart(unittest.TestCase):
    """The threaded game (``Game.mainloop``) is what the session is held to.  Batch 4e of the refactor deleted it: what
    it played is kept in ``tests/equivalence_threaded_game.json.gz`` (``E.threaded_record``), and the session is held
    to that."""

    def test_the_fixed_scenarios_are_the_threaded_game_message_for_message(self):
        """The scenarios ``tests/test_engine_turn.py`` holds the session's game to the kernel with, each played by the
        session with its answers arriving as the record has them: every message of every seat, what each seat did, how
        the server is told it ended -- the same as the threaded game's; the points the same too."""
        compared = 0
        for name, (job, record, threaded, mine) in plays().items():
            self.assertEqual(mine['messages'], threaded['messages'], name)
            self.assertEqual(mine['streams'], threaded['streams'], name)
            self.assertEqual(mine['ended'], threaded['ended'], name)
            self.assertIsNone(E.compare_game(threaded, mine), name)
            outcome = mine['outcomes'][-1]
            self.assertEqual((outcome.kind, outcome.winner, outcome.loser, outcome.rounds),
                             (DECIDED, record['final']['winner'], 1 - record['final']['winner'],
                              record['final']['rounds']), name)
            compared += len(mine['messages'])
        self.assertGreater(compared, 4000)

    def test_answers_in_the_order_of_the_request_are_the_game_battleenv_plays(self):
        """The records are ``BattleEnv``'s, whose answers come in the order of the request: the session's game is that
        one -- at every decision point what the seat saw, what it was allowed, what happened, what it did -- and it
        ends the same."""
        for name, (job, record, _, mine) in plays().items():
            self.assertIsNone(E.compare_game(record, mine), name)
            self.assertEqual((mine['final']['outcome'], mine['final']['winner'], mine['final']['rounds']),
                             ('decided', record['final']['winner'], record['final']['rounds']), name)

    def test_the_nine_samples_are_the_threaded_game_message_for_message(self):
        """What the clients are sent, sample by sample (``tests/equivalence_ui_samples.json``: the opening, moves, Mega
        and Z, a switch inside the turn, both sides replacing, giving up, a rematch, a client that comes back): the
        stream of each seat and the games are the threaded game's, and the games the session played in full are the
        record's, point by point."""
        spec, jobs, threaded = samples()
        self.assertEqual(len(spec), 9)
        for sample in spec:
            where = sample['name']
            mine = G.quiet(G.play_sample, sample, jobs)
            self.assertEqual(mine['streams'], threaded[where]['streams'], where)
            self.assertEqual(mine['games'], threaded[where]['games'], where)
            self.assertEqual(len(mine['live']), len(threaded[where]['games']), where)
            for want, got in zip(threaded[where]['games'], mine['live']):
                self.assertIsNone(E.compare_game(want, got), where)

    def _beat_as_v1(self, beat, where):
        """Validate PR #125's declared v2 beat-cue patches and project a beat back to the frozen v1 wire shape
        recorded in ``tests/equivalence_threaded_game.json.gz`` before PR #125.

        Returns ``(v1_beat, non_null_cue_patches)``.
        """
        from ui import fx_plan
        version = beat.get('v')
        if version == 1:
            self.assertEqual(sorted(beat), ['kind', 'parts', 'v'], where)
            return beat, 0
        self.assertEqual(version, 2, where)
        self.assertEqual(sorted(beat), ['cues', 'kind', 'parts', 'v'], where)
        cues = beat['cues']
        self.assertIsInstance(cues, list, where)
        self.assertEqual(len(cues), len(fx_plan.plan(beat, None, 1)['cues']), where)
        non_null = 0
        for patch in cues:
            if patch is None:
                continue
            self.assertIsInstance(patch, list, where)
            self.assertTrue(patch, where)
            for change in patch:
                self.assertIsInstance(change, list, where)
                self.assertIn(len(change), (2, 3), where)
                self.assertIsInstance(change[0], list, where)
                self.assertTrue(change[0], where)
            non_null += 1
        projected = dict(beat, v=1)
        del projected['cues']
        return projected, non_null

    def _msg_as_v1(self, msg, where):
        """Return ``(msg_with_v1_beat, non_null_cue_patches)`` without mutating ``msg``."""
        if not isinstance(msg, dict) or 'beat' not in msg:
            return msg, 0
        projected, non_null = self._beat_as_v1(msg['beat'], where)
        return dict(msg, beat=projected), non_null

    @unittest.skipUnless(os.path.exists(ASSETS), NO_ASSETS)
    def test_the_samples_as_seats_that_animate_the_battle_take_them(self):
        """The same with seats that animate the battle (a beat a message), a scenario too -- and the same again.

        The frozen counterpart in ``tests/equivalence_threaded_game.json.gz`` predates PR #125 (``beat.v == 1``);
        since PR #125 animated beats carry per-cue standing patches (``beat.v == 2``, ``beat['cues']``).  Each beat's
        v2 cues are validated here and projected back to v1 so everything else stays held to the frozen recording,
        while the repeat check compares the full v2 messages verbatim."""
        spec, jobs, _ = samples()
        animated = E.threaded_record()['samples_animated']
        for sample in spec:
            where = sample['name']
            mine = G.quiet(G.play_sample, sample, jobs, animate=True)
            projected_streams, v2_patches = [], 0
            for stream in mine['streams']:
                projected = []
                for event in stream:
                    if event[0] == 'msg':
                        msg, non_null = self._msg_as_v1(event[1], where)
                        v2_patches += non_null
                        projected.append([event[0], msg])
                    else:
                        projected.append(event)
                projected_streams.append(projected)
            self.assertEqual(projected_streams, animated[where]['streams'], where)
            self.assertGreater(v2_patches, 0, where)
            self.assertEqual(len(mine['live']), len(animated[where]['games']), where)
            for want, got in zip(animated[where]['games'], mine['live']):
                self.assertIsNone(E.compare_game(want, got), where)
            beats = [event for event in mine['streams'][0] if event[0] == 'msg' and 'beat' in event[1]]
            self.assertTrue(beats, where)
        job, record, _, _ = plays()['u_turn']
        threaded = E.threaded_record()['animated']['u_turn']
        mine = G.quiet(G.play_sessioned, [(record, job)], animate=True)
        again = G.quiet(G.play_sessioned, [(record, job)], animate=True)
        projected_msgs, u_turn_patches = [], 0
        for uid, msg in mine['messages']:
            projected, non_null = self._msg_as_v1(msg, 'u_turn')
            u_turn_patches += non_null
            projected_msgs.append([uid, projected])
        self.assertEqual(projected_msgs, threaded['messages'])
        self.assertGreater(u_turn_patches, 0)
        self.assertEqual(again['messages'], mine['messages'])


# ---------------------------------------------------------------- the order of the answers
class TheOrderOfTheAnswers(unittest.TestCase):

    @staticmethod
    def fodder(order):
        """Two teams of ``FODDER`` (Magikarp, all of one speed), the generator seeded with 1: both lead with place 0,
        seat 0 splashes (its slot 0) and seat 1 tackles (its slot 1), the answers to both asks handed in in ``order``.
        The game is given up there (the script is at its end)."""
        points = []
        for kind, actions in (('lead', (12, 12)), ('turn', (0, 1))):
            points.extend({'pid': pid, 'kind': kind, 'action': actions[pid]} for pid in order)
        return G.quiet(G.play_sessioned, [(dict(points=points), {'teams': [FODDER, FODDER], 'seed': 1})])

    @staticmethod
    def leads_and_first_turn(played):
        """``(the seats whose leads entered, in their order; (seat, move) of the first turn, in the order played)``."""
        leads = [event['actor']['$player'][0] for event in played['points'][2]['events'] if event['event'] == 'switch']
        moves = [(event['actor']['$mon'][0], event['val']) for event in played['final']['events'] if event['event'] == 'use']
        return leads, moves

    def test_the_answers_reach_the_engine_in_the_order_they_arrive(self):
        """Seat 1 answers first (its answer is handed in first): that is the order ``Battle.step`` is given the answers
        of the lead request and of the first turn in.  As the threaded game's ``_asked`` handed them to the flow
        (until batch 4e of the refactor deleted it)."""
        handed, battle = [], session_mod.Battle

        class Recording(battle):
            def step(self, request_id, actions):
                handed.append((request_id, list(actions)))
                return battle.step(self, request_id, actions)

        with patched(session_mod, 'Battle', Recording):
            self.fodder((1, 0))
        self.assertEqual(handed, [(1, [1, 0]), (2, [1, 0])])

    def test_the_order_decides_the_leads_and_who_moves_first_of_one_speed(self):
        """PENDING_ISSUES 157: the same teams, seed and moves, only the order of the answers the other way round: the
        leads enter the other way round, and of two Pokemon of one speed the other one moves first -- the same draw of
        the coin, made on the list the other way round.  Another game."""
        leads, moves = self.leads_and_first_turn(self.fodder((0, 1)))
        other_leads, other_moves = self.leads_and_first_turn(self.fodder((1, 0)))
        self.assertEqual((leads, other_leads), ([0, 1], [1, 0]))
        self.assertEqual((moves, other_moves), ([(1, 'Tackle'), (0, 'Splash')], [(0, 'Splash'), (1, 'Tackle')]))


# ---------------------------------------------------------------- which request an answer counts for
class WhichRequestAnAnswerCountsFor(OnAShell):

    def test_an_answer_counts_for_the_request_it_names_and_for_no_other(self):
        """Before it answers, the client of seat 1 hands in what a late click, an early one and a second one would:
        none is taken; the game is the one without them."""
        tries = []

        def stray(client, asked):
            person, session = client.session.agents[1], client.session
            now = session.request_of(1)
            self.assertEqual(person.asked, now)
            action = {'type': ActionType.Common, 'item': 0}
            tries.append(session.submit(1, now + 1, action))          # the request after: not this one's answer
            tries.append(session.submit(1, now - 1, action))          # the request before: late
            tries.append(session.submit(1, None, action))             # no request named
            self.assertTrue(person.answer(client.action(asked)))      # the way a client answers: through its seat
            tries.append(person.answer(action))                       # a second answer to the same ask

        self.play(how=(None, {'first': stray}))
        messages, asks = self.sink.messages, list(self.clients[1].asks)
        self.assertGreater(len(asks), 10)
        self.assertEqual(tries, [False] * (4 * len(asks)))
        again = self.play()
        self.assertEqual(again[2].messages, messages)

    def test_an_answer_given_before_the_ask_is_not_kept_for_that_ask(self):
        """Asked for its lead, the client of seat 1 hands in a move "for the ask to come" with that ask's number: it is
        not taken, and when the ask comes the seat is asked all the same.  (What a server's seat kept so was
        ``Unnumbered``, former PENDING_ISSUES 95, until batch 4g of the refactor gave the online protocol the number of the
        ask; the thread of a ``myPlayer`` kept it until batch 4e.)"""
        asked, early = threading.Event(), []

        def lead_only(client, sign):
            if sign == LEAD_OR_SWITCH and client.players[1].game.Round == 0:
                client.take(client.action(sign))
                early.append(client.session.submit(1, 2, {'type': ActionType.Common, 'item': 0}))
                return False
            if sign == MOVE:
                asked.set()
            return False                                            # asked for a move: it answers nothing

        self.play(how=(None, {'first': lead_only}), thread=True)
        self.assertTrue(asked.wait(10))
        time.sleep(0.2)
        self.assertEqual((early, self.session.running, self.session.request_of(1)), ([False], True, 2))
        self.session.cancel()
        self.assertTrue(self.session.join(10))
        self.assertEqual(self.session.outcome.kind, CANCELLED)

    def test_both_seats_are_told_before_the_session_waits(self):
        """Seat 0 is told first at an ask of both seats.  The answer of seat 1 handed in at that moment (its client on
        another thread, asked by a message that is on its way) counts for that request: the session registered
        the ask of both seats before it told the first.  (Seat 1's answer comes first here, and the order is the
        engine's: another game than one whose clients answer in their turn.)"""
        seen = []

        def for_the_other(client, asked):
            """An ask of both seats: the answer of seat 1 first (it was not told this ask yet), then seat 0's own."""
            session, other = client.session, self.clients[1]
            if session.request_of(0) == session.request_of(1):
                seen.append((not other.requests or other.requests[-1] != session.request_of(0),
                             other.take(other.action(asked))))

        self.play(how=({'first': for_the_other}, None))
        both = [ask for ask in self.clients[0].asks if ask[0] == MOVE or (ask[0] == LEAD_OR_SWITCH and ask[1] == 0)]
        self.assertGreater(len(both), 10)
        self.assertEqual(len(seen), len(both))                           # every ask of both seats went this way
        self.assertEqual(seen, [(True, True)] * len(seen))
        self.assertEqual(self.session.outcome.kind, DECIDED)

    def test_what_one_seat_answered_is_in_nothing_the_other_is_told(self):
        """Seat 0 answers its move with a switch; seat 1 has not answered yet: nothing is sent to seat 1 in between,
        and the battle as seat 1 would be told it is what it was told when it was asked."""
        asked, answered = threading.Event(), threading.Event()
        at_ask = {}

        def told_only(client, sign):
            if sign == MOVE:                             # asked for its first move: it keeps what it was told
                at_ask['state'], at_ask['sent'] = E.freeze(self.game.get_state(1))[0], len(self.sink.streams[1])
                asked.set()
                return False                             # and answers nothing

        def switches(client, sign):
            if sign == MOVE and client.players[0].game.Round == 1:
                client.take({'type': ActionType.Switch, 'item': 1})
                answered.set()
                return False

        self.play(how=({'first': switches}, {'first': told_only}), thread=True)
        self.assertTrue(asked.wait(10) and answered.wait(10))
        time.sleep(0.2)
        self.assertEqual(len(self.sink.streams[1]), at_ask['sent'])
        self.assertEqual(E.freeze(self.game.get_state(1))[0], at_ask['state'])
        self.assertEqual((self.sink.streams[1][-1][0], self.sink.streams[1][-1][1]['action_required']), ('msg', MOVE))
        self.session.cancel()
        self.assertTrue(self.session.join(10))


# ---------------------------------------------------------------- giving up
class GivingUp(OnAShell):

    def test_a_seat_may_give_up_at_every_kind_of_request(self):
        """Seat 1 gives the battle up while seat 0 is asked for its lead, for a move, for a switch inside the turn, and
        while seat 1 itself is asked for a replacement: the line of the surrender, then the End, to both seats; the
        battle is seat 0's and counted so; the server is told once.  (The threaded game, until batch 4e of the refactor
        deleted it, saw no surrender while it waited for a switch inside the turn; the session ends the battle at
        once.)"""
        round_of = {'lead': 0, 'turn': 1, 'in_turn': 1, 'switch': 2}
        for kind in round_of:
            if kind == 'in_turn':                     # seat 0 is asked for the switch: its client has seat 1 give up
                def first(client, asked, kind=kind):
                    if asked == IN_TURN:
                        client.session.agents[1].give_up()
            else:
                def first(client, asked, kind=kind):
                    later = client.players[client.seat].game.Round > 0
                    if (asked == MOVE if kind == 'turn' else asked == LEAD_OR_SWITCH and (later == (kind == 'switch'))):
                        client.session.agents[1].give_up()
            how = [None, None]
            how[0 if kind == 'in_turn' else 1] = {'first': first}
            self.play(how=how)
            outcome = self.session.outcome
            self.assertEqual(outcome[:5], (SURRENDER, 0, 1, round_of[kind], 1), kind)
            self.assertEqual((self.session.win_loss, self.sink.ended['win_loss']), ([1, 0], [1, 0]), kind)
            self.assertTrue(self.sink.ended['log'].endswith('BJK surrendered!\n'), kind)
            for uid in (0, 1):
                self.assertEqual([(e[1]['log'], e[1]['action_required']) for e in self.sink.streams[uid][-2:]],
                                 [('BJK surrendered!', None), ('', Signal.End)], kind)
            if kind == 'in_turn':
                self.assertEqual(self.sink.streams[0][-3][1]['action_required'], IN_TURN)    # the ask, at once the end
            self.assert_told_it_is_over_once()

    def test_a_give_up_between_two_rounds_is_what_the_threaded_game_made_of_it(self):
        """A client of seat 1 asks to give up the moment the step that ended a round is over: the messages the session
        makes of it are the threaded game's (its record: the same experiment was played on it before batch 4e deleted
        it)."""
        job, record, _, _ = plays()['short_game']
        theirs = E.threaded_record()['give_up_between_two_rounds']
        battle = session_mod.Battle

        class AskingBattle(battle):
            asked = False

            def step(self, request_id, actions):
                out = battle.step(self, request_id, actions)
                if not AskingBattle.asked and self.pending is None and not self.done and self.flow._at is None:
                    AskingBattle.asked = True
                    self.game.client[0]._session.surrender(1)    # the game's receiver knows the session
                return out

        with patched(session_mod, 'Battle', AskingBattle):
            mine = G.quiet(G.play_sessioned, [(record, job)])
        self.assertTrue(AskingBattle.asked)
        self.assertEqual(mine['streams'], theirs['streams'])
        self.assertEqual(mine['ended'], theirs['ended'])
        self.assertEqual(mine['outcomes'][-1][:5], (SURRENDER, 0, 1, theirs['rounds'], 1))


# ---------------------------------------------------------------- cancelling
class Cancelling(OnAShell):

    def test_cancel_wakes_whoever_waits_and_the_end_is_wound_up_once(self):
        """Seat 1 is asked and never answers.  ``cancel()`` ends the wait: the thread of the session is gone, the
        seats were told the End once, the subscribers the outcome once; nothing is counted and the server is not told."""
        asked = threading.Event()

        def never(client, sign):
            if sign == LEAD_OR_SWITCH and client.players[client.seat].game.Round == 0:
                asked.set()
            return False

        self.play(how=(None, {'first': never}), thread=True)
        self.assertTrue(asked.wait(10))
        self.assertTrue(self.session.cancel())
        self.assertFalse(self.session.cancel())
        self.assertTrue(self.session.join(10))
        self.assertFalse(self.session.running)
        self.assertEqual(self.session.outcome[:5], (CANCELLED, None, None, 0, None))
        self.assertEqual((self.session.win_loss, self.sink.ended), ([0, 0], None))
        self.assert_told_it_is_over_once()

    def test_a_decision_a_computer_is_making_is_finished_before_a_cancel_takes_effect(self):
        """A computer's seat is asked and decides slowly.  ``cancel()`` meanwhile: the decision is finished (it cannot
        be interrupted), its answer is not handed to the engine, and the session ends as cancelled."""
        deciding, go = threading.Event(), threading.Event()

        class Slow(Fixed):
            def gen_switch(self, switch_type):
                deciding.set()
                go.wait(10)
                return Fixed.gen_switch(self, switch_type)

        self.play(seats=(lambda sink: Slow(FODDER), BREAKER), agents='computer', thread=True)
        self.assertTrue(deciding.wait(10))
        self.assertTrue(self.session.cancel())
        self.assertFalse(self.session.join(0.3))                 # still deciding
        self.assertIsNone(self.session.outcome)
        go.set()
        self.assertTrue(self.session.join(10))
        self.assertEqual(self.session.outcome[:5], (CANCELLED, None, None, 0, None))
        self.assertEqual((self.session.battle.pending.kind, self.session.battle.pending.id, self.game.Round), ('lead', 1, 0))
        self.assertEqual(self.players[0].asked_for, [(0, 'switch', SwitchType.End_turn)])
        self.assertEqual((self.session.win_loss, self.sink.ended), ([0, 0], None))
        self.assert_told_it_is_over_once(seats=(1,))            # the computer's seat is told nothing

    def test_a_cancel_that_comes_while_a_round_is_played_is_seen_before_the_next_round_opens(self):
        """The window closes while the engine plays a round (a game of this machine: nothing is looked at between two
        events of a step): the cancel is seen the moment the step is over, before the next round opens -- nobody is
        asked for that round and the line that opens it is not told.  (What the threaded game did with a game ended
        between two rounds, until batch 4e of the refactor deleted it.)"""
        test, battle, opened = self, session_mod.Battle, []

        class Counting(battle):
            def step(self, request_id, actions):
                out = battle.step(self, request_id, actions)
                if opened and self.pending is None and not self.done:
                    test.session.cancel()           # a round was opened, and the step that ended it is over
                return out

            def next_round(self):
                opened.append(self.flow.round)
                return battle.next_round(self)

        with patched(session_mod, 'Battle', Counting):
            self.play()
        self.assertEqual(opened, [1])                            # round 1 was opened; round 2 never
        self.assertEqual((self.game.Round, self.session.outcome[:5]), (2, (CANCELLED, None, None, 2, None)))
        self.assertEqual((self.session.win_loss, self.sink.ended), ([0, 0], None))    # the counter already names the round to come
        self.assertFalse([ask for client in self.clients for ask in client.asks if ask[1] > 1])   # nobody was asked for round 2
        self.assert_told_it_is_over_once()


# ---------------------------------------------------------------- the engine raising, answers not taken
class WhenItGoesWrong(OnAShell):

    def test_an_exception_of_the_engine_ends_the_game_as_a_crash(self):
        """The engine raises in a step: the traceback goes to stderr, the game is a crash that keeps the exception,
        the seats are told the End once (a desktop window today waits for ever, PENDING_ISSUES 73), the subscribers
        are told once, nothing is counted."""
        error = RuntimeError('the engine broke')

        def boom(*args, **kwargs):
            raise error

        said = io.StringIO()
        with patched(utils_mod.Utils, 'match_up', boom):
            with contextlib.redirect_stderr(said):
                self.play()
        outcome = self.session.outcome
        self.assertEqual(outcome[:5], (CRASH, None, None, 0, None))
        self.assertIs(outcome.error, error)
        self.assertIn('Traceback (most recent call last):', said.getvalue())
        self.assertIn('RuntimeError: the engine broke', said.getvalue())
        self.assertEqual((self.session.win_loss, self.sink.ended), ([0, 0], None))
        self.assert_told_it_is_over_once()

    def test_a_person_s_answer_that_its_seat_cannot_hand_in_aborts_the_game(self):
        """The client of seat 1 picks a Mega move its Pokemon cannot make: the seat's own check refuses it; the game is
        aborted by that seat and not counted, as a refused action always ended a game."""
        self.play(how=(None, {'rule': lambda client, asked: {'type': ActionType.Mega, 'item': 0} if asked == MOVE else None}))
        outcome = self.session.outcome
        self.assertEqual(outcome[:5], (ABORTED, None, None, 1, 1))
        self.assertEqual((self.session.win_loss, self.sink.ended), ([0, 0], None))
        self.assertEqual(self.clients[1].asks[:2], [(LEAD_OR_SWITCH, 0), (MOVE, 1)])
        self.assertEqual(self.clients[1].taken, [True, True])     # handed in; refused by the seat's check
        self.assertEqual([(e[1]['log'], e[1]['action_required']) for e in self.sink.streams[1][-2:]],
                         [('', MOVE), ('', Signal.End)])
        self.assert_told_it_is_over_once()

    def test_a_computer_s_answer_that_its_seat_cannot_hand_in_aborts_the_game(self):
        """The same of a computer's seat: ``gen_valid_action`` finds its answer refused and ends the game itself, as
        it always did; the session winds it up as aborted by that seat."""
        self.play(seats=(lambda sink: Fixed(BREAKER, mega=True), BREAKER), agents='computer')
        outcome = self.session.outcome
        self.assertEqual(outcome[:5], (ABORTED, None, None, 1, 0))
        self.assertEqual(self.players[0].asked_for, [(0, 'switch', SwitchType.End_turn), (1, 'action')])
        self.assertEqual((self.session.win_loss, self.sink.ended), ([0, 0], None))
        self.assert_told_it_is_over_once(seats=(1,))            # the computer's seat is told nothing


# ---------------------------------------------------------------- looked at between two events: a server's game
class After(object):
    """What ``OnAShell.play`` is told (``told``): counts the lines the game hands the seats after the line ``marker``
    and calls ``what(session)`` once, right after the ``after``-th of them (``0``: right after ``marker`` itself).
    ``lines`` is every line as it was told, stripped; ``count`` is None until ``marker`` came."""

    def __init__(self, marker, after, what):
        self.marker, self.after, self.what = marker, after, what
        self.count, self.lines = None, []

    def __call__(self, session, line):
        line = line.strip()
        self.lines.append(line)
        if self.count is None:
            if line == self.marker:
                self.count = 0
                if self.after == 0:
                    self.what(session)
        else:
            self.count += 1
            if self.count == self.after:
                self.what(session)


class LookedAtBetweenTwoEvents(OnAShell):
    """A game a server has on a session (``between_events``, batch 4d of the refactor): the session looks at what the
    seats' side handed in between two events of a step too, not only where it waits.  The first turn of BREAKER
    against FODDER tells ten lines after the line that opens it; the switch U-turn forces inside the turn is asked
    for after the second, so the turn is two steps: two lines, then eight."""

    def at(self, told, between=True):
        """The game with ``told`` (an ``After``): ``(session, clients, sink, the lines told)``."""
        session, clients, sink = self.play(between=between, told=told, limit=30)
        return session, clients, sink, told.lines

    def test_a_give_up_that_comes_while_a_turn_is_played_lands_between_two_events(self):
        """Seat 1 gives the battle up the moment the fourth line of the first turn was told, while the engine plays
        the step.  The line of the surrender comes right after that line and the End right after it, to both seats:
        none of the six lines the step goes on to tell, and nobody is asked for anything in between.  Counted for
        seat 0; the server is told once."""
        session, clients, sink, lines = self.at(After('Round 1', 4, lambda session: session.surrender(1)))
        self.assertEqual((len(lines) - lines.index('Round 1') - 1, lines[-1]), (5, 'BJK surrendered!'))
        self.assertEqual(session.outcome[:5], (SURRENDER, 0, 1, 1, 1))
        self.assertEqual((session.win_loss, sink.ended['win_loss']), ([1, 0], [1, 0]))
        self.assertTrue(sink.ended['log'].endswith('BJK surrendered!\n'))
        self.assertEqual((clients[0].asks[-1], clients[1].asks[-1]), ((IN_TURN, 1), (MOVE, 1)))    # nothing asked since
        for uid in (0, 1):
            self.assertEqual([(e[1]['log'].strip(), e[1]['action_required']) for e in sink.streams[uid][-4:]],
                             [(lines[-3], None), (lines[-2], None), ('BJK surrendered!', None), ('', Signal.End)], uid)
        self.assertEqual((sink.streams[0][-5][1]['log'], sink.streams[0][-5][1]['action_required']), ('', IN_TURN))
        self.assert_told_it_is_over_once()

    def test_a_give_up_right_after_a_round_opens_is_seen_before_that_round_asks(self):
        """Seat 1 gives the battle up the moment the line that opens the second round was told: the surrender comes
        right after it, the moves of that round are not asked for, and the session ends there."""
        session, clients, sink, lines = self.at(After('Round 2', 0, lambda session: session.surrender(1)))
        self.assertEqual(lines[-2:], ['Round 2', 'BJK surrendered!'])
        self.assertEqual(session.outcome[:5], (SURRENDER, 0, 1, 2, 1))
        self.assertEqual((session.win_loss, sink.ended['win_loss']), ([1, 0], [1, 0]))
        self.assertEqual((clients[0].asks[-1], clients[1].asks[-1]), ((IN_TURN, 1), (MOVE, 1)))    # not the second round
        for uid in (0, 1):
            self.assertEqual([(e[1]['log'].strip(), e[1]['action_required']) for e in sink.streams[uid][-3:]],
                             [('Round 2', None), ('BJK surrendered!', None), ('', Signal.End)], uid)
        self.assert_told_it_is_over_once()

    def test_without_between_events_nothing_is_looked_at_until_the_step_returns(self):
        """The same moment on a game of this machine (no ``between_events``, as batch 4c plays it): nothing is looked
        at from the moment the answers are handed to the step until it returns -- all ten lines of the turn are told,
        then the surrender and the End."""
        session, clients, sink, lines = self.at(After('Round 1', 4, lambda session: session.surrender(1)), between=False)
        self.assertIsNone(self.game.between_events)
        self.assertEqual((len(lines[lines.index('Round 1') + 1:-1]), lines[-1]), (10, 'BJK surrendered!'))
        self.assertEqual(session.outcome[:5], (SURRENDER, 0, 1, 2, 1))
        for uid in (0, 1):
            self.assertEqual([(e[1]['log'].strip(), e[1]['action_required']) for e in sink.streams[uid][-2:]],
                             [('BJK surrendered!', None), ('', Signal.End)], uid)
        self.assert_told_it_is_over_once()

    def test_a_cancel_that_comes_while_the_line_of_a_surrender_is_told_leaves_that_end(self):
        """Seat 1 gives the battle up after the fourth line of the first turn, and while the line of that surrender is
        being told -- a server's pause there is 0.2 s -- the game is ended from outside and the session cancelled, as
        a seat taken out does it.  The surrender's end stands: the win is counted once, the server is told once, and
        the session keeps one outcome -- what was handed in meanwhile is not seen to a second time."""
        asked, after = [], After('Round 1', 4, lambda session: session.surrender(1))

        def told(session, line):
            after(session, line)
            if line.strip().endswith('surrendered!'):
                asked.append((session.game.force_end(), session.cancel()))   # from within the line's own telling
        self.play(between=True, told=told, limit=30)
        self.assertEqual(asked, [(None, True)])
        self.assertEqual(self.session.outcomes, [self.session.outcome])
        self.assertEqual(self.session.outcome[:5], (SURRENDER, 0, 1, 1, 1))
        self.assertEqual((self.session.win_loss, self.sink.ended['win_loss']), ([1, 0], [1, 0]))
        self.assertTrue(self.sink.ended['log'].endswith('BJK surrendered!\n'))
        for uid in (0, 1):                         # the End of the outside end and the battle's own: as the threaded game told it
            self.assertEqual([(e[1]['log'], e[1]['action_required']) for e in self.sink.streams[uid][-3:]],
                             [('BJK surrendered!', None), ('', Signal.End), ('', Signal.End)], uid)

    def test_the_engine_raising_after_a_give_up_between_two_events_leaves_that_end(self):
        """Seat 1 gives the battle up the moment the first line of the first turn was told, and the surrender is seen
        to between that line and the next; the engine raises in the damage of that very move, after it.  The game
        stays what it was wound up as between the two events -- a surrender, counted for seat 0, the End told
        there --: one outcome, and the traceback on stderr."""
        error, given = RuntimeError('the engine broke after the surrender'), []
        calc_dmg = utils_mod.Utils.calc_dmg

        def broken(utils, *args, **kwargs):
            if given:
                raise error
            return calc_dmg(utils, *args, **kwargs)

        def told(session, line):
            after(session, line)
            if line.strip().endswith('surrendered!'):
                given.append(True)
        after = After('Round 1', 1, lambda session: session.surrender(1))
        said = io.StringIO()
        with patched(utils_mod.Utils, 'calc_dmg', broken), contextlib.redirect_stderr(said):
            self.play(between=True, told=told, limit=30)
        self.assertEqual((given, self.session.outcomes == [self.session.outcome]), ([True], True))
        self.assertEqual(self.session.outcome[:5], (SURRENDER, 0, 1, 1, 1))
        self.assertEqual((self.session.win_loss, self.sink.ended['win_loss']), ([1, 0], [1, 0]))
        self.assertIn('RuntimeError: the engine broke after the surrender', said.getvalue())
        self.assert_told_it_is_over_once()

    def test_a_cancel_between_two_events_ends_the_game_there_and_the_session_with_the_step(self):
        """``cancel()`` the moment the fourth line of the first turn was told, as a seat taken out asks for it: the
        game is wound up as cancelled there -- the End told to both seats, nothing counted, the server not told --;
        and when the step is played out the session is over: nothing more is told, nobody is asked for anything."""
        session, clients, sink, lines = self.at(After('Round 1', 4, lambda session: session.cancel()))
        self.assertEqual(session.outcomes, [session.outcome])             # wound up once, where the cancel was seen
        self.assertEqual(session.outcome[:5], (CANCELLED, None, None, 1, None))
        self.assertEqual((session.win_loss, sink.ended, session.running), ([0, 0], None, False))
        self.assertEqual((clients[0].asks[-1], clients[1].asks[-1]), ((IN_TURN, 1), (MOVE, 1)))
        opened = lines.index('Round 1')
        self.assertEqual(len(lines[opened + 1:]), 10)                        # the step was played out; nothing more told
        for uid in (0, 1):
            self.assertEqual([(e[1]['log'].strip(), e[1]['action_required']) for e in sink.streams[uid][-3:]],
                             [(lines[opened + 3], None), (lines[opened + 4], None), ('', Signal.End)], uid)
        self.assertEqual((sink.streams[0][-4][1]['log'], sink.streams[0][-4][1]['action_required']), ('', IN_TURN))
        self.assert_told_it_is_over_once()


# ---------------------------------------------------------------- several games
class Counting(E._MessageSink):
    """The game's server, keeping every ``game_end``: ``(the record it was told, the log of the game)``."""

    def __init__(self):
        E._MessageSink.__init__(self)
        self.ends = []

    def game_end(self, game_id, win_loss, log):
        self.ends.append((list(win_loss), log))
        E._MessageSink.game_end(self, game_id, win_loss, log)


def narratives(messages):
    """What the seats are told and asked (``(seat, line, signal)``), game by game -- a game opens with its line --,
    without the End."""
    out = [[]]
    for uid, msg in messages:
        if uid == 0 and msg['log'].startswith('The game between ') and out[-1]:
            out.append([])
        if msg['action_required'] != Signal.End:
            out[-1].append((uid, msg['log'], msg['action_required']))
    return out


class SeveralGames(unittest.TestCase):

    def test_games_in_a_row_are_counted_as_the_threaded_game_counted_them(self):
        """Three scenarios on one session, the seats the same: what the seats are told and asked in every game is
        what the threaded game's was (batch 4e of the refactor deleted it); the record is the sum of what it counted
        for each; the server is told after every game; the seats are told the End once, at the end."""
        played = [plays()[name] for name in ('short_game', 'u_turn', 'hazard_faint')]
        server = Counting()
        mine = G.quiet(G.play_sessioned, [(record, job) for job, record, _, _ in played], server=server)
        total, expected = [0, 0], []
        for _, _, threaded, _ in played:
            total = [won + more for won, more in zip(total, threaded['ended']['win_loss'])]
            expected.append((total, threaded['ended']['log']))
        self.assertEqual(server.ends, expected)
        self.assertEqual((mine['win_loss'], mine['ended']), (total, {'win_loss': total, 'log': expected[-1][1]}))
        self.assertEqual([(o.kind, o.winner, o.loser, o.rounds) for o in mine['outcomes']],
                         [(DECIDED, t['final']['winner'], 1 - t['final']['winner'], t['final']['rounds'])
                          for _, _, t, _ in played])
        self.assertEqual(narratives(mine['messages']), [narratives(t['messages'])[0] for _, _, t, _ in played])
        # The first game is the threaded game's point for point.  A later one differs in one thing: the round its
        # first ask carries is the one the game before ended in -- the threaded game did not zero ``Round`` between
        # its games (PENDING_ISSUES 158); the session keeps to that.
        self.assertIsNone(E.compare_game(played[0][2], mine['games'][0]))
        for (_, _, threaded, _), game, (_, _, before, _) in zip(played[1:], mine['games'][1:], played):
            found = E.compare_game(threaded, game)
            self.assertEqual(str(found), '$.points[0].round: recorded 0, played %d' % before['final']['rounds'],
                             str(found))
        for uid in (0, 1):
            self.assertEqual(sum(1 for event in mine['streams'][uid]
                                 if event[0] == 'msg' and event[1]['action_required'] == Signal.End), 1)


# ---------------------------------------------------------------- computer seats
class ComputerSeats(OnAShell):

    def test_a_computer_is_asked_as_its_thread_asked_it(self):
        """The leads and the replacements with ``SwitchType.End_turn``, the moves through ``gen_valid_action``, a
        switch inside the turn with ``SwitchType.In_turn`` -- what the player's own thread asked it for (until
        batch 4e of the refactor deleted the threads)."""
        self.play(seats=(lambda sink: Fixed(BREAKER), FODDER), agents='computer')
        self.assertEqual(self.players[0].asked_for[:5], [
            (0, 'switch', SwitchType.End_turn), (1, 'action'), (1, 'switch', SwitchType.In_turn),
            (2, 'action'), (2, 'switch', SwitchType.In_turn)])
        self.play(seats=(lambda sink: Fixed(FODDER), BREAKER), agents='computer')
        self.assertEqual(self.players[0].asked_for[:5], [
            (0, 'switch', SwitchType.End_turn), (1, 'action'), (2, 'action'), (2, 'switch', SwitchType.End_turn),
            (3, 'action')])

    def test_two_computers_decide_in_the_order_the_request_names_them(self):
        """Two computer seats: each decides as the request names it (seat 0, then seat 1) and its answer arrives
        there -- the order ``BattleEnv`` hands answers in (declared for two computers by batch 4c: today each has a
        thread, and whoever is done first hands in first)."""
        handed, decided, battle = [], [], session_mod.Battle
        Fixed.noted = decided

        class Recording(battle):
            def step(self, request_id, actions):
                handed.append((request_id, list(actions)))
                return battle.step(self, request_id, actions)

        try:
            with patched(session_mod, 'Battle', Recording):
                self.play(seats=(lambda sink: Fixed(BREAKER), lambda sink: Fixed(FODDER)), agents='both')
        finally:
            Fixed.noted = None
        self.assertGreater(len(handed), 20)
        self.assertEqual(handed[:4], [(1, [0, 1]), (2, [0, 1]), (3, [0]), (4, [0, 1])])
        self.assertEqual(decided[:7], [0, 1, 0, 1, 0, 0, 1])
        self.assertTrue(all(order in ([0], [1], [0, 1]) for _, order in handed))


# ---------------------------------------------------------------- what a session refuses
class WhatASessionRefuses(unittest.TestCase):

    def test_it_takes_two_seats_and_an_adapter_each_and_runs_once(self):
        game, players, sink = G.game_of([lambda sink: Fixed(FODDER), lambda sink: Fixed(FODDER)])
        with self.assertRaises(ValueError):
            Session(game, [Person()])                               # one adapter
        with self.assertRaises(ValueError):
            Session(game, [Computer(players[1]), Person()])         # the computer of seat 0 sits in seat 1
        with self.assertRaises(ValueError):
            Session(game, [Person(), 'alpha'])                      # not an adapter
        with self.assertRaises(ValueError):
            Session(game, [Person(), Person()], games=0)
        person = Person()
        session = Session(game, [Computer(players[0]), person])
        self.assertEqual(person.seat, 1)
        with self.assertRaises(RuntimeError):
            Session(game, [Person(), person])                       # a Person sits at one seat once
        self.assertFalse(session.submit(0, None, {'type': ActionType.Common, 'item': 0}))     # a computer's seat
        self.assertFalse(session.submit(1, None, {'type': ActionType.Common, 'item': 0}))     # seat 1 is asked nothing
        session.start()
        with self.assertRaises(RuntimeError):
            session.subscribe(lambda msg: None, seat=1)             # it runs: no subscriber any more
        with self.assertRaises(RuntimeError):
            session.start()
        session.cancel()
        self.assertTrue(session.join(10))


# ---------------------------------------------------------------- the battles on this machine are played by the session
# Batch 4c of the refactor: what ``Client.start_local_battle``, the page's ``LocalBattle`` and the terminal start is
# played by ``session.match.play``.
def wait_for(condition, timeout=10.0):
    """``condition()`` came true within ``timeout`` seconds."""
    deadline = time.time() + timeout
    while time.time() < deadline and not condition():
        time.sleep(0.005)
    return bool(condition())


def let_out(redirect, quiet):
    """The engine's prints reach the output again (what ``LocalGames.make`` sent away)."""
    redirect.__exit__(None, None, None)
    quiet.close()


class LocalSeat(object):
    """A client of a battle on this machine as ``Client`` is to the game (``Game.set_client``): what the game sends it
    is kept, message by message."""

    def __init__(self):
        self.game, self.told = None, []

    def set_game(self, game):
        self.game = game

    def recv_msg(self, msg):
        self.told.append(msg)


def signals_of(seat):
    """What a seat was sent, message by message: ``None`` for a line of the battle, the signal for an ask, the End."""
    return [message['action_required'] for message in seat.told]


def ends_of(seat):
    """The messages that told a seat the battle is over."""
    return [message for message in seat.told if message['action_required'] == Signal.End]


class Clicker(threading.Thread):
    """The answers of a person's seat from a thread of its own, as a window's clicks are.  Every ask the client ``seat``
    is sent is answered with ``action(ask, signal)`` -- ``ask`` counts the seat's asks -- after ``before(ask, signal)``
    ran; ``answer(session, seat, action)`` hands it in and says whether it was taken.  ``handed`` is ``(ask, taken)`` an
    answer.  ``session_of`` gives the session once there is one.  A daemon: it ends when ``over(session)`` says so."""

    def __init__(self, session_of, seat, number, action, before=None, answer=None, over=None):
        threading.Thread.__init__(self, name='clicker')
        self.daemon = True
        self.session_of, self.seat, self.number, self.action, self.before = session_of, seat, number, action, before
        self.answer = answer or (lambda session, number, action: session.agents[number].answer(action))
        self.over = over or (lambda session: session.join(0.005))
        self.seen, self.handed = 0, []

    def run(self):
        ask = 0
        while True:
            session = self.session_of()
            if session is None:
                time.sleep(0.005)
                continue
            for message in self.seat.told[self.seen:]:
                signal = message.get('action_required')
                if signal in G.ASKS:
                    if self.before is not None:
                        self.before(ask, signal)
                    taken = self.answer(session, self.number, self.action(ask, signal))
                    self.handed.append((ask, taken))
                    ask += 1
            self.seen = len(self.seat.told)
            if self.over(session):
                return


def first_move(player):
    """The first move, or the first Pokemon that may come in."""
    def action(ask, signal):
        if signal == MOVE:
            return {'type': ActionType.Common, 'item': 0}
        return {'type': ActionType.Switch, 'item': Fixed.switch_to(player)}
    return action


class Book(object):
    """What the tool's scripted seat asks of the recorder of its points (``_GamePoints``): the number of its point."""

    points = []

    def visit(self, pid, kind):
        self.points.append({'pid': pid, 'kind': kind})      # what the seat writes its action into
        return len(self.points) - 1

    def seal(self, i):
        pass


class ScriptedComputer(E._scripted_class()):
    """The tool's scripted seat as the computer of a battle on this machine: what it handed in is counted, by seat, as
    ``tools/wire.py`` counts it."""

    def _answer(self, kind):
        action = E._scripted_class()._answer(self, kind)
        if action is not None:
            self.arrived[0] += 1
        return action


def from_ask_to_surrender(stream):
    """How many messages a seat is sent between its ask for the switch inside the turn and the line of the surrender."""
    messages = [(event[1]['action_required'], event[1]['log']) for event in stream if event[0] == 'msg']
    ask = messages.index((IN_TURN, ''))
    return next(i for i, (_, line) in enumerate(messages) if line.endswith('surrendered!')) - ask


class LocalGames(unittest.TestCase):
    """A battle on this machine -- ``Game(mode='1p')``, the computer against a person, as ``Client.start_local_battle``
    and the page's ``LocalBattle`` start one -- played by ``session.match.play``.  Whatever fails, the battle is stopped
    when the test ends, and the engine's prints never reach the output of the tests."""

    def make(self, mode='1p', game_class=None, team=FODDER, persons=(1,)):
        """The game (its prints sent to /dev/null until the test ends); the seats ``persons`` are given the team ``team``
        (``team_choice``), as the setup dialog hands it to a person's seat."""
        quiet = open(os.devnull, 'w')
        with contextlib.redirect_stdout(quiet):
            game = (game_class or main_game.Game)(mode=mode, ai_level='random')
        game.log.set_latency(0)
        for seat in persons:
            game.players[seat].apply_team_choice(team_choice('text', text=team))
        redirect = contextlib.redirect_stdout(quiet)
        redirect.__enter__()
        self.addCleanup(let_out, redirect, quiet)
        self.game, self.seats = game, None
        return game

    def clients(self, game):
        """A client for each seat of ``game``, as ``Client.start_local_battle`` gives them."""
        self.seats = [LocalSeat(), LocalSeat()]
        for seat in self.seats:
            game.set_client(seat)
        return self.seats

    def play(self, game=None, **how):
        """``session.match.play`` on the game, with a client for each seat unless ``clients`` gave them.  The battle is
        stopped when the test ends.  Returns the session."""
        game = self.game if game is None else game
        if self.seats is None:
            self.clients(game)
        self.session = match.play(game, **how)
        self.addCleanup(game.shutdown_and_join, 30)
        return self.session

    def against_the_record(self, answer=None, **how):
        """A battle against the computer where the computer plays the record of the ``short_game`` scenario -- its seat is
        put where ``build_ai`` puts the computer -- and the person answers from the record on a thread of its own
        (``Clicker``), in the order of arrival the record has.  ``answer(session, seat, action, taken)`` replaces the
        person's handing in (``taken`` is it); ``how`` goes to ``play``.  Returns ``(clicker, arrived, script)``: what
        the seats handed in, by seat, and the person's part of the record.  The record is ``self.record``, its job
        ``self.job``."""
        from ai.neural.env import engine_action
        self.job, self.record, _, _ = plays()['short_game']
        script, wait = E._script_of(self.record)
        arrived = [0, 0]
        computer = ScriptedComputer(script[0], wait[0], self.job['teams'][0], self.job['seed'], E._MessageSink())
        computer.rec, computer.arrived = Book(), arrived
        with patched(main_game, 'build_ai', lambda level=None: computer):
            game = self.make(team=self.job['teams'][1])
        seats = self.clients(game)
        clicker = None

        def before(ask, signal):
            aid = script[1][ask][1]                       # what the record has the person answer to this ask ...
            clicker.action = lambda ask, signal, aid=aid: engine_action(aid)      # (called with the ask and the signal)
            if not wait_for(lambda: arrived[0] >= wait[1][ask], 30):      # ... after the computer's the record has before it
                raise AssertionError('the computer did not hand in what the record has before the person\'s ask %d' % ask)

        def taken(session, seat, action):
            ok = session.agents[seat].answer(action)
            if ok:
                arrived[1] += 1
            return ok

        clicker = Clicker(lambda: getattr(game, 'session', None), seats[1], 1, None, before=before,
                          answer=(lambda session, seat, action: answer(session, seat, action, taken)) if answer else taken)
        clicker.start()
        self.play(game, **how)
        return clicker, arrived, script

    def test_a_battle_on_this_machine_is_played_by_the_session(self):
        """Started as the window and the page start one: the computer's seat is a ``Computer`` and the person's a
        ``Person``; what the game sends a seat goes to the client of that seat; no thread of the game was started.  The
        person is sent the lines of the opening and then the ask for the lead; the computer's seat the lines and no ask
        (it is asked through its adapter)."""
        game = self.make()
        session = self.play()
        self.assertIs(game.session, session)
        self.assertEqual([type(agent).__name__ for agent in session.agents], ['Computer', 'Person'])
        self.assertFalse(hasattr(game, 'thread'))
        self.assertTrue(wait_for(lambda: signals_of(self.seats[1])[-1:] == [LEAD_OR_SWITCH]))
        self.assertEqual((signals_of(self.seats[1]), signals_of(self.seats[0])), ([None, None, None, LEAD_OR_SWITCH], [None, None, None]))
        self.assertEqual((session.battle.pending.kind, session.request_of(0), session.request_of(1)), ('lead', 1, 1))

    def test_closing_the_battle_cancels_the_session_and_the_person_is_told_it_is_over_once(self):
        """``Game.shutdown_and_join`` -- the window closes -- while the person is asked for its lead: it returns at once,
        the session is over and nothing is counted; the person's seat got the End once, after the ask, and nothing more;
        the computer's seat was told nothing."""
        game = self.make()
        session = self.play()
        self.assertTrue(wait_for(lambda: signals_of(self.seats[1])[-1:] == [LEAD_OR_SWITCH]))
        game.shutdown_and_join(10)
        self.assertEqual((game.end, game.status, session.running, session.join(0)), (True, END, False, True))
        self.assertEqual((session.outcomes, session.win_loss), ([(CANCELLED, None, None, 0, None, None)], [0, 0]))
        time.sleep(0.2)
        self.assertEqual((signals_of(self.seats[1]), signals_of(self.seats[0])),
                         ([None, None, None, LEAD_OR_SWITCH, Signal.End], [None, None, None]))
        self.assertEqual([(message['log'], message['state']['loser']) for message in ends_of(self.seats[1])], [('', None)])

    def test_closing_the_battle_while_the_computer_decides_tells_the_person_at_once(self):
        """The computer is asked and held in its decision, and the window closes meanwhile: the person is told the End at
        once.  The decision is not interrupted (it never was): ``shutdown_and_join`` waits only its timeout, the answer
        is not handed to the engine once it is made, and the session ends as cancelled, nothing counted."""
        deciding, go = threading.Event(), threading.Event()
        self.addCleanup(go.set)

        class Slow(RandomPlayer):
            def gen_switch(self, switch_type):
                deciding.set()
                go.wait(10)
                return RandomPlayer.gen_switch(self, switch_type)

        with patched(main_game, 'build_ai', lambda level=None: Slow()):
            game = self.make()
        session = self.play()
        self.assertTrue(deciding.wait(10))
        self.assertEqual(signals_of(self.seats[1])[-1], LEAD_OR_SWITCH)
        lead = session.battle.pending.id
        game.shutdown_and_join(0.5)
        self.assertEqual((signals_of(self.seats[1])[-2:], session.running, session.outcome), ([LEAD_OR_SWITCH, Signal.End], True, None))
        go.set()
        self.assertTrue(session.join(10))
        self.assertEqual((session.outcome.kind, session.win_loss, session.battle.pending.id), (CANCELLED, [0, 0], lead))
        self.assertEqual(signals_of(self.seats[1])[-3:], [None, LEAD_OR_SWITCH, Signal.End])

    def test_closing_the_battle_while_the_teams_are_waited_for_ends_it_at_once(self):
        """Two persons and no team chosen yet (the local two-player entry waits for both windows): neither seat was sent
        anything.  Closing ends the battle at once, as cancelled before a round was played, and neither seat is told
        anything -- there is no state to send (``Game.update``), as before."""
        game = self.make(mode='2p', persons=())
        session = self.play()
        time.sleep(0.2)
        self.assertEqual((session.battle, game.status, session.request_of(0), session.request_of(1)), (None, START, None, None))
        game.shutdown_and_join(10)
        self.assertEqual((session.outcomes, session.win_loss, session.running), ([(CANCELLED, None, None, 0, None, None)], [0, 0], False))
        self.assertEqual((signals_of(self.seats[0]), signals_of(self.seats[1])), ([], []))

    def test_a_game_ended_from_outside_in_the_step_that_decided_it_is_not_counted(self):
        """The window closes just as the last blow lands -- ``Game.force_end`` from another thread while the step that
        ends the battle is played: nothing is counted and the server is not told.  The threaded game always did so
        (until batch 4e of the refactor deleted it); so does the session, with the look it takes right after a step
        (batch 4b).

        Since batch 4c the session looks once more right before it counts a decided game, for a window that closes in
        the moment between those two looks.  No test holds that second look: the session reads that the battle is
        over inside the step already, so a hook on that read closes the window in the first moment (the mutation check
        of batch 4c did not find the second look taken out).  To hold it, hook ``Game.ended_from_outside``: the
        window closes right after the look after the step answered no."""
        job, record, _, _ = plays()['short_game']
        battle = session_mod.Battle

        class Closing(battle):
            def step(self, request_id, actions):
                out = battle.step(self, request_id, actions)
                if self.done:
                    self.game.force_end()
                return out

        with patched(session_mod, 'Battle', Closing):
            mine = G.quiet(G.play_sessioned, [(record, job)])
        self.assertEqual(([outcome.kind for outcome in mine['outcomes']], mine['win_loss'], mine['ended']), ([CANCELLED], [0, 0], None))

    def test_what_the_person_is_told_is_what_the_tool_says_a_client_is_sent(self):
        """The computer plays a record and the person answers from the record through ``Person.answer``: the battle is the
        record's, and the person's client is sent, message for message, what ``play_sessioned`` sends it -- the two
        scripted persons the ``ui`` records are made with stand for this arrangement of a real battle.  To the first ask
        the person hands in an answer for another request first and a second answer after its own: neither is taken."""
        strays = []

        def answer(session, seat, action, taken):
            if not strays:                                # an answer to the request after the one the seat is asked
                strays.append(session.submit(seat, session.request_of(seat) + 1, action))
            ok = taken(session, seat, action)
            if len(strays) == 1:                          # a second answer to the same ask
                strays.append(session.agents[seat].answer(action))
            return ok

        clicker, arrived, script = self.against_the_record(answer=answer)
        session = self.session
        self.assertTrue(session.join(60))
        clicker.join(10)
        final = self.record['final']
        want = [0, 0]
        want[final['winner']] += 1
        self.assertEqual((session.outcome, session.win_loss, self.game.match_tier),
                         ((DECIDED, final['winner'], 1 - final['winner'], final['rounds'], None, None), want, 'ou'))
        self.assertEqual((strays, [ok for _, ok in clicker.handed], arrived),
                         ([False, False], [True] * len(script[1]), [len(script[0]), len(script[1])]))
        mine = G.quiet(G.play_sessioned, [(self.record, self.job)])
        want = [event for event in E.full_stream(mine['streams'][1]) if event[0] == 'msg']
        got = [['msg', {'log': message['log'], 'action_required': message['action_required'], 'state': E.freeze(message['state'])[0]}]
               for message in self.seats[1].told]
        self.assertEqual((len(got), len(want)), (129, 129))
        self.assertEqual(got, want)

    def test_the_end_is_told_to_a_person_s_seat_and_wait_plays_the_games_on_the_calling_thread(self):
        """``play(ended=…)`` tells the outcome to a person's seat, not to a computer's.  With ``wait`` the games are
        played on the calling thread and ``play`` returns when they are over (the terminal's entry); the game is closed
        by ``Game.shutdown_and_join`` from that thread too."""
        told = []
        clicker, arrived, script = self.against_the_record(ended=told.append, wait=True)
        session = self.session
        final = self.record['final']
        self.assertEqual((session.running, len(told), told[0] is session.outcome), (False, 1, True))
        self.assertEqual(session.outcome, (DECIDED, final['winner'], 1 - final['winner'], final['rounds'], None, None))
        clicker.join(10)
        self.assertEqual((clicker.is_alive(), [ok for _, ok in clicker.handed], arrived),
                         (False, [True] * len(script[1]), [len(script[0]), len(script[1])]))
        self.game.shutdown_and_join(10)
        self.assertEqual((self.game.end, session.running), (True, False))

    def test_a_game_without_a_client_for_each_seat_is_refused_and_nothing_is_started(self):
        """No client for a seat, or an ``ended`` that does not name a seat each: ``ValueError`` before anything is made
        -- the game is as it was, with no session."""
        game = self.make()
        with self.assertRaises(ValueError):
            match.play(game)                               # no client at all
        game.set_client(LocalSeat())
        with self.assertRaises(ValueError):
            match.play(game)                               # one client for two seats
        self.clients(game)
        with self.assertRaises(ValueError):
            match.play(game, ended=[None])                # ``ended`` names a seat each, or is one callable
        self.assertEqual((game.session, len(game.client), game.mode), (None, 3, OFFLINE))

    # ---- the differences batch 4c declares.  Each had the threaded game as it was played beside it; batch 4e of
    # the refactor (2026-12-09) deleted that game, so what it did is said here, and the session's half is what runs
    def test_the_engine_raising_tells_the_person_it_is_over_once_and_nothing_is_counted(self):
        """The engine raises in the second round: the traceback is on stderr, the battle is a crash that keeps the
        error, the person is told the End once -- with no loser -- and nothing after it, nothing is counted.  On the
        threaded game the thread of the battle died there and the person was told nothing, so a window waited for
        ever (PENDING_ISSUES 73): the difference batch 4c declares."""
        def dying(base):
            class Dying(base):
                def send_log(self, log):
                    if self.Round >= 2:
                        raise RuntimeError('the engine failed')
                    return base.send_log(self, log)
            return Dying

        said = io.StringIO()
        with contextlib.redirect_stderr(said):
            game = self.make(game_class=dying(main_game.Game))
            session = self.play()
            seat = self.seats[1]
            Clicker(lambda: session, seat, 1, first_move(game.players[1])).start()
            self.assertTrue(session.join(60), 'the battle did not reach the second round')
        self.assertIn('RuntimeError: the engine failed', said.getvalue())
        self.assertEqual((session.outcome.kind, type(session.outcome.error).__name__, str(session.outcome.error), session.outcome.error is None,
                         session.win_loss, game.end, session.running), (CRASH, 'RuntimeError', 'the engine failed', False, [0, 0], True, False))
        self.assertEqual([(message['log'], message['state']['loser']) for message in ends_of(seat)], [('', None)])
        self.assertEqual(signals_of(seat)[-1], Signal.End)

    def test_a_second_answer_to_one_ask_counts_for_nothing(self):
        """Two persons are asked for the lead, and seat 1 answers twice before seat 0 does: the first answer is its
        lead and the second is not taken.  On the threaded game the last answer a seat handed in was kept
        (``Game.append_move``): its lead was the second -- the difference batch 4c declares.  (A window's buttons
        lock after one click, so a person could not hand in two; the game did not refuse the second.)"""
        first, second, other = [{'type': ActionType.Switch, 'item': place} for place in (1, 2, 1)]
        both = [[LEAD_OR_SWITCH], [LEAD_OR_SWITCH]]       # what each seat was sent so far ends with the ask

        def leads_are_in(game, seats):
            return game.Round == 1 and [signals_of(seat)[-1] for seat in seats] == [MOVE, MOVE]

        game = self.make(mode='2p', persons=(0, 1))
        session = self.play()
        self.assertTrue(wait_for(lambda: [signals_of(seat)[-1:] for seat in self.seats] == both))
        self.assertEqual((session.agents[1].answer(first), session.agents[1].answer(second), session.agents[0].answer(other)),
                         (True, False, True))
        self.assertTrue(wait_for(lambda: leads_are_in(game, self.seats)))
        self.assertEqual((game.players[0].pivot, game.players[1].pivot), (1, 1))

    def test_a_surrender_while_a_switch_inside_the_turn_is_waited_for_ends_the_battle_at_once(self):
        """Seat 1 is asked for the switch inside the turn and the other side clicks Forfeit.  The session ends the battle
        there: the ask, the line of the surrender, the End.  The threaded game saw no surrender there
        (``Game._switch_in_turn`` looked for none): the switch was handed in and played, and the battle ended at the
        next ask -- the difference batch 4c declares."""
        job, record, _, _ = plays()['u_turn']
        battle, seen = session_mod.Battle, []

        class Asked(battle):
            def step(self, request_id, actions):
                out = battle.step(self, request_id, actions)
                pending = self.pending
                if pending is not None and pending.kind == session_mod.IN_TURN and not seen:
                    seen.append(pending.seats[0])
                    self.game.client[1 - pending.seats[0]]._session.surrender(1 - pending.seats[0])
                return out

        with patched(session_mod, 'Battle', Asked):
            mine = G.quiet(G.play_sessioned, [(record, job)])
        seat = seen[0]
        self.assertEqual((mine['outcomes'][-1], mine['win_loss'], from_ask_to_surrender(mine['streams'][seat])),
                         ((SURRENDER, seat, 1 - seat, 1, 1 - seat, None), [0, 1] if seat == 1 else [1, 0], 1))


# ---------------------------------------------------------------- the terminal, and the tier of a game
class TheTerminal(unittest.TestCase):
    """The terminal's AI against AI (the menu's 0): ``run_client_test`` and ``Game.run`` play it on a session."""

    def test_the_games_are_played_on_this_thread_and_their_record_is_printed(self):
        """``Game(mode='test')``, a client for each seat, ``session.match.play(game, wait=True)``; the record of the
        games is printed when the last one was decided or given up, and not when they were cancelled."""
        import main.client as client_module
        made, how = [], {'outcome': Outcome(DECIDED, 0, 1, 4, None, None)}

        class Game(object):
            def __init__(self, mode=None):
                self.mode, self.clients, self.printed = mode, [], []
                self.env = types.SimpleNamespace(outlet=self.printed.append)

            def set_client(self, client):
                self.clients.append(client.uid)
                client.set_game(self)

        class Client(object):
            def __init__(self, uid):
                self.uid, self.game = uid, None

            def set_game(self, game):
                self.game = game

        def play(game, ended=None, wait=False):
            made.append((game, wait))
            game.session = types.SimpleNamespace(outcome=how['outcome'], win_loss=[1, 0])
            return game.session

        with patched(client_module, 'Game', Game), patched(client_module, 'Client', Client), \
                patched(client_module, 'play_local', play):
            client_module.run_client_test()
            how['outcome'] = Outcome(CANCELLED, None, None, 4, None, None)
            client_module.run_client_test()
        self.assertEqual([(game.mode, game.clients, wait, game.printed) for game, wait in made],
                         [('test', [0, 1], True, [[1, 0]]), ('test', [0, 1], True, [])])
        ran = []
        with patched(client_module, 'run_client_test', lambda: ran.append(True)):
            main_game.run()
        self.assertEqual(ran, [True])


class TheTierOfTheGame(unittest.TestCase):
    """``Game.give_tier`` deals the tier through ``session.match.deal_tier`` since batch 4c: the rule is the one it
    always had, and a game whose tier is named draws no random number before the teams."""

    def test_the_tier_is_that_of_a_named_preset_then_the_one_chosen_then_one_drawn(self):
        class Seat(object):
            def __init__(self, named=None, chosen=None):
                self.named, self.chosen, self.team_tier = named, chosen, None

            def team_tiers(self):
                return self.named, self.chosen

        seats = [Seat(chosen='uu'), Seat(named='ou')]
        self.assertEqual((match.deal_tier(seats), [seat.team_tier for seat in seats]), ('ou', ['ou', 'ou']))
        seats = [Seat(named='no-such-tier'), Seat(chosen='ubers')]
        self.assertEqual((match.deal_tier(seats), [seat.team_tier for seat in seats]), ('ubers', ['ubers', 'ubers']))
        with patched(random, 'choice', lambda tiers: list(tiers)[-1]):
            seats = [Seat(chosen='no-such-tier'), Seat()]
            self.assertEqual((match.deal_tier(seats), [seat.team_tier for seat in seats]), ('uu', ['uu', 'uu']))

    def test_nothing_is_drawn_for_a_game_whose_tier_is_named(self):
        """The seats of the records name theirs; a person's names it by a preset or by the tier chosen in the dialog: one
        random number drawn there would move the engine's stream and no record could be replayed."""
        def drawn(tiers):
            raise AssertionError('a tier was drawn')

        for choice, want in ((team_choice('preset', preset=300), 'ubers'), (team_choice('random', tier='uu'), 'uu'),
                             (team_choice('text', text=FODDER, tier='ou'), 'ou')):
            game = make_quietly()
            game.players[1].apply_team_choice(choice)
            with patched(random, 'choice', drawn):
                game.give_tier()
            self.assertEqual((game.match_tier, game.players[0].team_tier, game.players[1].team_tier), (want,) * 3, choice)
        game = make_quietly()
        with pin_random_tier(other_than=None):            # nothing asked for: the draw decides
            game.give_tier()
        self.assertEqual((game.match_tier, game.players[0].team_tier, game.players[1].team_tier), ('ou',) * 3)


def team_choice(mode, text=None, preset=None, tier=None):
    """What ``myPlayer.apply_team_choice`` reads of a ``TeamChoice`` (``main/team_selection.py`` imports Qt: these
    tests do not)."""
    return types.SimpleNamespace(mode=mode, showdown_text=text, preset_id=preset, tier=tier)


def make_quietly():
    """A battle against the random computer, made with its prints sent to /dev/null."""
    with open(os.devnull, 'w') as sink, contextlib.redirect_stdout(sink):
        return main_game.Game(mode='1p', ai_level='random')


if __name__ == '__main__':
    unittest.main()
