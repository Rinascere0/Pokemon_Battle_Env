"""Tests of the session (``session/``): a game driven from one thread.

Run from the repository root::

    python -m unittest tests.test_session -v

They need what ``tests/test_equivalence.py`` needs (the engine, numpy, the strategy AI), and for the samples as seats
that animate the battle take them, the animations of the assets.

What is checked here:

* the threaded game is the counterpart (``tests/session_game.py`` plays a game by the session as
  ``tools/equivalence.play_threaded`` plays it by ``Game.mainloop``): the fixed scenarios and the nine samples of what
  the clients are sent, plain and animated, give the same messages seat by seat, the same points and the same end
  when the answers arrive in the order the record has; answers in the order of the request give the game ``BattleEnv``
  plays;
* the order of the answers is the engine's: they reach ``Battle.step`` as they arrive, and with equal speed that
  decides who moves first (the reproduction of PENDING_ISSUES 157);
* an answer counts for the request it names: a late one, a second one, one given before the ask are neither taken nor
  kept; both seats are told before the session waits; what one seat answered is in nothing the other is told;
* a surrender at every kind of request, and between two rounds as the threaded game has it;
* ``cancel()``: whoever waits is woken, a decision a computer is making is finished first, the end is wound up once;
* an exception of the engine: a crash, its traceback on stderr, the subscribers told once;
* an answer a seat cannot hand in: the game is aborted and not counted -- a person's and a computer's;
* games in a row are counted as the threaded game counts them;
* a computer's seat is asked as its thread asked it; two computers decide in the order the request names them.
"""
import contextlib
import io
import json
import os
import sys
import threading
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import tools.equivalence as E                                                      # noqa: E402
import tests.session_game as G                                                     # noqa: E402
import main.game as main_game                                                      # noqa: E402
import main.utils as utils_mod                                                     # noqa: E402
import session.session as session_mod                                              # noqa: E402
from lib.const import ActionType, Signal, SwitchType                                # noqa: E402
from lib.read_team import parse_team_sheet                                          # noqa: E402
from main.game import END                                                          # noqa: E402
from main.player import Player                                                     # noqa: E402
from session import ABORTED, CANCELLED, CRASH, DECIDED, SURRENDER, Computer, Person, Session   # noqa: E402
from tests.test_engine_turn import BREAKER, FODDER                                  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(HERE, 'equivalence_scenarios.json'), encoding='utf-8') as _file:
    SCENARIOS = json.load(_file)['scenarios']
# the scenarios a battle is decided in (``tests/test_engine_turn.py`` compares the same ones)
DECIDED_SCENARIOS = ['both_in_turn', 'both_replacement', 'forced_by_foe', 'hazard_faint', 'mega_z', 'several_pauses',
                     'short_game', 'smart', 'struggle', 'u_turn', 'voluntary_switch']
