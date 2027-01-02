"""Tests of the equivalence tool (``tools/equivalence.py``).

Run from the repository root::

    python -m unittest tests.test_equivalence -v

They need nothing but the engine, numpy and what the strategy AI needs: no pytest, no
torch, no Qt.

The fixed scenarios are in ``tests/equivalence_scenarios.json``: preset teams, a seed
and the two players, each chosen because the game it gives shows one thing a refactor
must not change (a switch forced inside the turn, a replacement that faints on the
entry hazards, Struggle, ...).  The game of the scenario ``aborted`` is stopped by the
seat of ``tests/equivalence_seats.py``: no player of the repository hands in an action
the engine refuses.  The Alpha and Beta seats of the scenarios are seats of that file
too (``AlphaAsItWas``, ``BetaAsItWas``): the AIs on the scoring they had when the
scenarios were chosen, so that each game is the one it was chosen for.  What is
checked here:

* a record verifies against the game played again: in the same process, in other
  processes and with other numbers of workers;
* the record is the game its driver plays: ``BattleEnv`` as ``ai.neural.record``
  plays it, the arena as ``ai.arena.play_one`` reports it, the session as the game
  plays it (``play_sessioned``);
* what the clients of the session's game are sent and what they answer, sample by
  sample (``tests/equivalence_ui_samples.json``): the opening, moves, Mega and Z, a
  switch inside the turn, both sides replacing, giving up, a rematch, a client that
  comes back -- as seats that animate the battle take it too (``ui --animate``,
  which needs the animations of the assets);
* a record changed at one field is told by that field: event, observation, mask,
  text, action, result, an AI's score or choice;
* a step or a forced switch of the record that is missing, extra or not legal is an
  error of its own;
* the engine changed (damage, an event no longer logged, a score of the AI) is found,
  and found no more once the change is taken back;
* a file that is no record of this tool is refused: another version, empty, cut
  short, a field missing, digests without data.
"""
import contextlib
import copy
import enum
import gzip
import io
import json
import os
import platform
import random
import shutil
import sys
import tempfile
import unittest
import weakref

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import numpy as np                                             # noqa: E402

import tools.equivalence as E                                  # noqa: E402
from ai.neural import encode                                   # noqa: E402
from ai.neural.env import engine_action                        # noqa: E402

from engine.ids import logType


HERE = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(HERE, 'equivalence_scenarios.json'), encoding='utf-8') as _file:
    SCENARIOS = json.load(_file)['scenarios']
with open(os.path.join(HERE, 'equivalence_ui_samples.json'), encoding='utf-8') as _file:
    UI_SAMPLES = json.load(_file)['samples']
FORCED = ('Roar', 'Whirlwind', 'Dragon Tail', 'Circle Throw')
ASKED = {'lead': 2, 'turn': 1, 'switch': 2, 'in_turn': 4}     # what a client is sent for each kind of ask (Signal)
MOVE, MEGA, Z_MOVE, SWITCH = 0, 4, 8, 12                       # as ai.neural.env numbers the actions
KIND_OF_CODE = {0: 'lead', 1: 'turn', 2: 'switch', 3: 'in_turn'}
ASSETS = os.path.join(ROOT, 'resource', 'assets', 'fx', 'index.json')     # the animations a seat that animates plays
NO_ASSETS = 'the assets hold no animations (resource/assets is not checked out)'
_CACHE = {}


def quiet(fn, *args, **kwargs):
    """The engine prints a lot; keep it out of the test output."""
    with open(os.devnull, 'w') as sink, contextlib.redirect_stdout(sink):
        return fn(*args, **kwargs)


def deep(value):
    return json.loads(json.dumps(value))


def scenario(name):
    """``(job, record)`` of a fixed scenario, recorded once for the whole run."""
    if name not in _CACHE:
        spec = SCENARIOS[name]
        job = E.job_of(spec['seats'], tuple(spec['presets']), spec['seed'], spec.get('samples'))
        played = quiet(E.play_env, job, spec.get('mode', 'engine'))
        _CACHE[name] = (job, {'points': played['points'], 'trace': played['trace'], 'final': played['final']})
    return _CACHE[name]


def tuple_of(job):
    """The same job as the arena and ``ai.neural.record`` take it."""
    return job['seats'][0], job['seats'][1], job['seed'], job['presets'][0], job['presets'][1], job['samples']


def features(record):
    """What a recorded game shows, read from its points alone (the same reading for every driver)."""
    points, out = record['points'], set()
    events = [e for p in points for e in p['events']] + record['final']['events']
    names = [e['event'] for e in events]
    for event, tag in (('mega', 'mega'), ('zmove', 'zmove'), ('withdraw', 'voluntary_switch')):
        if event in names:
            out.add(tag)
    if any(e['event'] == 'use' and e['val'] == 'Struggle' for e in events):
        out.add('struggle')
    for p in points:
        evs = p['events']
        if (any(e['event'] == 'use' and e['val'] in FORCED for e in evs)
                and any(e['event'] == 'switch' for e in evs)):
            out.add('forced_by_foe')
    kinds = [(p['kind'], p['pid']) for p in points]
    for i, (kind, pid) in enumerate(kinds):
        if kind != 'in_turn':
            continue
        out.add('in_turn')
        if i + 1 < len(kinds) and kinds[i + 1][0] != 'turn':
            out.add('several_pauses_in_a_step')
        if i and kinds[i - 1] == ('in_turn', 1 - pid):
            out.add('both_in_turn')
    for i in range(len(kinds) - 1):
        if kinds[i] == ('switch', 0) and kinds[i + 1] == ('switch', 1):
            out.add('both_replacement')       # both fainted in one turn: two replacements at one pause
        if kinds[i][0] == 'switch' and kinds[i + 1] == ('switch', kinds[i][1]):
            out.add('replacement_faints')     # what came in fainted at once: the side is asked again
    out.add('outcome:' + record['final']['outcome'])
    return out


def kinds_of(record):
    return [(p['kind'], p['pid']) for p in record['points']]


def full_obs(record, index, side):
    """The full observation at point ``index``: ``'obs'`` (the seat asked) or ``'other'`` (the other side)."""
    last = {}
    for point in record['points'][:index + 1]:
        pid = point['pid']
        last[pid] = E.decode_obs(last.get(pid), point['obs'])
        last[1 - pid] = E.decode_obs(last.get(1 - pid), point['other'])
    point = record['points'][index]
    return last[point['pid'] if side == 'obs' else 1 - point['pid']]


def change(record, index, side, tokens, value):
    """Change one field of an observation of the record, as a record changed by hand would be."""
    record['points'][index][side] = E._set(copy.deepcopy(full_obs(record, index, side)), tokens, 0, value)


def replay(record, job):
    """What verifying by the actions alone says: ``None`` or the first ``Mismatch``."""
    played = quiet(E.replay_env, record, job)
    return played if isinstance(played, E.Mismatch) else E.compare_game(record, played)


def follow(record, job):
    """What verifying with the players deciding again says: ``None`` or the first ``Mismatch``."""
    try:
        played = quiet(E.play_env, job, 'ai', follow=record)
    except E.Mismatch as found:
        return found
    return E.compare_game(record, played, ai=True)


def arena_baseline(job):
    """The arena's own record of a job: the arena is compared with itself, not with ``BattleEnv``."""
    arena = quiet(E.play_arena, job)
    return {'points': arena['points'], 'final': arena['final'], 'output': arena['output'], 'trace': []}


def arena_check(baseline, job):
    """What the arena says about its own record: the whole game is played again and compared."""
    return E.compare_game(baseline, quiet(E.play_arena, job))


def arena_outcome(result):
    """How ``ai.arena.play_one`` says a game ended, in the words of the record."""
    reason = result['reason']
    if result['winner'] is not None:
        return 'decided'
    if reason.startswith('crash'):
        return 'player-crash' if result['crashed_pid'] is not None else 'crash'
    return 'timeout' if reason == 'timeout' else ('aborted' if reason == 'aborted' else 'setup-error')


def first_point(record, test):
    return next(i for i, point in enumerate(record['points']) if test(point))


_PLAYED = {}


def smart_followed():
    """The ``smart`` scenario played once with its record followed, for comparing changed copies of the record with."""
    if 'smart' not in _PLAYED:
        job, record = scenario('smart')
        _PLAYED['smart'] = quiet(E.play_env, job, 'ai', follow=record)
    return _PLAYED['smart']


def check_order(test, points, what):
    """The leads first, then round by round: both seats are asked for their move, and what is asked
    inside a step is asked in the round of that step."""
    kinds = [(p['kind'], p['pid'], p['round']) for p in points]
    test.assertEqual(kinds[:2], [('lead', 0, 0), ('lead', 1, 0)], what)
    test.assertEqual([at for _, _, at in kinds], sorted(at for _, _, at in kinds), what)
    for i in range(2, len(kinds) - 1):
        kind, pid, at = kinds[i]
        if kind == 'turn' and pid == 0:
            test.assertEqual(kinds[i + 1][:2], ('turn', 1), what)         # the other seat is asked at the same pause
        if kind == 'in_turn':                                              # the step goes on: in this round ...
            test.assertTrue(kinds[i + 1][0] == 'in_turn' and kinds[i + 1][2] == at
                            or kinds[i + 1][0] == 'switch' and kinds[i + 1][2] == at
                            or kinds[i + 1][0] == 'turn' and kinds[i + 1][2] == at + 1, (what, kinds[i:i + 2]))


def check_points_follow_the_trace(test, record):
    """Every step of the trace has its points: one for each seat asked, then one per switch forced inside it,
    and nothing is left over but what was asked when the game stopped."""
    points, used = record['points'], 0
    for entry in record['trace']:
        code, a, b = entry
        if code == 3:
            test.assertEqual((points[used]['kind'], points[used]['pid'], points[used].get('action')),
                             ('in_turn', a, b), entry)
            used += 1
            continue
        asked = sorted((pid, aid) for pid, aid in ((0, a), (1, b)) if aid >= 0)
        got = sorted((p['pid'], p.get('action')) for p in points[used:used + len(asked)])
        test.assertEqual(got, asked, entry)
        test.assertTrue(all(p['kind'] == KIND_OF_CODE[code] for p in points[used:used + len(asked)]), entry)
        used += len(asked)
    # what was asked when the game stopped: the seats in their order, the one that failed is the last
    rest = points[used:]
    test.assertLessEqual(len(rest), 2, rest)
    test.assertEqual(['action' in p for p in rest], sorted([('action' in p) for p in rest], reverse=True),
                     rest)


class patched(object):
    """A function of the engine or of an AI replaced for a while, and put back afterwards."""

    def __init__(self, target, name, replacement):
        self.target, self.name, self.replacement = target, name, replacement

    def __enter__(self):
        self.original = getattr(self.target, self.name)
        setattr(self.target, self.name, self.replacement)
        return self

    def __exit__(self, *exc):
        setattr(self.target, self.name, self.original)


def with_damage_changed(factor):
    """``Utils.calc_dmg`` with every damage scaled: the damage coefficient of the engine changed."""
    from engine.utils import Utils
    original = Utils.calc_dmg

    def calc_dmg(this, user, target, move, env, players, last):
        damage = original(this, user, target, move, env, players, last)
        return int(damage * factor) if isinstance(damage, (int, float)) else damage

    return patched(Utils, 'calc_dmg', calc_dmg)