ASSETS = os.path.join(ROOT, 'resource', 'assets', 'fx', 'index.json')
NO_ASSETS = 'the assets hold no animations (resource/assets is not checked out)'
LEAD_OR_SWITCH, MOVE, IN_TURN = Signal.Switch, Signal.Move, Signal.Switch_in_turn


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
    """A game on a shell (``session_game.game_of``) driven by the session: its seats are scripted ones playing the
    team sheets ``seats`` (or whatever makers ``seats`` hold), persons to the session unless ``agents`` says else."""

    def play(self, seats=(BREAKER, FODDER), how=(None, None), agents=None, animated=False, server=None, thread=False,
             games=1, limit=120):
        """``how[seat]`` makes the client of that seat: ``None`` answers at once with the first move, ``'silent'`` is
        told and answers nothing, a dictionary is what ``AtOnce`` takes.  The session always runs on a thread of its
        own and is stopped when the test ends (a game that waits for an answer that never comes is a failure, not a
        hang).  Without ``thread`` the game is over when this returns: it must end within ``limit`` seconds; with
        ``thread`` this returns at once, the game on.  Returns ``(session, clients, sink)``."""
        makers = [G.scripted(seat) if isinstance(seat, str) else seat for seat in seats]
        game, players, sink = G.game_of(makers, server)
        if agents is None:
            adapters = [Person(), Person()]
        elif agents == 'computer':
            adapters = [Computer(players[0]), Person()]
        else:
            adapters = [Computer(players[0]), Computer(players[1])]
        session = Session(game, adapters, games=games)
        self.session, self.game, self.players, self.sink = session, game, players, sink
        self.clients = []
        for seat in (0, 1):
            given = dict(how[seat]) if isinstance(how[seat], dict) else {}
            given.setdefault('silent', how[seat] == 'silent')
            self.clients.append(AtOnce(session, seat, players, sink=sink, **given))
        self.ends = [[], []]
        for seat in (0, 1):
            session.subscribe(self.clients[seat].hear, seat=seat, ended=self.ends[seat].append)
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
    by the threaded game and by the session with the answers in the order the record has -- once for the whole run."""
    if not _PLAYS:
        out = {}
        for name in DECIDED_SCENARIOS:
            spec = SCENARIOS[name]
            job = E.job_of(spec['seats'], tuple(spec['presets']), spec['seed'], spec.get('samples'))
            played = G.quiet(E.play_env, job, spec.get('mode', 'engine'))
            record = {'points': played['points'], 'trace': played['trace'], 'final': played['final']}
            out[name] = (job, record, G.quiet(E.play_threaded, record, job), G.quiet(G.play_sessioned, [(record, job)]))
        _PLAYS.append(out)
    return _PLAYS[0]


_SAMPLES = []


def samples():
    """``(spec, jobs, threaded)``: the nine samples and what the threaded game plays each of them to, once for the run."""
    if not _SAMPLES:
        spec, jobs = E._ui_spec(os.path.join(HERE, 'equivalence_ui_samples.json'),
                                os.path.join(HERE, 'equivalence_scenarios.json'))
        threaded = dict((sample['name'], G.quiet(E.play_ui_sample, sample, jobs)) for sample in spec)
        _SAMPLES.append((spec, jobs, threaded))
    return _SAMPLES[0]


class TheThreadedGameIsTheCounterpart(unittest.TestCase):
    """``Game.mainloop`` still drives every client's game: it is what the session is held to."""

    def test_the_fixed_scenarios_are_the_threaded_game_message_for_message(self):
        """The scenarios ``tests/test_engine_turn.py`` holds the threaded game to the kernel with, each played by the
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
        stream of each seat, the games and all that was recorded in full are the threaded game's."""
        spec, jobs, threaded = samples()
        self.assertEqual(len(spec), 9)
        for sample in spec:
            where = sample['name']
            mine = G.quiet(G.play_sample, sample, jobs)
            self.assertEqual(mine['streams'], threaded[where]['streams'], where)
            self.assertEqual(mine['games'], threaded[where]['games'], where)
            self.assertEqual(mine['live'], threaded[where]['live'], where)

    @unittest.skipUnless(os.path.exists(ASSETS), NO_ASSETS)
    def test_the_samples_as_seats_that_animate_the_battle_take_them(self):
        """The same with seats that animate the battle (a beat a message), a scenario too -- and the same again."""
        spec, jobs, _ = samples()
        for sample in spec:
            where = sample['name']
            threaded = G.quiet(E.play_ui_sample, sample, jobs, True)
            mine = G.quiet(G.play_sample, sample, jobs, animate=True)
            self.assertEqual(mine['streams'], threaded['streams'], where)
            self.assertEqual(mine['live'], threaded['live'], where)
            beats = [event for event in mine['streams'][0] if event[0] == 'msg' and 'beat' in event[1]]
            self.assertTrue(beats, where)
        job, record, _, _ = plays()['u_turn']
        threaded = G.quiet(E.play_threaded, record, job, animate=True)
        mine = G.quiet(G.play_sessioned, [(record, job)], animate=True)
        again = G.quiet(G.play_sessioned, [(record, job)], animate=True)
        self.assertEqual(mine['messages'], threaded['messages'])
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
        of the lead request and of the first turn in.  As ``Game._asked`` handed them to the flow."""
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
        not taken, and when the ask comes the seat is asked all the same (today ``myPlayer`` keeps an action set before
        the ask, PENDING_ISSUES 95)."""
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
        battle is seat 0's and counted so; the server is told once.  (Today a local game does not see a surrender
        while it waits for a switch inside the turn: ``Game._switch_in_turn`` looks for none; the session ends the
        battle at once.)"""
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

    def test_a_give_up_between_two_rounds_is_what_the_threaded_game_makes_of_it(self):
        """A client of seat 1 asks to give up the moment the step that ended a round is over: the threaded game
        (``Game._play``) and the session make the same messages of it."""
        job, record, _, _ = plays()['short_game']
        flow = main_game.TurnFlow

        class Asking(flow):
            """The flow of the threaded game, asked for the surrender from the game's own thread where a client's would."""
            asked = False

            def submit(self, actions, request_id=None):
                out = flow.submit(self, actions, request_id)
                if not Asking.asked and self.pending is None and not self.done and self._at is None:
                    Asking.asked = True
                    self.game.request_surrender(1)
                return out

        main_game.TurnFlow = Asking
        try:
            threaded = G.quiet(E.play_threaded, record, job)
        finally:
            main_game.TurnFlow = flow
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
        self.assertTrue(Asking.asked and AskingBattle.asked)
        self.assertEqual(mine['streams'], threaded['streams'])
        self.assertEqual(mine['ended'], threaded['ended'])
        self.assertEqual(mine['outcomes'][-1][:5], (SURRENDER, 0, 1, threaded['final']['rounds'], 1))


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

    def test_games_in_a_row_are_counted_as_the_threaded_game_counts_them(self):
        """Three scenarios on one session, the seats the same: what the seats are told and asked in every game is the
        threaded game's; the record is the sum of what the threaded game counts for each; the server is told after
        every game; the seats are told the End once, at the end."""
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
        # first ask carries is the one the game before ended in -- ``Game.mainloop`` does not zero ``Round`` between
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
        switch inside the turn with ``SwitchType.In_turn`` -- what ``Player.mainloop`` asked a woken player for."""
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


if __name__ == '__main__':
    unittest.main()