def without_withdraw():
    """``Player.switch`` as it is, without the line that logs the withdraw: an event the engine no longer logs."""
    from ai.players import Player

    def switch(self, env, pivot, foe=None, withdraw=False, baton=False):
        from engine.mon import switch
        self.log.add(actor=self, event='switch', val=self.pkms[pivot].name)
        if self.pivot == -1:
            switch(self.log, self.pkms[pivot], env, self.game.players, None, foe, boton=baton)
        else:
            switch(self.log, self.pkms[pivot], env, self.game.players, self.get_pivot(), foe, boton=baton)
        self.pivot = pivot

    return patched(Player, 'switch', switch)


def with_text_changed(suffix):
    """Every line the battle log makes of an event ends differently."""
    from session.log import BattleLog
    original = BattleLog.translate

    def translate(this, raw_log):
        text = original(this, raw_log)
        return text + suffix if text else text

    return patched(BattleLog, 'translate', translate)


def with_scores_changed(delta):
    """``SmartAI`` as it is, with the score of its best option changed in what it reports."""
    from ai.smart_ai.brain import SmartAI
    original = SmartAI.decide_action

    def decide_action(this, player, obs):
        action = original(this, player, obs)
        report = getattr(this, 'last_report', None)
        if report is not None and report.get('options'):
            score, label = report['options'][0]
            report['options'][0] = (score + delta, label)
        return action

    return patched(SmartAI, 'decide_action', decide_action)


def run_command(*argv):
    """``(exit code, what it printed)`` of the tool's command line, run in this process."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        code = E.main(list(argv))
    return code, out.getvalue()


# ---------------------------------------------------------------- recording
class Recording(unittest.TestCase):

    def test_every_scenario_shows_what_it_is_for(self):
        for name in sorted(SCENARIOS):
            spec, record = SCENARIOS[name], scenario(name)[1]
            self.assertTrue(set(spec['shows']) <= features(record), (name, features(record)))
            self.assertEqual(record['final']['outcome'], spec['outcome'], name)

    def test_a_record_verifies_against_the_game_played_again(self):
        for name in sorted(SCENARIOS):
            job, record = scenario(name)
            found = replay(record, job)
            self.assertIsNone(found, '%s: %s' % (name, found))

    def test_the_points_are_the_steps_of_the_trace(self):
        for name in sorted(SCENARIOS):
            check_points_follow_the_trace(self, scenario(name)[1])

    def test_recording_twice_gives_the_same_record(self):
        for name in ('u_turn', 'hazard_faint', 'beta_crash'):
            job, record = scenario(name)
            again = quiet(E.play_env, job, SCENARIOS[name].get('mode', 'engine'))
            again = {'points': again['points'], 'trace': again['trace'], 'final': again['final']}
            self.assertEqual(json.dumps(record, sort_keys=True), json.dumps(again, sort_keys=True), name)

    def test_the_same_in_another_process_and_with_other_workers(self):
        jobs = [scenario(name)[0] for name in ('u_turn', 'forced_by_foe')]
        work = [('env', 'engine', index, job) for index, job in enumerate(jobs)]
        here = [json.dumps(quiet(E.record_game, 'env', job), sort_keys=True) for job in jobs]
        alone = [json.dumps(record, sort_keys=True)
                 for _, record in quiet(E._parallel, E._record_task, work, 1, 'test')]
        parallel = [json.dumps(record, sort_keys=True)
                    for _, record in quiet(E._parallel, E._record_task, work, 2, 'test')]
        self.assertEqual(here, alone)
        self.assertEqual(here, parallel)
        checking = [('env', 'engine', index, json.loads(text), job)
                    for index, (text, job) in enumerate(zip(here, jobs))]
        self.assertEqual(quiet(E._parallel, E._verify_task, checking, 2, 'test'), [(0, None), (1, None)])

    def test_the_record_is_the_game_its_driver_plays(self):
        from ai.neural import record as R
        for name in ('u_turn', 'forced_by_foe', 'mega_z', 'struggle', 'timeout', 'aborted'):
            job, record = scenario(name)
            theirs = quiet(R.play_game, tuple_of(job))
            mine = record['final']
            self.assertEqual((mine['outcome'], mine['winner'], mine['rounds'], record['trace'], mine['error']),
                             (theirs['outcome'], theirs['winner'], theirs['rounds'], theirs['trace'],
                              theirs['error']), name)
            self.assertEqual((mine['aborted_by'], theirs['aborted_by']), (theirs['aborted_by'],) * 2, name)
        job, record = scenario('beta_crash')          # a seat whose deciding raised inside the turn
        theirs = quiet(R.play_game, tuple_of(job))   # play_game keeps no seat for it: it says crash
        self.assertEqual((theirs['outcome'], theirs['error']), ('crash', record['final']['error']))
        self.assertEqual((record['final']['outcome'], record['final']['error_type'], record['final']['crashed_pid'],
                          record['final']['at']), ('player-crash', 'ZeroDivisionError',
                                                   SCENARIOS['beta_crash']['seats'].index('tests.equivalence_seats:BetaCrashOnInTurn'),
                                                   ['in_turn', 1]))


    def test_both_sides_are_looked_at_and_the_last_events_are_kept(self):
        record = scenario('u_turn')[1]
        points = record['points']
        self.assertEqual(kinds_of(record)[:2], [('lead', 0), ('lead', 1)])
        self.assertTrue(all(len(p['mask']) == E.N_ACTIONS and isinstance(p['obs'], dict) and isinstance(p['other'], dict)
                            for p in points))
        i = first_point(record, lambda p: p['kind'] == 'turn')
        # what the other side is looked at at one point is what it sees at its own point of the same pause
        self.assertEqual(full_obs(record, i, 'other'), full_obs(record, i + 1, 'obs'))
        self.assertTrue(any(e['event'] == 'lose' for e in record['final']['events']))   # the last blow is kept
        self.assertTrue(any(isinstance(p['obs'], dict) and '$delta' in p['obs'] for p in points))   # kept as changes

    def test_a_preset_and_its_text_are_the_same_game(self):

        from data.teams import preset_team_path

        job, record = scenario('u_turn')
        texts = []
        for tid in job['presets']:
            with open(preset_team_path(tid), encoding='utf-8', errors='replace') as handle:
                texts.append(handle.read())
        self.assertEqual(texts, job['teams'])
        other = dict(job, presets=[None, None])
        played = quiet(E.play_env, other)
        self.assertIsNone(E.compare_game(record, played))
        self.assertEqual(quiet(E.play_arena, other)['points'], quiet(E.play_arena, job)['points'])
        arena = quiet(E.play_arena, other)                      # the arena names the teams as it was given them
        self.assertEqual(arena['output']['teams'], texts)
        self.assertEqual(arena['output']['stats'], quiet(E.play_arena, job)['output']['stats'])


    def test_events_are_frozen_as_they_are_logged(self):
        from ai.players import RandomPlayer
        from engine.pokemon import Pokemon
        mon, other, player = Pokemon.__new__(Pokemon), Pokemon.__new__(Pokemon), RandomPlayer.__new__(RandomPlayer)
        player.pid, player.name, player.pkms = 0, 'One', [mon, other]
        mon.pid, mon.pkm_id, mon.name, other.pid, other.pkm_id, other.name = 0, 0, 'Before', 0, 1, 'Other'

        class Log(object):
            loser = None

            def __init__(self):
                self.rows = []

            def add(self, actor=None, event=None, target=None, val=0, type=logType.common):
                self.rows.append((actor, event, target, val, type))

        log, texts = Log(), []
        tap = E.EventTap(log, lambda raw: texts.append(raw['val']) or 'text of it')
        tap.install()
        log.add(actor=mon, event='lost', val=mon, target=other)
        mon.name, other.name = 'After', 'Changed'     # the objects go on; what was logged does not
        log.add(event='round', val=3)
        frozen = tap.take()
        self.assertEqual(frozen, [
            {'actor': {'$mon': [0, 0, 'Before']}, 'event': 'lost', 'target': {'$mon': [0, 1, 'Other']},
             'val': {'$mon': [0, 0, 'Before']}, 'type': 0, 'text': 'text of it'},
            {'actor': None, 'event': 'round', 'target': None, 'val': 3, 'type': 0, 'text': 'text of it'}])
        self.assertEqual([row[4] for row in log.rows], [logType.common] * 2)     # the log got its own default
        self.assertIs(log.rows[0][0], mon)
        self.assertEqual(texts, [mon, 3])
        log.loss_taken = True                  # the log says it has taken the loss of the battle
        log.add(event='anything', type=logType.env)
        self.assertEqual(tap.take(), [])           # nothing is recorded once the log has taken a loss ...
        self.assertEqual(log.rows[-1][4], logType.env)   # ... but the log is told all the same
        self.assertEqual(tap.take(), [])


    def test_a_log_of_another_shape_is_refused(self):
        class Log(object):
            def add(self, *args):
                pass

        with self.assertRaises(E.RecordError):
            E.EventTap(Log()).install()


# ---------------------------------------------------------------- the order of the pauses
class Pauses(unittest.TestCase):

    def test_a_switch_forced_inside_the_turn_is_a_point_of_its_own(self):
        record = scenario('u_turn')[1]
        points = record['points']
        i = first_point(record, lambda p: p['kind'] == 'in_turn')
        self.assertEqual(points[i]['round'], points[i - 1]['round'])        # inside the turn that was asked for
        self.assertEqual(kinds_of(record)[i - 2:i], [('turn', 0), ('turn', 1)])
        used = [e['val'] for e in points[i]['events'] if e['event'] == 'use']
        self.assertEqual(used, ['U-turn'])                                 # logged before the seat is asked
        self.assertTrue(any(points[i]['mask'][SWITCH:]) and not any(points[i]['mask'][:SWITCH]))


    def test_what_is_asked_inside_one_step_is_counted_one_by_one(self):
        kinds = kinds_of(scenario('several_pauses')[1])
        self.assertTrue(any(kinds[i][0] == 'in_turn' and kinds[i + 1][0] != 'turn' for i in range(len(kinds) - 1)),
                        kinds)
        kinds = kinds_of(scenario('u_turn')[1])
        self.assertTrue(all(kinds[i + 1][0] == 'turn' for i in range(len(kinds) - 1) if kinds[i][0] == 'in_turn'))
        record = scenario('both_in_turn')[1]
        kinds = kinds_of(record)
        i = next(i for i in range(len(kinds) - 1) if kinds[i][0] == kinds[i + 1][0] == 'in_turn')
        self.assertEqual({kinds[i][1], kinds[i + 1][1]}, {0, 1})            # one after the other, both sides
        self.assertEqual(record['points'][i]['round'], record['points'][i + 1]['round'])
        self.assertTrue(record['points'][i + 1]['events'])                  # what happened to the first one


    def test_both_sides_replacing_and_a_replacement_that_faints(self):
        pairs = [kinds_of(scenario('both_replacement')[1])[i:i + 2] for i in range(len(scenario('both_replacement')[1]['points']) - 1)]
        self.assertIn([('switch', 0), ('switch', 1)], pairs)
        record = scenario('hazard_faint')[1]
        kinds = kinds_of(record)
        i = next(i for i in range(len(kinds) - 1) if kinds[i][0] == 'switch' and kinds[i + 1] == ('switch', kinds[i][1]))
        self.assertEqual(record['points'][i]['round'], record['points'][i + 1]['round'])
        self.assertTrue(record['points'][i + 1]['events'])        # the entry, the hazards, the faint

    def test_the_order_of_the_points_in_every_driver(self):
        for name in sorted(SCENARIOS):
            if name != 'smart':
                check_order(self, scenario(name)[1]['points'], name)
        for name in ('u_turn', 'forced_by_foe', 'hazard_faint', 'beta_crash', 'mega_z', 'aborted'):
            check_order(self, quiet(E.play_arena, scenario(name)[0])['points'], 'arena ' + name)


# ---------------------------------------------------------------- what is different is told by its field
class Differences(unittest.TestCase):

    def changed(self, name, edit, how=replay):
        """``edit`` changes a copy of the record of ``name`` and tells where; ``how`` says what is found."""
        job, record = scenario(name)
        other = deep(record)
        where = edit(other)
        return how(other, job), where

    def test_a_changed_event(self):
        def edit(record):
            i = first_point(record, lambda p: any(e['event'] == 'use' for e in p['events']))
            j = next(j for j, e in enumerate(record['points'][i]['events']) if e['event'] == 'use')
            record['points'][i]['events'][j]['val'] = 'Another Move'
            return '$.points[%d].events[%d].val' % (i, j)
        found, path = self.changed('u_turn', edit)
        self.assertEqual((found.category, found.path, found.recorded), ('events', path, 'Another Move'))
        self.assertEqual(found.played, 'U-turn')

    def test_a_changed_text(self):
        def edit(record):
            i = first_point(record, lambda p: any(e['text'] for e in p['events']))
            j = next(j for j, e in enumerate(record['points'][i]['events']) if e['text'])
            record['points'][i]['events'][j]['text'] = 'changed'
            return '$.points[%d].events[%d].text' % (i, j)
        found, path = self.changed('u_turn', edit)
        self.assertEqual((found.category, found.path, found.recorded), ('events', path, 'changed'))

    def test_a_suppressed_event_of_the_record(self):
        def edit(record):
            i = first_point(record, lambda p: any(e['event'] == 'use' for e in p['events']))
            j = next(j for j, e in enumerate(record['points'][i]['events']) if e['event'] == 'use')
            record['points'][i]['events'].pop(j)
            return i, j
        found, (i, j) = self.changed('u_turn', edit)
        self.assertEqual((found.category, found.path, found.recorded), ('events', '$.points[%d].events[%d]' % (i, j),
                                                                       '<missing>'))
        self.assertEqual(found.played['event'], 'use')


    def test_a_changed_observation(self):
        job, record = scenario('u_turn')
        i = first_point(record, lambda p: p['kind'] == 'turn' and p['obs'] != E.SAME)
        tree = full_obs(record, i, 'obs')
        name = next(key for key in tree['my_team'] if key != 'pkms')
        other = deep(record)
        other['points'][i]['obs'] = E._set(copy.deepcopy(tree), ['my_team', name], 0, 'changed')
        found = replay(other, job)
        self.assertEqual((found.category, found.path, found.recorded), (
            'obs', '$.points[%d].obs.my_team.%s' % (i, name), 'changed'))
        slot = next(k for k, pkm in enumerate(tree['my_team']['pkms']) if pkm['alive'])
        other = deep(record)
        change(other, i, 'obs', ['my_team', 'pkms', slot, 'hp'], 12345)     # a value deep inside
        found = replay(other, job)
        self.assertEqual((found.path, found.recorded, type(found.played)), (
            '$.points[%d].obs.my_team.pkms[%d].hp' % (i, slot), 12345, int))
        other = deep(record)
        change(other, i, 'obs', ['foe_team', 'pkms', 0, 'moves', 0, 'name'], 'Hidden Power')
        found = replay(other, job)
        self.assertEqual(found.path, '$.points[%d].obs.foe_team.pkms[0].moves[0].name' % i)


    def test_a_changed_observation_of_the_other_side(self):
        job, record = scenario('u_turn')
        i = first_point(record, lambda p: p['kind'] == 'switch')     # the other side is not asked at this pause
        slot = next(k for k, pkm in enumerate(full_obs(record, i, 'other')['my_team']['pkms']) if pkm['alive'])
        other = deep(record)
        change(other, i, 'other', ['my_team', 'pkms', slot, 'hp'], 1)
        found = replay(other, job)
        self.assertEqual((found.category, found.path, found.recorded), (
            'other', '$.points[%d].other.my_team.pkms[%d].hp' % (i, slot), 1))

    def test_a_changed_mask_and_action(self):
        job, record = scenario('u_turn')
        i = first_point(record, lambda p: p['kind'] == 'turn' and not p['mask'][MOVE])
        other = deep(record)
        other['points'][i]['mask'][MOVE] = True
        found = replay(other, job)
        self.assertEqual((found.category, found.path, found.recorded, found.played),
                         ('mask', '$.points[%d].mask[%d]' % (i, MOVE), True, False))
        i = first_point(record, lambda p: p['kind'] == 'turn' and 'action' in p)
        other = deep(record)
        old = other['points'][i]['action']
        other['points'][i]['action'] = (old + 1) % 4
        found = replay(other, job)
        self.assertEqual((found.category, found.path, found.recorded, found.played),
                         ('action', '$.points[%d].action' % i, (old + 1) % 4, old))

    def test_a_changed_result(self):
        final = scenario('u_turn')[1]['final']
        for key, value in (('winner', 1 - final['winner']), ('rounds', final['rounds'] + 3), ('outcome', 'timeout'),
                           ('aborted_by', 1), ('error_type', 'ZeroDivisionError'), ('error', 'ZeroDivisionError: by 0'),
                           ('crashed_pid', 0), ('at', ['turn', 3])):
            def edit(record, key=key, value=value):
                record['final'][key] = value
                return key
            found, key = self.changed('u_turn', edit)
            self.assertEqual((found.category, found.path), ('final.' + key, '$.final.' + key), key)
        last = len(final['events']) - 1
        for what, path in (('pop', '$.final.events[%d]' % last), ('add', '$.final.events[%d]' % (last + 1)),
                           ('change', '$.final.events[%d].text' % last)):
            def edit(record, what=what):
                if what == 'pop':
                    record['final']['events'].pop()
                elif what == 'add':
                    record['final']['events'].append(deep(record['final']['events'][0]))
                else:
                    record['final']['events'][-1]['text'] = 'changed'
                return None
            found, _ = self.changed('u_turn', edit)
            self.assertEqual((found.category, found.path), ('final.events', path), what)


    def test_a_changed_digest_is_not_trusted(self):
        job, record = scenario('u_turn')
        other = deep(record)
        other['points'][2]['digest'] = '0' * 40
        found = replay(other, job)
        self.assertEqual((found.category, found.path), ('record', '$.points[2].digest'))

    def test_a_step_missing_or_extra(self):
        job, record = scenario('u_turn')
        other = deep(record)
        del other['trace'][-1]                     # the last turn is not in the record any more
        found = replay(other, job)
        self.assertEqual((found.category, found.path), ('trace', '$.trace'))
        self.assertIn('run out', found.played)
        other = deep(record)
        other['trace'].insert(3, [0, SWITCH, SWITCH])          # a lead that nobody was asked for
        self.assertEqual(replay(other, job).path, '$.trace[3]')
        other = deep(record)
        other['trace'].insert(2, [1, 0, 1])                    # a turn played twice
        self.assertIn(replay(other, job).category, ('trace', 'action'))
        other = deep(record)
        other['trace'][4][1] += 1                             # another move at the second turn
        self.assertIn(replay(other, job).category, ('action', 'obs', 'other', 'events', 'points', 'trace'))


    def test_a_forced_switch_missing_or_extra(self):
        job, record = scenario('u_turn')
        trace = record['trace']
        i = next(i for i, entry in enumerate(trace) if entry[0] == 3)
        other = deep(record)
        del other['trace'][i]                       # the engine asks for it: the record has no answer
        found = replay(other, job)
        self.assertIn(found.category, ('trace', 'action', 'obs', 'other', 'events', 'points'), found)
        other = deep(record)
        other['trace'].insert(i + 1, [3, 1 - trace[i][1], SWITCH + 1])     # one forced switch too many
        found = replay(other, job)
        self.assertEqual((found.category, found.path), ('trace', '$.trace[%d]' % (i + 1)))
        self.assertEqual(follow(other, job).category, 'points')


    def test_an_action_that_is_not_legal_or_not_an_action(self):
        job, record = scenario('u_turn')
        trace = record['trace']
        i = next(i for i, entry in enumerate(trace) if entry[0] == 1)          # the first turn
        point = next(p for p in record['points'] if p['kind'] == 'turn' and p['pid'] == 1)
        where = '$.points[%d].action' % record['points'].index(point)
        illegal = next(a for a in range(E.N_ACTIONS) if not point['mask'][a] and a != trace[i][2])
        other = deep(record)
        other['trace'][i][2] = illegal
        found = replay(other, job)
        self.assertEqual((found.category, found.path, found.recorded), ('action', where, illegal))
        self.assertIn('not legal now', found.played)
        for bad in (E.N_ACTIONS, 99, -2, True, 'x', None):
            other = deep(record)
            other['trace'][i][2] = bad
            found = replay(other, job)
            self.assertEqual((found.category, found.path), ('action', '$.trace[%d]' % i), bad)
        k = next(k for k, entry in enumerate(trace) if entry[0] == 3)
        other = deep(record)
        other['trace'][k] = [3, 5, SWITCH]
        self.assertEqual(replay(other, job).path, '$.trace[%d]' % k)
        self.assertEqual(follow(other, job).category, 'action')

    def test_an_extra_point_of_the_record(self):
        job, record = scenario('u_turn')
        other = deep(record)
        other['points'].insert(2, deep(other['points'][1]))
        found = follow(other, job)
        self.assertEqual((found.category, found.path), ('points', '$.points[2]'))
        found = replay(other, job)
        self.assertEqual((found.category, found.path, found.played), ('point', '$.points[2].kind', 'turn'))


    def test_a_game_that_stopped_is_still_checked_as_far_as_it_got(self):
        job, record = scenario('beta_crash')          # the seat crashes: no action for its last point
        self.assertNotIn('action', record['points'][-1])
        self.assertIsNone(replay(record, job))
        self.assertIsNone(follow(record, job))
        other = deep(record)                           # even the point nobody answered is compared
        change(other, len(other['points']) - 1, 'obs', ['my_team', 'pivot'], 99)
        self.assertEqual(follow(other, job).path, '$.points[%d].obs.my_team.pivot' % (len(other['points']) - 1))
        self.assertIsNone(replay(other, job))         # the engine alone stops before it: nothing to ask there
        other = deep(record)
        other['points'] = other['points'][:-3]         # points taken out at the end: not the same game
        self.assertEqual((replay(other, job).category, replay(other, job).path), ('points', '$.points'))

    def test_how_it_stopped_is_compared_too(self):
        job, record = scenario('beta_crash')
        self.assertEqual((record['final']['at'], record['final']['crashed_pid']), (['in_turn', 1], 0))
        self.assertEqual(len(record['final']['frames']), 3)
        for key, value in (('error_type', 'KeyError'), ('error', 'ZeroDivisionError: by zero'),
                           ('at', ['turn', 1]), ('crashed_pid', 1), ('frames', ['a', 'b', 'c'])):
            other = deep(record)
            other['final'][key] = value
            found = follow(other, job)              # only the players deciding again come to that crash
            self.assertEqual(found.category, 'final.' + key, key)
            self.assertTrue(found.path.startswith('$.final.' + key), key)
        other = deep(record)
        other['final']['error_type'] = 'KeyError'
        self.assertIsNone(replay(other, job))       # the engine alone stops before it: nothing to say of it
        job, record = scenario('aborted')
        self.assertEqual((record['final']['outcome'], record['final']['aborted_by'] is not None), ('aborted', True))
        other = deep(record)
        other['final']['aborted_by'] = 1 - record['final']['aborted_by']
        self.assertEqual(follow(other, job).path, '$.final.aborted_by')      # the seat that handed in nothing


# ---------------------------------------------------------------- the players deciding again
class DecidingAgain(unittest.TestCase):

    def test_the_players_decide_the_same_again(self):
        for name in ('u_turn', 'forced_by_foe', 'beta_crash', 'aborted'):
            job, record = scenario(name)
            found = follow(record, job)
            self.assertIsNone(found, '%s: %s' % (name, found))
        job, record = scenario('smart')
        self.assertIsNone(E.compare_game(record, smart_followed(), ai=True))
        self.assertIsNone(replay(record, job))        # the engine alone on a record of decisions


    def test_reports_are_of_the_decision_not_of_the_one_before(self):
        record = scenario('smart')[1]
        turns = [p for p in record['points'] if p['kind'] == 'turn']
        self.assertGreater(len(turns), 20)
        self.assertTrue(all(p.get('ai') is not None for p in turns))
        self.assertTrue(all(p.get('ai') is None for p in record['points'] if p['kind'] != 'turn'))
        self.assertEqual(sorted(turns[0]['ai']), ['options', 'probs', 'samples', 'sims', 'value'])
        self.assertEqual([turns[0]['ai']['samples'], turns[0]['ai']['sims'], len(turns[0]['ai']['probs'])], [2, 54, 3])
        self.assertEqual(turns[0]['ai']['options'][0], [0.801, 'Earth Power'])
        self.assertEqual(SCENARIOS['smart'].get('mode'), 'ai')
        self.assertNotEqual(turns[0]['ai'], turns[1]['ai'])       # each decision has a report of its own

    def test_a_changed_score_or_choice(self):
        job, record = scenario('smart')
        played = smart_followed()
        i = first_point(record, lambda p: p['kind'] == 'turn')
        for key, tokens, value in (('options', [0, 0], 99.0), ('value', [], -1.5), ('probs', [1], 0.123),
                                   ('samples', [], 3)):
            other = deep(record)
            other['points'][i]['ai'][key] = E._set(other['points'][i]['ai'][key], tokens, 0, value)
            found = E.compare_game(other, played, ai=True)
            self.assertEqual((found.category, found.path, found.recorded), (
                'ai', '$.points[%d].ai.%s%s' % (i, key, E.path_text(tokens)[1:]), value), key)
        other = deep(record)
        other['points'][i]['ai'] = None                   # no report where the AI left one
        found = E.compare_game(other, played, ai=True)
        self.assertEqual((found.category, found.path), ('ai', '$.points[%d].ai' % i))
        self.assertIsNone(replay(other, job))             # the engine alone does not depend on it
        other = deep(record)
        turns = [k for k, p in enumerate(other['points']) if p['kind'] == 'turn']
        other['points'][turns[1]]['ai'] = deep(other['points'][turns[0]]['ai'])     # an older report in its place
        self.assertTrue(E.compare_game(other, played, ai=True).path.startswith('$.points[%d].ai' % turns[1]))
        other = deep(record)
        other['points'][i]['action'] = (other['points'][i]['action'] + 1) % 4
        self.assertEqual(follow(other, job).path, '$.points[%d].action' % i)    # the AI of today chooses another

    def test_an_old_report_is_no_report(self):
        class Seat(object):
            class ai(object):
                last_report = {'value': 0.5, 'samples': 2, 'sims': 8, 'probs': [0.5, 0.5],
                               'options': [(0.5, 'U-turn'), (0.2, 'switch X')], 'time': 0.1}
        seat = Seat()
        self.assertEqual(E._thought(seat), {'value': 0.5, 'samples': 2, 'sims': 8, 'probs': [0.5, 0.5],
                                            'options': [[0.5, 'U-turn'], [0.2, 'switch X']]})
        self.assertIsNone(E._thought(seat))            # the same report object again: it is not a new decision
        Seat.ai.last_report = dict(Seat.ai.last_report, value=0.7)
        self.assertEqual(E._thought(seat)['value'], 0.7)
        self.assertIsNone(E._thought(object()))        # no AI, no report
        Seat.ai.last_report = {'strange': 1}
        self.assertEqual(E._thought(seat), {'unparsable': 'dict'})


# ---------------------------------------------------------------- the arena
class Arena(unittest.TestCase):

    def test_the_record_is_what_the_arena_reports(self):
        from ai import arena
        for name in ('u_turn', 'hazard_faint', 'beta_crash', 'aborted'):
            job, record = scenario(name)
            mine = quiet(E.play_arena, job)
            theirs = quiet(arena.play_one, tuple_of(job))
            self.assertEqual(mine['output'], dict((k, v) for k, v in theirs.items() if k != 'think'), name)
            self.assertEqual(mine['final']['outcome'], arena_outcome(theirs), name)


    def test_the_arena_record_verifies_against_itself(self):
        for name in ('u_turn', 'forced_by_foe', 'hazard_faint', 'beta_crash'):
            job, record = scenario(name)
            self.assertIsNone(arena_check(arena_baseline(job), job), name)
        job, _ = scenario('u_turn')
        arena = arena_baseline(job)
        for key, tokens in (('stats', [0]), ('log', None), ('calls', [0]), ('reason', None), ('names', [0])):
            other = deep(arena)
            if tokens:
                other['output'][key][tokens[0]] = 'changed'
            else:
                other['output'][key] = 'changed'
            found = arena_check(other, job)
            where = ''.join('[%d]' % token for token in tokens) if tokens else ''
            self.assertEqual((found.category, found.path), ('output.' + key, '$.output.%s%s' % (key, where)), key)


    def test_a_team_that_does_not_load(self):
        job = E.job_of(['RandomPlayer', 'RandomPlayer'], ('Not a team sheet\nat all', 3), 1)
        played = quiet(E.play_env, job)
        self.assertEqual((played['final']['outcome'], played['points'], played['final']['error_type'] is not None),
                         ('setup-error', [], True))
        arena = quiet(E.play_arena, job)
        # the arena gets as far as dealing the teams: what fails there it reports as a crash
        self.assertEqual(arena['final']['outcome'], 'crash')
        self.assertTrue(arena['output']['reason'].startswith('crash:'))
        self.assertEqual(quiet(E.play_arena, E.job_of(['NoPlayer', 'RandomPlayer'], (3, 17), 1))['final']['outcome'],
                         'setup-error')


# ---------------------------------------------------------------- the engine changed
class EngineChanged(unittest.TestCase):
    """The code is changed where it is patched, for a while: the record made before must tell, and must
    be silent again once the change is taken back."""

    def test_the_damage_coefficient(self):
        for name in ('u_turn', 'forced_by_foe', 'mega_z', 'struggle', 'hazard_faint'):
            job, record = scenario(name)
            arena = arena_baseline(job)
            with with_damage_changed(1.02):
                found = replay(record, job)
                self.assertIsNotNone(found, name)
                self.assertIn(found.category, ('obs', 'other', 'trace'), '%s: %s' % (name, found))
                if found.category in ('obs', 'other'):
                    self.assertRegex(found.path, r'^\$\.points\[\d+\]\.(obs|other)\.(my_team\.pkms\[\d+\]\.hp'
                                     r'|foe_team\.pkms\[\d+\]\.hp_perc)$', name)
                self.assertIsNotNone(arena_check(arena, job), name)
            if name == 'u_turn':                        # taken back: nothing is found any more
                self.assertIsNone(replay(record, job), name)
                self.assertIsNone(arena_check(arena, job), name)

    def test_an_event_no_longer_logged(self):
        job, record = scenario('voluntary_switch')
        arena = arena_baseline(job)
        with without_withdraw():
            found = replay(record, job)
            other = arena_check(arena, job)
        for found in (found, other):                  # the event of the record is not in the game played
            self.assertEqual((found.category, found.recorded['event'], found.played), ('events', 'withdraw', '<missing>'),
                             found.path)
            self.assertRegex(found.path, r'^\$\.points\[\d+\]\.events\[\d+\]$')
        self.assertIsNone(replay(record, job))
        self.assertIsNone(arena_check(arena, job))

    def test_the_text_of_an_event(self):
        job, record = scenario('u_turn')
        arena = arena_baseline(job)
        with with_text_changed(' (changed)'):
            found = replay(record, job)
            other = arena_check(arena, job)
        self.assertEqual(found.category, 'events')
        self.assertTrue(found.path.endswith('.text'), found.path)
        self.assertTrue(other.path.endswith('.text'), other.path)
        self.assertIsNone(replay(record, job))
        self.assertIsNone(arena_check(arena, job))

    def test_a_score_of_the_ai(self):
        job, record = scenario('smart')
        i = first_point(record, lambda p: p['kind'] == 'turn')
        with with_scores_changed(0.01):
            found = follow(record, job)
            self.assertIsNone(replay(record, job))     # the engine alone is not touched by it
        self.assertEqual((found.category, found.path), ('ai', '$.points[%d].ai.options[0][0]' % i))
        self.assertIsNone(E.compare_game(record, smart_followed(), ai=True))

    def test_an_engine_crash_is_told_apart_and_plays_the_same_again(self):
        from engine.utils import Utils
        job, _ = scenario('short_game')
        original, calls = Utils.finish_turn, weakref.WeakKeyDictionary()

        def finish_turn(this, env, players):
            calls[env] = calls.get(env, 0) + 1
            if calls[env] == 5:                    # a bug put into the engine: at the end of the fourth turn (call 1 is after leads, #109)
                raise ValueError('a bug put here for the test')
            return original(this, env, players)

        with patched(Utils, 'finish_turn', finish_turn):
            played = quiet(E.play_env, job)
            final = played['final']
            self.assertEqual((final['outcome'], final['rounds'], final['at'], final['error_type'], final['error'],
                              final['frames'][-1]), ('crash', 4, ['turn', 4], 'ValueError',
                                                     'ValueError: a bug put here for the test', 'finish_turn'))
            record = {'points': played['points'], 'trace': played['trace'], 'final': final}
            self.assertIsNone(replay(record, job))        # the same crash at the same place
            self.assertIsNone(follow(record, job))
        found = replay(record, job)                      # without the bug the game is not this one
        self.assertEqual(found.category, 'trace')
        record['final']['frames'] = ['step', '_loop', 'finish_turn_wrong']
        with patched(Utils, 'finish_turn', finish_turn):
            self.assertEqual(replay(record, job).path, '$.final.frames')

    def test_crash_counter_tracks_env_object_not_address(self):
        """Pending issue 130: keying ``calls`` by ``id(env)`` leaks counts across games when Python
        reuses a garbage-collected ``Env``'s address; ``WeakKeyDictionary`` drops dead entries."""
        import ast
        import gc
        from engine.env import Env
        from engine.utils import Utils

        with open(os.path.abspath(__file__), encoding='utf-8') as handle:
            tree = ast.parse(handle.read())
        cls = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == 'EngineChanged')
        method = next(node for node in cls.body if isinstance(node, ast.FunctionDef)
                      and node.name == 'test_an_engine_crash_is_told_apart_and_plays_the_same_again')
        self.assertNotIn('id(', ast.unparse(method))
        calls = weakref.WeakKeyDictionary()
        first = Env()
        calls[first] = 5
        first_id = id(first)
        del first
        gc.collect()
        self.assertEqual(len(calls), 0)
        # Allocate fresh Env instances and verify any reused address starts at 0, never inheriting 5.
        reused = False
        for _ in range(32):
            fresh = Env()
            self.assertEqual(calls.get(fresh, 0), 0)
            if id(fresh) == first_id:
                reused = True
                calls[fresh] = 1
                break
        self.assertIsInstance(next(iter(calls), None), (Env, type(None)))
        self.assertTrue(reused or len(calls) == 0)
        self.assertTrue(issubclass(Utils, object))


# ---------------------------------------------------------------- files that are no record
class Files(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.mkdtemp(prefix='pbe-equivalence-')
        cls.job, cls.record = scenario('u_turn')
        cls.head = E.manifest('env', 'engine', [cls.job], {'seats': ['RandomPlayer', 'RandomPlayer']})
        cls.good = os.path.join(cls.folder, 'good.jsonl')
        E.write_record(cls.good, cls.head, [(0, cls.record)])
        with open(cls.good, encoding='utf-8') as handle:
            cls.lines = handle.read().splitlines()
        cls.manifest, cls.game = json.loads(cls.lines[0]), json.loads(cls.lines[1])

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.folder)

    def write(self, name, lines, gz=False):
        path = os.path.join(self.folder, name)
        opener = gzip.open if gz else open
        with opener(path, 'wt', encoding='utf-8') as handle:
            handle.write('\n'.join(lines) + '\n')
        return path

    def refused(self, path, piece):
        with self.assertRaises(E.RecordError) as caught:
            E.read_record(path)
        self.assertIn(piece, str(caught.exception))

    def test_a_good_file_round_trips(self):
        head, games = E.read_record(self.good)
        self.assertEqual([job['teams'] for job in head['jobs']], [self.job['teams']])
        self.assertEqual((head['driver'], head['mode'], head['version'], head['format']),
                         ('env', 'engine', E.VERSION, E.FORMAT))
        self.assertEqual(len(games), 1)
        self.assertEqual(games[0][1], self.record)
        self.assertEqual(head['jobs_digest'], E.digest(E.canonical(head['jobs'])))
        self.assertEqual(sorted(head['data']), sorted(E.DATA_FILES))
        zipped = self.write('good.jsonl.gz', self.lines, gz=True)
        self.assertEqual(E.read_record(zipped)[1][0][1], self.record)

    def test_the_manifest_tells_what_made_the_games(self):
        head = self.manifest
        for key in ('created', 'argv', 'commit', 'worktree', 'python', 'implementation', 'platform', 'packages',
                    'data', 'jobs', 'jobs_digest', 'rng', 'config', 'tool', 'round_limit'):
            self.assertIn(key, head)
        self.assertRegex(head['tool'], r'^[0-9a-f]{40}$')
        self.assertEqual(head['round_limit'], E.ROUND_LIMIT)
        self.assertEqual(head['mapping'], encode.MAPPING)      # what a neural seat reads of the observation
        self.assertRegex(head['commit'], r'^[0-9a-f]{40}$')
        self.assertRegex(head['worktree'], r'^(clean|[0-9a-f]{40})$')
        self.assertEqual(head['python'], platform.python_version())
        self.assertEqual(sorted(head['packages']), ['PyQt5', 'numpy', 'redis', 'torch', 'werkzeug'])
        for name in ('PyQt5', 'numpy', 'redis', 'werkzeug'):      # read without setuptools: a venv of Python
            self.assertRegex(head['packages'][name] or '', r'^\d+\.\d+', name)   # 3.12 has none to import

    def test_a_record_is_never_overwritten(self):
        with self.assertRaises(E.RecordError):
            E.write_record(self.good, self.head, [])
        self.assertFalse(os.path.exists(self.good + '.part'))

    def test_another_version_or_format(self):
        for key, value, piece in (('version', 99, 'version 99'), ('format', 'other', 'not a record'),
                                  ('format', None, 'not a record')):
            head = dict(self.manifest, **{key: value})
            self.refused(self.write('bad.jsonl', [json.dumps(head), self.lines[1]]), piece)

    def test_empty_or_no_game(self):
        self.refused(self.write('empty.jsonl', []), 'empty')
        self.refused(self.write('head.jsonl', [self.lines[0]]), 'no game')
        self.refused(self.write('blank.jsonl', ['']), 'is no record')


    def test_cut_short(self):
        self.refused(self.write('cut.jsonl', [self.lines[0], self.lines[1][:len(self.lines[1]) // 2]]), 'cut short')
        zipped = self.write('whole.jsonl.gz', self.lines, gz=True)
        with open(zipped, 'rb') as handle:
            blob = handle.read()
        cut = os.path.join(self.folder, 'cut.gz')
        with open(cut, 'wb') as handle:
            handle.write(blob[:len(blob) // 2])
        self.refused(cut, 'cannot read')
        self.refused(os.path.join(self.folder, 'missing.jsonl'), 'cannot read')

    def test_a_field_missing(self):
        def game(**changes):
            out = deep(self.game)
            out['record'].update(changes)
            return json.dumps(out)
        self.refused(self.write('x.jsonl', [self.lines[0], game(final=None)]), 'are not data')
        out = deep(self.game)
        del out['record']['final']
        self.refused(self.write('x.jsonl', [self.lines[0], json.dumps(out)]), 'no final')
        out = deep(self.game)
        del out['record']['points']
        self.refused(self.write('x.jsonl', [self.lines[0], json.dumps(out)]), 'no points')
        self.refused(self.write('x.jsonl', [self.lines[0], game(points=[])]), 'no decision point')
        out = deep(self.game)
        del out['record']['points'][3]['mask']
        self.refused(self.write('x.jsonl', [self.lines[0], json.dumps(out)]), 'without kind, pid')
        out = deep(self.game)
        del out['game']
        self.refused(self.write('x.jsonl', [self.lines[0], json.dumps(out)]), 'not a game')
        head = dict(self.manifest)
        del head['jobs']
        self.refused(self.write('x.jsonl', [json.dumps(head), self.lines[1]]), 'no jobs')

    def test_digests_without_data(self):
        out = deep(self.game)
        out['record']['points'] = [dict((k, v) for k, v in point.items() if k in ('kind', 'pid', 'round', 'digest'))
                                   for point in out['record']['points']]
        self.refused(self.write('x.jsonl', [self.lines[0], json.dumps(out)]), 'not only a digest')

    def test_the_manifest_must_hold_a_job_for_every_game(self):
        head = dict(self.manifest, jobs=[self.job, self.job])
        code, text = run_command('verify', self.write('x.jsonl', [json.dumps(head), self.lines[1]]), '--workers', '1')
        self.assertEqual((code, '2 jobs for 1 game' in text), (2, True))
        out = dict(self.game, game=7)
        code, text = run_command('verify', self.write('x.jsonl', [self.lines[0], json.dumps(out)]), '--workers', '1')
        self.assertEqual((code, 'not one of the 1 jobs' in text), (2, True))


# ---------------------------------------------------------------- the commands
class Commands(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.mkdtemp(prefix='pbe-equivalence-cli-')
        cls.teams = '%d,%d' % tuple(SCENARIOS['u_turn']['presets'])

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.folder)

    def path(self, name):
        return os.path.join(self.folder, name)

    def test_record_and_verify(self):
        out = self.path('random.jsonl.gz')
        code, text = run_command('record', '--seats', 'RandomPlayer,RandomPlayer', '--teams', self.teams,
                                 '--games', '2', '--seed', '1', '--workers', '1', '--out', out)
        self.assertEqual(code, 0, text)
        self.assertIn('Recorded 2 games of RandomPlayer, RandomPlayer (env, engine)', text)
        self.assertIn('decision points: in_turn', text)
        code, text = run_command('verify', out, '--workers', '1')
        self.assertEqual(code, 0, text)
        self.assertIn('2 games, 2 same, 0 differ', text)
        with gzip.open(out, 'rt', encoding='utf-8') as handle:
            head = json.loads(handle.readline())
        rng = random.Random(1)
        seeds = [rng.randrange(1 << 30) for _ in range(2)]
        self.assertEqual([(job['presets'], job['seed']) for job in head['jobs']],
                         [(list(SCENARIOS['u_turn']['presets']), seed) for seed in seeds])
        self.assertEqual(head['config']['seats'], ['RandomPlayer', 'RandomPlayer'])


    def test_record_with_several_workers_and_mirrored_games(self):
        out = self.path('mirror.jsonl')
        code, text = run_command('record', '--ai', 'AlphaPlayer', '--games', '4', '--seed', '9', '--mirror',
                                 '--teams', self.teams, '--workers', '2', '--out', out)
        self.assertEqual(code, 0, text)
        with open(out, encoding='utf-8') as handle:
            head = json.loads(handle.readline())
        jobs = head['jobs']
        self.assertEqual([job['seats'] for job in jobs], [['AlphaPlayer', 'AlphaPlayer']] * 4)
        self.assertEqual([job['seed'] for job in jobs][0::2], [job['seed'] for job in jobs][1::2])   # a pair: one seed
        self.assertEqual([job['presets'] for job in jobs][0::2],
                         [job['presets'][::-1] for job in jobs][1::2])                                 # teams swapped
        self.assertEqual(len({job['seed'] for job in jobs}), 2)
        code, text = run_command('verify', out, '--workers', '2')
        self.assertEqual(code, 0, text)

    def test_the_decisions_of_an_ai_with_its_own_samples(self):
        out = self.path('smart-default.jsonl.gz')
        code, text = run_command('record', '--mode', 'ai', '--seats', 'SmartPlayer,RandomPlayer', '--samples', 'default',
                                 '--teams', self.teams, '--games', '1', '--seed', '1', '--workers', '1', '--out', out)
        self.assertEqual(code, 0, text)
        with gzip.open(out, 'rt', encoding='utf-8') as handle:
            head, line = json.loads(handle.readline()), json.loads(handle.readline())
        self.assertEqual((head['mode'], head['config']['samples'], head['jobs'][0]['samples']), ('ai', 'default', None))
        self.assertGreater(sum(1 for point in line['record']['points'] if point.get('ai')), 5)
        for mode in ('ai', 'engine'):
            code, text = run_command('verify', out, '--mode', mode, '--workers', '1')
            self.assertEqual((code, '1 games, 1 same, 0 differ' in text), (0, True), text)
        for bad in ('0', 'few'):
            code, text = run_command('record', '--mode', 'ai', '--ai', 'SmartPlayer', '--samples', bad, '--teams',
                                     self.teams, '--games', '1', '--seed', '1', '--out', self.path('none.jsonl.gz'))
            self.assertEqual(code, 2, bad)

    def test_the_samples_of_what_the_clients_are_sent(self):
        out, corpus = self.path('ui/messages.jsonl.gz'), self.path('ui/corpus')
        code, text = run_command('ui', '--workers', '4', '--out', out, '--corpus', corpus)
        self.assertEqual(code, 0, text)
        self.assertIn('Recorded 9 samples', text)
        self.assertEqual(len([name for name in os.listdir(corpus) if name.endswith('.jsonl.gz')]),
                         2 * len(UI_SAMPLES))
        code, text = run_command('verify', out, '--workers', '2')
        self.assertEqual((code, '9 samples, 9 same, 0 differ' in text), (0, True), text)
        self.assertEqual(run_command('ui', '--workers', '1', '--out', out)[0], 2)        # never overwritten
        other = self.path('ui/other.jsonl.gz')
        self.assertEqual(run_command('ui', '--workers', '4', '--out', other, '--corpus', corpus)[0], 2)
        self.assertFalse(os.path.exists(other))            # the messages of a seat are never overwritten either
        with gzip.open(out, 'rt', encoding='utf-8') as handle:
            head, line = json.loads(handle.readline()), json.loads(handle.readline())
        self.assertEqual((head['format'], head['driver'], head['mode']), (E.UI_FORMAT, 'session', 'engine'))
        self.assertEqual([sample['name'] for sample in head['samples']], sorted(UI_SAMPLES))
        self.assertEqual(len(head['jobs']), sum(len(sample['games']) for sample in head['samples']))
        with gzip.open(os.path.join(corpus, 'surrender.seat1.jsonl.gz'), 'rt', encoding='utf-8') as handle:
            events = [json.loads(text) for text in handle]
        self.assertTrue(any('forfeit' in event for event in events))
        last = [event['msg'] for event in events if 'msg' in event][-1]
        self.assertEqual((last['action_required'], sorted(last['state'])),
                         (3, ['env', 'foe_team', 'loser', 'my_team', 'round']))
        bad = self.path('ui/bad.jsonl')                 # the manifest of a game record over a line of a sample
        with open(bad, 'w', encoding='utf-8') as handle:
            handle.write(json.dumps(dict(head, format=E.FORMAT)) + '\n')
            handle.write(json.dumps({'game': 0, 'record': line['record']}) + '\n')
        code, text = run_command('verify', bad, '--workers', '1')
        self.assertEqual((code, 'no points' in text), (2, True), text)
        no_streams = dict(line['record'])
        del no_streams['streams']                     # a sample without the streams of its seats
        with open(bad, 'w', encoding='utf-8') as handle:
            handle.write(json.dumps(head) + '\n' + json.dumps({'game': 0, 'record': no_streams}) + '\n')
        code, text = run_command('verify', bad, '--workers', '1')
        self.assertEqual((code, 'not a sample' in text), (2, True), text)
        bad = self.path('ui/bad-samples.jsonl')
        with open(bad, 'w', encoding='utf-8') as handle:
            handle.write(json.dumps(head) + '\n' + json.dumps({'game': 0, 'record': line['record']}) + '\n')
        head_bad = dict(head, samples=[])
        with open(bad, 'w', encoding='utf-8') as handle:
            handle.write(json.dumps(head_bad) + '\n' + json.dumps({'game': 0, 'record': line['record']}) + '\n')
        code, text = run_command('verify', bad, '--workers', '1')
        self.assertEqual((code, '0 samples for 1 lines' in text), (2, True), text)

    @unittest.skipUnless(os.path.exists(ASSETS), NO_ASSETS)
    def test_the_samples_as_seats_that_animate_the_battle_take_them(self):
        from ui import beats as beats_module
        out, corpus = self.path('ui-animate/messages.jsonl.gz'), self.path('ui-animate/corpus')
        code, text = run_command('ui', '--workers', '4', '--out', out, '--corpus', corpus, '--animate')
        self.assertEqual(code, 0, text)
        self.assertIn('Recorded 9 samples', text)
        self.assertEqual(len([name for name in os.listdir(corpus) if name.endswith('.jsonl.gz')]),
                         2 * len(UI_SAMPLES))
        code, text = run_command('verify', out, '--workers', '2')     # played again as it was recorded
        self.assertEqual((code, '9 samples, 9 same, 0 differ' in text, ', animated' in text), (0, True, True), text)
        with gzip.open(out, 'rt', encoding='utf-8') as handle:
            head, line = json.loads(handle.readline()), json.loads(handle.readline())
        self.assertIs(head['animate'], True)
        self.assertEqual([sample['name'] for sample in head['samples']], sorted(UI_SAMPLES))
        beats = [event[1] for stream in line['record']['streams'] for event in stream
                 if event[0] == 'msg' and 'beat' in event[1]]
        self.assertTrue(beats)                                  # the first sample has moves played: it has beats
        self.assertTrue(all(beat['action_required'] is None and beat['beat'] for beat in beats))
        with gzip.open(os.path.join(corpus, 'surrender.seat1.jsonl.gz'), 'rt', encoding='utf-8') as handle:
            events = [json.loads(text) for text in handle]
        self.assertTrue(any('beat' in event.get('msg', {}) for event in events))      # what a page is driven with
        self.assertTrue(any('forfeit' in event for event in events))
        none = self.path('ui-animate/none.jsonl.gz')
        with patched(beats_module, 'catalog', lambda path: {'moves': {}, 'clips': {}}):
            code, text = run_command('ui', '--workers', '1', '--out', none, '--animate')   # nothing to play
        self.assertEqual((code, 'the assets hold no animations' in text), (2, True), text)
        self.assertFalse(os.path.exists(none))

    def test_what_the_commands_refuse(self):
        out = self.path('none.jsonl')
        self.assertEqual(run_command('record', '--games', '3', '--mirror', '--teams', self.teams, '--seed', '1',
                                     '--out', out)[0], 2)                            # a pair needs two games
        self.assertEqual(run_command('record', '--games', '0', '--teams', self.teams, '--seed', '1',
                                     '--out', out)[0], 2)
        self.assertEqual(run_command('record', '--mode', 'ai', '--ai', 'SmartPlayer', '--teams', self.teams,
                                     '--games', '1', '--seed', '1', '--out', out)[0], 2)   # no samples given
        self.assertEqual(run_command('record', '--teams', '3', '--games', '1', '--seed', '1',
                                     '--out', out)[0], 2)                            # one team is not two
        self.assertFalse(os.path.exists(out))
        self.assertEqual(run_command('verify', self.path('missing.jsonl'))[0], 2)

    def test_a_difference_fails_the_run_unless_it_is_known(self):
        out = self.path('known.jsonl.gz')
        code, text = run_command('record', '--seats', 'RandomPlayer,RandomPlayer', '--teams', self.teams,
                                 '--games', '2', '--seed', '5', '--workers', '1', '--out', out)
        self.assertEqual(code, 0, text)
        rule = self.path('rule.json')
        with with_damage_changed(1.05):
            code, text = run_command('verify', out, '--workers', '1', '--show', '5')
            self.assertEqual(code, 1, text)
            self.assertIn('2 games, 0 same, 2 differ', text)
            self.assertIn('FAILED', text)
            self.assertRegex(text, r'game \d+( \(round \d+, \w+, side \d\))?: \[\w+\] \$\.')
            rules = []
            for line in text.splitlines():
                if line.startswith('game '):
                    rules.append({'game': int(line.split()[1].rstrip(':')), 'why': 'a test',
                                  'category': line.split('[', 1)[1].split(']')[0],
                                  'path': line.split('] ')[1].split(': recorded')[0]})
            self.assertEqual([rule['game'] for rule in rules], [0, 1])

            def known(entries):
                with open(rule, 'w', encoding='utf-8') as handle:
                    json.dump(entries, handle)
                return run_command('verify', out, '--workers', '1', '--known', rule)

            code, text = known(rules)                  # every difference is one that was expected
            self.assertEqual((code, '2 as known' in text), (0, True), text)
            code, text = known(rules[:1])              # one game still differs and nothing says it may
            self.assertEqual((code, '1 as known' in text), (1, True), text)
            other = [dict(rules[0], category='events')]
            code, text = known(other)                  # a rule is of one field: another one does not cover it
            self.assertEqual(code, 1, text)
            self.assertEqual(known([])[0], 1)
        with open(rule, 'w', encoding='utf-8') as handle:
            json.dump(rules, handle)
        code, text = run_command('verify', out, '--workers', '1', '--known', rule)
        self.assertEqual(code, 1, text)                # expected differences that did not show
        self.assertIn('did not show', text)
        code, text = run_command('verify', out, '--workers', '1')
        self.assertEqual((code, '2 games, 2 same, 0 differ' in text), (0, True), text)


# ---------------------------------------------------------------- values as data
class Values(unittest.TestCase):

    def test_every_kind_of_value_has_one_form(self):
        class Kind(enum.Enum):
            one = 1

        value = {'tuple': (1, 2.5), 'int_keys': {2: 'b', 1: 'a'}, 'set': set([3, 1, 2]), 'enum': Kind.one,
                 'nan': float('nan'), 'inf': float('inf'), '-inf': -float('inf'), 'bytes': b'\x00\x01',
                 'array': np.array([True, False]), 'scalar': np.float64(0.5), 'bool': np.bool_(True),
                 'nested': [{('x',): None}], 'empty': ({}, [], set()), 'zero': np.float64(0.1) + np.float64(0.2)}
        tree = E.normalize(value)
        self.assertEqual(tree['tuple'], {'$tuple': [1, 2.5]})
        self.assertEqual(tree['int_keys'], {'$dict': [[1, 'a'], [2, 'b']]})
        self.assertEqual(tree['set'], {'$set': [1, 2, 3]})
        self.assertEqual(tree['enum'], {'$enum': ['Kind', 1]})
        self.assertEqual([tree[k] for k in ('nan', 'inf', '-inf')],
                         [{'$float': 'nan'}, {'$float': 'inf'}, {'$float': '-inf'}])
        self.assertEqual(tree['bytes'], {'$bytes': '0001'})
        self.assertEqual((tree['array'], tree['scalar'], tree['bool']), ([True, False], 0.5, True))
        self.assertEqual((type(tree['scalar']), type(tree['bool']), type(tree['array'][0])), (float, bool, bool))
        self.assertEqual(tree['nested'], [{'$dict': [[{'$tuple': ['x']}, None]]}])
        self.assertEqual(tree['empty'], {'$tuple': [{}, [], {'$set': []}]})
        self.assertEqual(E.canonical(tree['zero']), E.canonical(0.1 + 0.2))     # no more digits than there are
        self.assertEqual(json.loads(E.canonical(tree)), tree)        # it goes through JSON and back
        again = E.normalize(dict((k, value[k]) for k in reversed(list(value))))
        self.assertEqual(E.canonical(again), E.canonical(tree))


    def test_plain_data_is_left_as_it_is_and_frozen_at_once(self):
        plain = {'a': [1, 2.5, None, True, 'x', {'b': []}], 'c': {'d': -0.0}}
        tree, text = E.freeze(plain)
        self.assertEqual(tree, plain)
        self.assertEqual(E.digest(text), E.digest(E.canonical(E.normalize(plain))))
        plain['a'][0] = 99
        self.assertEqual(tree['a'][0], 1)

    def test_an_unknown_object_is_an_error(self):
        for value in (object(), print, object().__class__, {'x': object()}, [object()]):
            with self.assertRaises(E.RecordError):
                E.normalize(value)

    def test_a_pokemon_is_its_seat_and_slot(self):
        from ai.players import RandomPlayer
        from engine.pokemon import Pokemon
        player, other = RandomPlayer.__new__(RandomPlayer), RandomPlayer.__new__(RandomPlayer)
        player.pid, player.pkms, player.name = 1, [Pokemon.__new__(Pokemon), Pokemon.__new__(Pokemon)], 'BJK'
        other.pid, other.pkms, other.name = 0, [Pokemon.__new__(Pokemon)], 'Satoshi'
        mon = player.pkms[1]
        mon.pid, mon.pkm_id, mon.name = 1, 1, 'X'
        self.assertEqual(E.normalize([mon, player, other]),
                         [{'$mon': [1, 1, 'X']}, {'$player': [1, 'BJK']}, {'$player': [0, 'Satoshi']}])


    def test_what_changed_and_the_first_difference(self):
        before = E.normalize({'a': [1, 2, {'b': 'c'}], 'd': {'e': 1.0}, 'gone': [1], 't': (1, 2)})
        after = E.normalize({'a': [1, 3, {'b': 'c', 'f': None}], 'd': {'e': 2}, 't': [1, 2], 'new': 'x'})
        self.assertEqual(E.encode_obs(before, after), {'$delta': [      # by place, however it was found
            [['a', 1], 3], [['a', 2, 'f'], None], [['d', 'e'], 2], [['gone'], E.REMOVED], [['new'], 'x'],
            [['t'], [1, 2]]]})
        self.assertEqual(E.encode_obs(after, after), E.SAME)
        self.assertEqual(E.encode_obs(None, after), after)
        self.assertEqual(E.decode_obs(before, E.encode_obs(before, after)), after)
        self.assertEqual(E.decode_obs(before, E.SAME), before)
        # the same after the file: the markers are known by what they hold, not by where they live
        through = lambda value: json.loads(json.dumps(value))                      # noqa: E731
        self.assertEqual(E.decode_obs(through(before), through(E.encode_obs(before, after))), after)
        self.assertEqual(E.decode_obs(through(after), through(E.SAME)), after)
        with self.assertRaises(E.RecordError):
            E.decode_obs(None, through(E.SAME))
        for old, new, where in (({'a': 1}, {'a': 2}, ['a']), ({'a': [1]}, {'a': [1, 2]}, ['a', 1]),
                                ({'a': {'b': 1}}, {'a': {}}, ['a', 'b']), ([1, 2], [2, 1], [0]),
                                ({'a': 1}, {'a': '1'}, ['a']), (None, 0, []), ({}, {'a': {'b': [None]}}, ['a']),
                                ({'a': {'b': [1]}}, {'a': {'b': [None]}}, ['a', 'b', 0]), (1, True, []), (1, 1.0, [])):
            self.assertEqual(E.first_difference(old, new)[:1], (where,), (old, new))
        self.assertIsNone(E.first_difference(after, E.normalize(after)))
        self.assertEqual(E.path_text(['my_team', 'pkms', 3, 'hp']), '$.my_team.pkms[3].hp')
        self.assertEqual(E.path_text(['a b', 0]), '$["a b"][0]')
        self.assertEqual(E.path_text([]), '$')
        self.assertEqual(E.first_difference([1], [1, 2])[1:], (E._MISSING, 2))
        for old, new, where in (([1, 2, 3], [1, 3], [1]), ([1, 3], [1, 2, 3], [1]), ([1, 2], [1, 3, 2], [1]),
                                ([[1], [2]], [[2]], [0])):
            found = E.first_difference(old, new)
            self.assertEqual(found[0], where, (old, new))
        self.assertEqual(str(E.Mismatch('obs', '$.a', E._MISSING, 3)), '$.a: recorded <missing>, played 3')


# ---------------------------------------------------------------- the game as the real one is played
class SessionedGame(unittest.TestCase):
    """The game as the session plays it (``play_sessioned``): the actions of a record, the messages the clients
    are sent.  Until batch 4e of the refactor (2026-12-09) this was the threaded game's; the thread of its own that
    asked the seats is gone with it, and so is the refusal of a record that ran into the round limit (the session has
    no round limit)."""


    def test_the_session_game_plays_the_recorded_actions(self):
        for name in ('u_turn', 'hazard_faint'):
            job, record = scenario(name)
            played = quiet(E.play_sessioned, [(record, job)])
            self.assertEqual([(p['kind'], p['pid'], p['round']) for p in played['points']],
                             [(p['kind'], p['pid'], p['round']) for p in record['points']], name)
            found = E.compare_game({'points': record['points'], 'final': dict(record['final'], rounds=None)},
                                   dict(played, final=dict(played['final'], rounds=None)))
            self.assertIsNone(found, '%s: %s' % (name, found))
            self.assertEqual((played['final']['outcome'], played['final']['winner'], played['final']['rounds']),
                             ('decided', record['final']['winner'], record['final']['rounds']), name)
            if name == 'u_turn':                        # the same messages again
                again = quiet(E.play_sessioned, [(record, job)])
                self.assertEqual(again['messages'], played['messages'])

    def test_the_messages_the_clients_would_get(self):
        job, record = scenario('u_turn')
        played = quiet(E.play_sessioned, [(record, job)])
        messages = played['messages']
        self.assertGreater(len(messages), 100)
        self.assertTrue(all(uid in (0, 1) and sorted(msg) == ['action_required', 'log', 'state']
                            for uid, msg in messages))
        self.assertEqual([m[1]['log'] for m in messages[:2]], ['The game between Satoshi and BJK started!'] * 2)
        lines = [m[1]['log'] for m in messages if m[0] == 0 and m[1]['action_required'] is None]   # the log, a line a message
        point_texts = [e['text'] for p in played['points'] for e in p['events']]
        self.assertEqual(lines[3:], point_texts + [e['text'] for e in played['final']['events']])
        self.assertEqual(lines[:3], [m[1]['log'] for m in messages
                                     if m[0] == 1 and m[1]['action_required'] is None][:3])
        # every time a seat is asked, its client is told so; then both are told that it is over
        asked = [(uid, msg['action_required']) for uid, msg in messages if msg['action_required'] is not None]
        self.assertEqual(asked, [(p['pid'], ASKED[p['kind']]) for p in played['points']] + [(0, 3), (1, 3)])
        self.assertEqual([m[1]['log'] for m in messages[-2:]], ['', ''])
        last = {}
        for uid, msg in messages:
            last[uid] = E.decode_obs(last.get(uid), msg['state'])
        self.assertEqual(sorted(last[0]), ['env', 'foe_team', 'loser', 'my_team', 'round'])
        self.assertEqual((last[0]['round'], last[1]['round']), (record['final']['rounds'],) * 2)
        loser = 'BJK' if record['final']['winner'] == 0 else 'Satoshi'
        self.assertEqual((last[0]['loser'], last[1]['loser']), (loser, loser))
        self.assertEqual(played['ended']['win_loss'][record['final']['winner']], 1)
        self.assertEqual(len(played['streams']), 2)
        for uid, stream in enumerate(played['streams']):    # by seat: the same messages, and what the seat answered
            self.assertEqual([event[1] for event in stream if event[0] == 'msg'],
                             [msg for that, msg in messages if that == uid])
            self.assertEqual([event[1] for event in stream if event[0] == 'sent'],
                             [engine_action(p['action']) for p in played['points'] if p['pid'] == uid])

    @unittest.skipUnless(os.path.exists(ASSETS), NO_ASSETS)
    def test_the_battle_as_a_seat_that_animates_it_takes_it(self):
        """``animate``: the seats are clients that animate the battle -- the same battle, its lines grouped
        into beats, one message a beat that carries it, and a seat asked outside the beats."""
        from ui import beats as beats_module
        job, record = scenario('u_turn')
        played = quiet(E.play_sessioned, [(record, job)], animate=True)
        found = E.compare_game({'points': record['points'], 'final': dict(record['final'], rounds=None)},
                               dict(played, final=dict(played['final'], rounds=None)))
        self.assertIsNone(found, found)                       # the same battle, point by point
        self.assertEqual((played['final']['outcome'], played['final']['winner'], played['final']['rounds']),
                         ('decided', record['final']['winner'], record['final']['rounds']))
        messages = played['messages']
        self.assertTrue(all(uid in (0, 1) and sorted(msg) in (['action_required', 'beat', 'log', 'state'],
                                                           ['action_required', 'log', 'state'])
                            for uid, msg in messages))
        without = [(uid, msg) for uid, msg in messages if 'beat' not in msg]
        # what is no beat: the three lines of the opening (to both seats), every ask, and the end
        self.assertEqual([(uid, msg['action_required']) for uid, msg in without],
                         [(pid, None) for _ in range(3) for pid in (0, 1)]
                         + [(p['pid'], ASKED[p['kind']]) for p in played['points']] + [(0, 3), (1, 3)])
        self.assertEqual([msg['log'] for uid, msg in without[:2]], ['The game between Satoshi and BJK started!'] * 2)
        self.assertTrue(all(msg['action_required'] is None and msg['beat'] for uid, msg in messages if 'beat' in msg))
        beats = [msg for uid, msg in messages if uid == 0 and 'beat' in msg]
        events = [e for p in played['points'] for e in p['events']] + played['final']['events']
        lines = [line for e in events for line in e['text'].split('\n') if line]
        self.assertEqual([line for msg in beats for line in msg['log'].split('\n') if line], lines)   # a beat: some lines
        self.assertLess(len(beats), len(lines))
        self.assertTrue(all(msg['log'] for msg in beats))
        for uid, stream in enumerate(played['streams']):       # each seat its message, with its beat
            self.assertEqual([event[1] for event in stream if event[0] == 'msg'],
                             [msg for that, msg in messages if that == uid])
            self.assertEqual([event[1] for event in stream if event[0] == 'sent'],
                             [engine_action(p['action']) for p in played['points'] if p['pid'] == uid])
        self.assertEqual(quiet(E.play_sessioned, [(record, job)], animate=True)['messages'], messages)   # the same again
        with patched(beats_module, 'catalog', lambda path: {'moves': {}, 'clips': {}}):
            with self.assertRaises(E.RecordError) as caught:            # nothing to play: said so
                quiet(E.play_sessioned, [(record, job)], animate=True)
        self.assertIn('the assets hold no animations', str(caught.exception))

# ---------------------------------------------------------------- what the clients are sent
_SAMPLES = []


def ui_samples():
    """``(samples, jobs, played)`` of ``tests/equivalence_ui_samples.json``: read once, every sample played once."""
    if not _SAMPLES:
        spec, jobs = E._ui_spec(os.path.join(HERE, 'equivalence_ui_samples.json'),
                                os.path.join(HERE, 'equivalence_scenarios.json'))
        played = [quiet(E.play_ui_sample, sample, jobs) for sample in spec]
        _SAMPLES.extend((spec, jobs, played))
    return _SAMPLES


def the_sample(name):
    """``(sample, played)`` of the sample called ``name``."""
    samples, _, played = ui_samples()
    index = [sample['name'] for sample in samples].index(name)
    return samples[index], played[index]


def client_features(played):
    """What a sample shows, read from what it holds alone: the points of its games and the streams of its seats."""
    games, streams = played['games'], played['streams']
    out = set()
    events = [e for game in games for p in game['points'] for e in p['events']]
    events += [e for game in games for e in game['final']['events']]
    names = [e['event'] for e in events]
    for event in ('mega', 'zmove', 'surrender'):
        if event in names:
            out.add(event)
    kinds = [(p['kind'], p['pid']) for game in games for p in game['points']]
    if any(kind == 'in_turn' for kind, _ in kinds):
        out.add('in_turn')
    for i in range(len(kinds) - 1):
        if kinds[i][0] == 'switch' and kinds[i + 1] == ('switch', 1 - kinds[i][1]):
            out.add('both_replacement')
        if kinds[i][0] == 'switch' and kinds[i + 1][0] == 'switch' and kinds[i + 1][1] == kinds[i][1]:
            out.add('replacement_faints')
    for stream in streams:
        first = True
        for i, event in enumerate(stream):
            if event[0] == 'forfeit':
                out.add('forfeit')
            elif event[0] == 'rematch':
                out.add('rematch')
            elif event[0] == 'offline':
                out.add('offline')
                asked = [j for j in range(i) if stream[j][0] == 'msg'][-1]
                if stream[i + 1] == stream[asked]:
                    out.add('asked_again')
                if stream[i - 1][0] == 'sent':
                    out.add('answered_first')
            elif event[0] == 'msg' and event[1]['action_required'] is not None:
                if first:
                    out.add('lead_asked')
                first = False
                if event[1]['action_required'] == 1:
                    out.add('move_asked')
                if event[1]['action_required'] == 3:
                    out.add('end')
    return out


def full_state(stream):
    """The state of the last message of a seat's stream, in full."""
    state = None
    for event in stream:
        if event[0] == 'msg':
            state = E.decode_obs(state, event[1]['state'])
    return state


class WhatTheClientsGet(unittest.TestCase):
    """The session's game as its clients see it: the samples of ``tests/equivalence_ui_samples.json``."""

    def test_every_sample_shows_what_it_is_for(self):
        samples, _, played = ui_samples()
        self.assertEqual([sample['name'] for sample in samples], sorted(UI_SAMPLES))
        for sample, item in zip(samples, played):
            found = client_features(item)
            self.assertTrue(set(sample['shows']) <= found, (sample['name'], sorted(found)))
            self.assertTrue({'lead_asked', 'move_asked'} <= found, sample['name'])
            self.assertEqual(len(item['streams']), 2)

    def test_every_sample_is_the_battle_of_battleenv(self):
        samples, jobs, played = ui_samples()
        for sample, item in zip(samples, played):
            self.assertEqual(len(item['games']), len(sample['games']), sample['name'])
            for game, record, live in zip(sample['games'], item['games'], item['live']):
                job, want = scenario(game['scenario'])
                self.assertEqual(jobs[game['job']], job)
                self.assertEqual(record['final']['outcome'], 'decided')
                if game['give_up'] is None:
                    found = E.compare_game({'points': want['points'], 'final': dict(want['final'], rounds=None)},
                                           dict(live, final=dict(live['final'], rounds=None)))
                    self.assertIsNone(found, (sample['name'], found))
                    self.assertEqual(record['final']['rounds'], want['final']['rounds'])
                    continue
                cut = len(record['points']) - 1               # it gives up: the same battle up to that point
                self.assertEqual((record['points'][-1]['action'], record['final']['outcome'], record['final']['rounds']),
                                 (E.SURRENDER, 'decided', game['give_up'][1]))
                self.assertEqual([p['digest'] for p in record['points'][:cut]], [p['digest'] for p in want['points'][:cut]])

    def test_what_a_client_gets_and_what_it_does(self):
        samples, _, played = ui_samples()
        for sample, item in zip(samples, played):
            for uid, stream in enumerate(item['streams']):
                where = (sample['name'], uid)
                self.assertEqual(stream[0][1]['log'], 'The game between Satoshi and BJK started!', where)
                self.assertTrue(stream[1][1]['log'].startswith("Satoshi's Pokémon: "), where)   # to both seats
                self.assertTrue(stream[2][1]['log'].startswith("BJK's Pokémon: "), where)       # in the same order
                for i, event in enumerate(stream):
                    if event[0] == 'sent':                    # a client answers what it was just asked for
                        self.assertEqual((stream[i - 1][0], stream[i - 1][1]['action_required'] in ASKED.values()),
                                         ('msg', True), (where, i))
                    elif event[0] == 'msg' and event[1]['action_required'] in ASKED.values():
                        after = stream[i + 1][0] if i + 1 < len(stream) else 'nothing'
                        self.assertIn(after, ('sent', 'forfeit', 'offline', 'nothing'), (where, i))
                if stream[-1][0] == 'msg' and stream[-1][1]['action_required'] == 3:
                    lines = [e[1]['log'] for e in stream if e[0] == 'msg' and e[1]['action_required'] is None]
                    k = 0                                     # each game: three opening lines, then its events
                    for game in item['games']:
                        self.assertTrue(lines[k].startswith('The game between '), (where, k))
                        self.assertTrue(lines[k + 1].startswith("Satoshi's Pokémon"), (where, k))
                        self.assertTrue(lines[k + 2].startswith("BJK's Pokémon"), (where, k))
                        texts = [e['text'] for p in game['points'] for e in p['events']]
                        texts += [e['text'] for e in game['final']['events']]
                        self.assertEqual(lines[k + 3:k + 3 + len(texts)], texts, (where, k))
                        k += 3 + len(texts)
                    self.assertEqual(k, len(lines), where)
                    self.assertEqual(full_state(stream)['loser'],
                                     'Satoshi' if item['games'][-1]['final']['winner'] == 1 else 'BJK', where)

    def test_a_seat_that_gives_up(self):
        sample, item = the_sample('surrender')
        seat0, seat1 = item['streams']
        i = seat1.index(['forfeit'])
        self.assertEqual((seat1[i - 1][0], seat1[i - 1][1]['action_required']), ('msg', 1))     # asked for a move
        self.assertEqual(full_state(seat1[:i])['round'], 5)
        self.assertEqual([e[1]['log'] for e in seat1[i + 1:]], ['BJK surrendered!', ''])
        self.assertEqual([e[1]['action_required'] for e in seat1[i + 1:]], [None, 3])
        self.assertEqual([e[1]['log'] for e in seat0[-2:]], ['BJK surrendered!', ''])
        self.assertNotIn(['forfeit'], seat0)
        final = item['games'][0]['final']
        self.assertEqual((final['outcome'], final['winner'], final['rounds'], final['aborted_by']), ('decided', 0, 5, None))
        self.assertEqual([(e['event'], e['actor']['$player'][0]) for e in final['events']], [('surrender', 1)])
        self.assertEqual(full_state(seat1)['loser'], 'BJK')

    def test_the_next_game_and_a_client_that_comes_back(self):
        sample, item = the_sample('rematch')
        self.assertEqual([game['final']['rounds'] for game in item['games']],
                         [scenario(name)[1]['final']['rounds'] for name in ('short_game', 'u_turn')])
        for stream in item['streams']:
            marks = [i for i, e in enumerate(stream) if e[0] == 'rematch']
            self.assertEqual(len(marks), 1)
            self.assertEqual(stream[marks[0] - 1][1]['action_required'], 3)              # the battle before is over
            self.assertEqual(stream[marks[0] + 1][1]['log'], 'The game between Satoshi and BJK started!')
            self.assertEqual([e[1]['action_required'] for e in stream
                              if e[0] == 'msg' and e[1]['action_required'] == 3], [3, 3])
        whole = the_sample('opening_moves_switch')[1]
        for name, before in (('reconnect_asked', 'msg'), ('reconnect_answered', 'sent')):
            seat1 = the_sample(name)[1]['streams'][1]
            self.assertEqual(seat1[-2][0], 'offline', name)
            asked = len(seat1) - 3 if before == 'msg' else len(seat1) - 4
            self.assertEqual((seat1[asked][0], seat1[asked][1]['action_required']), ('msg', 1), name)
            self.assertEqual(seat1[-1], seat1[asked], name)                             # the ask, again
            self.assertEqual(seat1[-3][0], before, name)
            self.assertEqual(seat1[:-2], whole['streams'][1][:len(seat1) - 2], name)     # the same battle up to then
            self.assertEqual(the_sample(name)[1]['streams'][0], whole['streams'][0], name)   # the other side goes on

    def test_a_changed_message_or_point_is_told_by_its_place(self):
        sample, item = the_sample('opening_moves_switch')
        jobs = ui_samples()[1]
        stored = {'games': item['games'], 'streams': item['streams']}
        self.assertEqual(E._ui_verify_task((0, sample, jobs, stored, False)), (0, None))
        i = next(i for i, e in enumerate(stored['streams'][1]) if e[0] == 'msg' and e[1]['log'])
        changed = deep(stored)
        changed['streams'][1][i][1]['log'] += '?'
        found = E._ui_verify_task((0, sample, jobs, changed, False))[1]
        self.assertEqual((found.category, found.path), ('messages', '$.streams[1][%d][1].log' % i))
        j = next(j for j, e in enumerate(stored['streams'][0]) if e[0] == 'sent')
        changed = deep(stored)
        del changed['streams'][0][j]
        found = E._ui_verify_task((0, sample, jobs, changed, False))[1]
        self.assertEqual((found.category, found.path), ('messages', '$.streams[0][%d]' % j))
        k = next(k for k, e in enumerate(stored['streams'][0])
                 if e[0] == 'msg' and isinstance(e[1]['state'], dict) and '$delta' in e[1]['state'])
        changed = deep(stored)
        changed['streams'][0][k][1]['state'] = {'$delta': [[['round'], 99]]}
        found = E._ui_verify_task((0, sample, jobs, changed, False))[1]
        self.assertEqual(found.category, 'messages')                        # a field of that message's state
        self.assertTrue(found.path.startswith('$.streams[0][%d][1].state.' % k), found.path)
        changed = deep(stored)
        changed['games'][0]['points'][3].pop('action')
        found = E._ui_verify_task((0, sample, jobs, changed, False))[1]
        self.assertEqual((found.category, found.path), ('action', '$.games[0].points[3].action'))
        self.assertEqual(E._ui_verify_task((0, sample, jobs, stored, False)), (0, None))      # and back again

    def test_what_a_sample_must_be(self):
        scenarios = os.path.join(HERE, 'equivalence_scenarios.json')
        good = {'format': E.UI_FORMAT, 'samples': {'x': {'games': [{'scenario': 'u_turn'}]}}}
        folder = tempfile.mkdtemp(prefix='pbe-equivalence-ui-')

        def spec(samples, **changes):
            path = os.path.join(folder, 'samples.json')
            with open(path, 'w', encoding='utf-8') as handle:
                json.dump(dict(good, samples=samples, **changes), handle)
            return E._ui_spec(path, scenarios)

        try:
            self.assertEqual([sample['name'] for sample in spec(good['samples'])[0]], ['x'])
            for broken, piece in (
                    ({'x': {'games': []}}, 'no games'),
                    ({'x': {'games': [{'scenario': 'no_such_battle'}]}}, 'not in'),
                    ({'x': {'games': [{'scenario': 'u_turn', 'give_up': [2, 5]}]}}, 'not as [side, round]'),
                    ({'x': {'games': [{'scenario': 'u_turn'}], 'again': {'seat': 1}}}, 'not as {"seat", "after"}'),
                    ({}, 'no samples')):
                with self.assertRaises(E.RecordError) as caught:
                    spec(broken)
                self.assertIn(piece, str(caught.exception), broken)
            with open(os.path.join(folder, 'other.json'), 'w', encoding='utf-8') as handle:
                json.dump(dict(good, format='other'), handle)
            with self.assertRaises(E.RecordError):
                E._ui_spec(os.path.join(folder, 'other.json'), scenarios)
            samples, jobs = spec({'x': {'games': [{'scenario': 'u_turn', 'give_up': [1, 99]}]}})
            with self.assertRaises(E.RecordError) as caught:                           # not asked in that round
                quiet(E.play_ui_sample, samples[0], jobs)
            self.assertIn('not asked for a move in round 99', str(caught.exception))
        finally:
            shutil.rmtree(folder)


if __name__ == '__main__':
    unittest.main()
