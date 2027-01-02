"""Tests of the recorded battles (``ai.neural.record``).

Run from the repository root::

    python -m unittest tests.test_rl_collect -v

They need nothing but the engine itself and numpy.

The central test plays battles with built-in players and replays every one of
them from its record: the same battle must come out, whoever played it.  The
others check how a game can end, that a label that does not fit is caught, and
what a strategy AI thought of its choices against what it was allowed to do.
"""
import contextlib
import copy
import io
import json
import os
import random
import sys
import types
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from ai.neural import DECIDED, IN_TURN, LEAD, REPLACE, TIMEOUT, TURN      # noqa: E402
from ai.neural.env import Aborted, BattleEnv
from ai.neural.record import (action_of_label, load_records, play_quietly, replay_labels, scored_actions,  # noqa
                            trace_from_json, trace_to_json)

PRESETS = (1, 2, 3, 17, 37, 50)             # 37 and 50 carry U-turn and Volt Switch; 17 has a Tough Claws Pokemon
SMART = 2                                  # simulation samples of a strategy AI in the tests: few, to be quick
REPLAYABLE = (DECIDED, TIMEOUT)


def quiet(fn):
    """The engine prints a lot; keep it out of the test output."""

    def wrapped(*args, **kwargs):
        with contextlib.redirect_stdout(io.StringIO()):
            return fn(*args, **kwargs)
    wrapped.__name__ = fn.__name__
    wrapped.__doc__ = fn.__doc__
    return wrapped


def _jobs(seats, n, seed, samples=None):
    """``n`` arena jobs for the pair of ``seats`` on random presets."""
    rng = random.Random(seed)
    return [(seats[0], seats[1], rng.randrange(1 << 30), rng.choice(PRESETS), rng.choice(PRESETS), samples)
            for _ in range(n)]


def _replay(records, visit=lambda env, pid, kind, label: None):
    """Replay every record that can be; the winner, the outcome and the rounds must be the record's."""
    with open(os.devnull, 'w') as sink, contextlib.redirect_stdout(sink):
        for record in records:
            env = replay_labels(record, visit)
            assert (env.winner, env.outcome, env.round) == (record['winner'], record['outcome'], record['rounds'])
            assert trace_to_json(env.trace) == record['trace']
    return len(records)


def _the_same(a, b):
    return (a['winner'], a['outcome'], a['rounds']) == (b['winner'], b['outcome'], b['rounds'])


def _unfinished_like(record):
    """What ``ai.league`` reports for a game its worker never finished."""
    return {'sides': record['sides'], 'winner': None, 'reason': 'crash: its worker died (exit code 1)',
            'rounds': 0, 'think': [0.0, 0.0], 'calls': [0, 0], 'errors': [0, 0], 'log': '', 'trace': [],
            'seed': 0, 'teams': record['teams'], 'stats': [0] * 10, 'aborted_by': None, 'crashed_pid': None,
            'names': ['', '']}


class Records(unittest.TestCase):

    @quiet
    def test_a_recorded_game_replays_whichever_players_played_it(self):
        # RandomPlayer draws from `random` while the engine waits for a switch inside a turn:
        # the replay, where nobody draws, must still be the same battle.
        forced = replayed = 0
        for k, pair in enumerate((('RandomPlayer', 'RandomPlayer'), ('AlphaPlayer', 'RandomPlayer'),
                                  ('RandomPlayer', 'AlphaPlayer'))):
            records = []
            for job in _jobs(pair, 6, 100 + k):
                record = play_quietly(job)
                self.assertEqual(record['illegal'], 0)
                self.assertEqual(record['sides'], list(pair))
                self.assertEqual(len(record['labels'][0]) + len(record['labels'][1]), sum(record['calls']))
                json.dumps(record)                                   # plain data: it can be saved and sent
                records.append(record)
            kept = [r for r in records if r['outcome'] in REPLAYABLE]
            self.assertGreaterEqual(len(kept), 4, [r['outcome'] for r in records])
            kinds = []
            self.assertEqual(_replay(kept, lambda env, pid, kind, label: kinds.append(kind)), len(kept))
            forced += kinds.count(IN_TURN)
            replayed += len(kept)
        self.assertEqual(replayed, 18)
        self.assertGreater(forced, 0, 'no switch was forced inside a turn in 18 battles')

    def test_the_trace_as_data(self):
        trace = [(LEAD, {0: 12, 1: 13}), (TURN, {0: 1, 1: 15}), (IN_TURN, 0, 14), (REPLACE, {1: 16}),
                 (TURN, {0: 0})]
        data = [[0, 12, 13], [1, 1, 15], [3, 0, 14], [2, -1, 16], [1, 0, -1]]
        self.assertEqual(trace_to_json(trace), data)
        self.assertEqual(trace_from_json(data), trace)

    @quiet
    def test_a_label_that_does_not_fit_the_trace_is_caught(self):
        record = play_quietly(_jobs(('RandomPlayer', 'RandomPlayer'), 1, 5)[0])
        self.assertEqual(_replay([record]), 1)
        broken = []

        def alter(change):
            other = copy.deepcopy(record)
            change(other)
            broken.append(other)
        alter(lambda r: r['labels'][0].pop())                           # a decision missing
        alter(lambda r: r['labels'][1].append([1, 0, None, None]))     # one too many
        alter(lambda r: r['labels'][0][1].__setitem__(1, r['labels'][0][1][1] ^ 1))   # another action
        alter(lambda r: r['labels'][1][0].__setitem__(0, 3))            # another kind of decision
        alter(lambda r: r['labels'][0].reverse())                       # another order
        self.assertEqual(len(broken), 5)
        for other in broken:
            with open(os.devnull, 'w') as sink, contextlib.redirect_stdout(sink):
                with self.assertRaises(ValueError):
                    replay_labels(other, lambda env, pid, kind, label: None)

    @quiet
    def test_saved_line_by_line_and_loaded_again(self):
        import tempfile
        from ai.league import save_result
        records = [play_quietly(job) for job in _jobs(('SmartPlayer', 'RandomPlayer'), 2, 5, SMART)]
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'games.jsonl')
            with open(path, 'w', encoding='utf-8') as handle:
                for index, record in enumerate(records):
                    save_result(handle, index, record)
                handle.write('{"cut short')                           # a line cut short is left out
            self.assertEqual(load_records(path), records)
            self.assertEqual(load_records(path, path), records + records)
            # the games of a file come back by their number, whatever order they finished in
            with open(path, 'w', encoding='utf-8') as handle:
                for index in (1, 0):
                    save_result(handle, index, records[index])
            self.assertEqual(load_records(path), records)
            # a record of an older form (no expected value with the scores) is brought up to date
            old = copy.deepcopy(records[0])
            for side in old['labels']:
                for label in side:
                    label[3] = None
            shorter = dict(old, labels=[[label[:3] for label in side] for side in old['labels']])
            with open(path, 'w', encoding='utf-8') as handle:
                save_result(handle, 0, shorter)
            self.assertEqual(load_records(path), [old])

    def test_nothing_but_the_record_is_kept_while_a_file_is_read(self):
        # While a file is read nothing is kept for a line but its record: the number of the line is a C integer.  A
        # Python object held for every line (that number as an int, a tuple of it and the record) leaves, once it is let
        # go of, a free slot a line among the records, and a small object made while the records are held -- one a game,
        # as a training makes them when it opens a replay store -- takes one of those slots and keeps the allocator from
        # giving back the megabyte it lies in: with the 204,700 games of a big file, 19.7 GB of them then stayed after
        # they were let go of; with no slot left, 0.57 GB (2026-12-10).  Counted here (sys.getallocatedblocks; the
        # garbage collector is off, so that nothing is freed between two counts): what load_records holds when it has
        # read the last line of a file and has let go of by the time it returns.  With the loader as it was until then
        # that is a tuple and an int for every line, about 14,000 blocks for these 8,000; now 17, be the file 8,000 or
        # 40,000 lines.  Where new objects land in the heap is not asked: that depends on what a process did before,
        # and looked at that way this test failed in the whole suite.
        import gc
        import sys
        import tempfile
        from ai.neural import record as record_module
        if not hasattr(sys, 'getallocatedblocks'):
            self.skipTest('sys.getallocatedblocks is not there in this interpreter')
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'games.jsonl')
            with open(path, 'w', encoding='utf-8') as handle:
                for index in range(8000):
                    handle.write('[%d, {"outcome": "decided", "numbers": [%s]}]\n' % (
                        index, ','.join(str(7919 * index + step) for step in range(300))))
            at, real_open = [], open

            class Counted(object):
                """The file of the test, counting the blocks allocated when its last line has been read."""

                def __init__(self, inner):
                    self.inner = inner

                def __iter__(self):
                    return self

                def __next__(self):
                    try:
                        return next(self.inner)
                    except StopIteration:
                        at.append(sys.getallocatedblocks())
                        raise

                def __enter__(self):
                    return self

                def __exit__(self, *exc):
                    return self.inner.__exit__(*exc)

            def counting_open(file, *args, **kwargs):
                handle = real_open(file, *args, **kwargs)
                return Counted(handle) if str(file) == path else handle

            gc.collect()
            on = gc.isenabled()
            gc.disable()
            record_module.open = counting_open       # the module has no open of its own: this one stands in for the built-in
            try:
                before = sys.getallocatedblocks()
                read = record_module.load_records(path)
            finally:
                del record_module.open
                if on:
                    gc.enable()
            after = sys.getallocatedblocks()
        self.assertEqual((len(at), len(read), len(read[7]['numbers']), read[7]['numbers'][0]), (1, 8000, 300, 7919 * 7))
        self.assertGreater(after - before, 300000)   # the records are counted: 400,022 blocks
        self.assertLess(at[0] - after, 1000, 'the reading still held %d blocks at the last line of the file that it let go of by the time '
                         'it returned: something a line among the records' % (at[0] - after))

    @quiet
    def test_the_summary_of_a_batch_of_games(self):
        # ``ai/neural/collect.py`` ends every run with this; it reads every field of a record.
        from ai.neural.collect import labels_line_up, make_jobs, summarize
        records = [r for r in (play_quietly(job) for job in _jobs(('SmartPlayer', 'RandomPlayer'), 3, 9, SMART))]
        kept = [r for r in records if r['outcome'] in REPLAYABLE]
        self.assertTrue(kept)
        self.assertTrue(all(labels_line_up(r) for r in kept))
        self.assertFalse(labels_line_up(dict(kept[0], trace=kept[0]['trace'][:-1])))   # a decision went missing
        text = summarize(kept + [_unfinished_like(kept[0])], 1.5)
        self.assertIn('Games: %d' % (len(kept) + 1), text)
        self.assertIn('SmartPlayer', text)
        self.assertIn('scored decisions', text)
        self.assertIn('games/s', text)
        jobs = make_jobs(('RandomPlayer', 'RandomPlayer'), 5, [1, 2], 3, None, mirror=True)
        self.assertEqual(len(jobs), 10)
        first, second = jobs[0], jobs[1]
        self.assertEqual(second, (first[1], first[0], first[2], first[4], first[3], first[5]))   # seats swapped

    @quiet
    def test_how_a_game_can_end(self):
        # A game that was decided or timed out can be replayed.  An exception inside the engine
        # ends it as a crash, with the last line of the traceback: recorded, not raised.
        records = [play_quietly(job) for job in _jobs(('RandomPlayer', 'RandomPlayer'), 12, 11)]
        for record in records:
            self.assertEqual(record['illegal'], 0)
            self.assertEqual(record['error'] is not None, record['outcome'] == 'crash')
            self.assertEqual(record['winner'] is None, record['outcome'] != DECIDED)
        kept = [r for r in records if r['outcome'] in REPLAYABLE]
        self.assertGreaterEqual(len(kept), 8, [r['outcome'] for r in records])
        _replay(kept)

    @quiet
    def test_the_same_game_twice_is_the_same_record(self):
        first = play_quietly(_jobs(('SmartPlayer', 'AlphaPlayer'), 1, 3, SMART)[0])
        again = play_quietly(_jobs(('SmartPlayer', 'AlphaPlayer'), 1, 3, SMART)[0])
        self.assertTrue(_the_same(first, again))
        self.assertEqual(first['trace'], again['trace'])


class WhatTheAiThought(unittest.TestCase):

    def _player(self):
        names = ['Garchomp', 'Tyranitar', 'Garchomp', 'Rotom-Wash', 'Heatran', 'Tapu Lele']
        moves = [{'name': 'Earthquake'}, {'name': 'Mega Punch'}, {'name': 'Hidden Power [Fire]'}]
        return types.SimpleNamespace(
            pivot=1, alive=[1, 1, 1, 0, 1, 1],
            pkms=[types.SimpleNamespace(name=name) for name in names],
            move_infos=moves)

    def test_the_label_of_an_option_names_an_action(self):
        player = self._player()
        player.get_pivot = lambda: player
        label = lambda text: action_of_label(text, player)
        self.assertEqual(label('Earthquake'), 0)                    # a move
        self.assertEqual(label('Mega Earthquake'), 4)               # the same, with a Mega Evolution
        self.assertEqual(label('Z Earthquake'), 8)                  # ... as a Z move
        self.assertEqual(label('Mega Punch'), 1)                    # a move that is called 'Mega ...' itself
        self.assertEqual(label('Z Mega Punch'), 9)
        self.assertEqual(label('Hidden Power [Fire]'), 2)
        self.assertEqual(label('switch Heatran'), 16)               # the fifth slot
        self.assertIsNone(label('switch Tyranitar'))                # the one on the field
        self.assertIsNone(label('switch Rotom-Wash'))               # it fainted
        self.assertIsNone(label('switch Mewtwo'))
        self.assertIsNone(label('pass'))
        # two Pokemon of one name: the switches are handed out in the order of the options
        self.assertEqual((label('switch Garchomp'), action_of_label('switch Garchomp', player, [12])), (12, 14))

    def test_an_old_report_is_told_from_a_new_one(self):
        player = self._player()
        player.get_pivot = lambda: player
        self.assertIsNone(scored_actions(None, player))
        report = {'options': [(9.5, 'Earthquake'), (2.0, 'switch Garchomp'), (2.0, 'switch Garchomp'),
                              (-1.0, 'pass')]}
        self.assertEqual(scored_actions(report, player), [(0, 9.5), (12, 2.0), (14, 2.0)])
        self.assertIsNone(scored_actions(report, player))           # the same object: the AI did not choose again
        later = {'options': [(1.0, 'Z Earthquake')]}
        self.assertEqual(scored_actions(later, player), [(8, 1.0)])
        self.assertEqual(scored_actions({'options': [(3, 'x'), (1, 'nonsense')]}, player), None)   # nothing in it

    @quiet
    def test_what_a_strategy_ai_thought_fits_what_it_was_allowed_to_do(self):
        records = [r for r in (play_quietly(job) for job in _jobs(('SmartPlayer', 'RandomPlayer'), 3, 7, SMART))
                   if r['outcome'] in REPLAYABLE]
        self.assertEqual(len(records), 3)
        scored = [0, 0]                                              # seen while replaying, in the records

        def visit(env, pid, kind, label):
            if pid != 0 or label[2] is None:                         # only the strategy AI tells, when it chose
                return
            scored[0] += 1
            self.assertIsInstance(label[3], float)
            mask = env.action_mask(pid)
            options = label[2]
            ids = [aid for aid, _ in options]
            self.assertEqual(len(set(ids)), len(ids), options)        # every candidate once
            self.assertTrue(all(mask[aid] for aid in ids), (options, mask.astype(int)))   # and each was legal
            self.assertIn(label[1], ids)                              # what it did was one of them
            scores = [score for _, score in options]
            self.assertEqual(scores, sorted(scores, reverse=True))    # best first
        self.assertEqual(_replay(records, visit), 3)
        self.assertGreater(scored[0], 20)
        turns = scored[1]
        for record in records:
            for kind, action, options, value in record['labels'][1]:
                self.assertEqual((options, value), (None, None))    # RandomPlayer tells nothing
            for kind, action, options, value in record['labels'][0]:
                turns += kind == 1
                scored[1] += options is not None
                self.assertEqual(value is not None, options is not None)
                if kind != 1:                                        # a lead, a replacement, a forced switch
                    self.assertEqual((options, value), (None, None))
        self.assertGreater(scored[1], turns * 0.5)                   # most of its turns it scored
        # the score it gave the action it took is what it expected of it
        values = [value for record in records for kind, action, options, value in record['labels'][0]
                   if value is not None and options and action in dict(options)]
        self.assertEqual(len(values), sum(1 for record in records for kind, action, options, _ in
                                          record['labels'][0] if options and action in dict(options)))
        self.assertTrue(values, 'no decision with options')
        self.assertTrue(all(isinstance(v, float) and v == v for v in values), values[:5])     # numbers, never NaN
        self.assertLess(max(abs(v) for v in values), 100, values[:5])     # a fraction of a Pokemon or two


class AbortedGameLabelsLineUp(unittest.TestCase):
    """Pending issue 80: an aborted game's rejected or unexecuted decision never reaches
    ``trace``, so ``labels`` must not record it either -- ``labels_line_up`` stays True and
    ``summarize`` does not report false label/trace mismatches."""

    def test_aborted_during_turn_ask_and_during_step_keep_labels_aligned(self):
        from ai.neural import record as rec_mod
        from ai.neural.collect import labels_line_up, summarize
        from engine.ids import ActionType

        # Path 1: seat 0 answers lead, seat 1 returns invalid action -> Aborted(1) inside ask
        orig_builtin = rec_mod.builtin_action

        def bad_on_seat1_lead(env, player):
            if env.kind == 'lead' and player.pid == 1:
                raise rec_mod.Aborted(1)
            return orig_builtin(env, player)

        with mock.patch.object(rec_mod, 'builtin_action', bad_on_seat1_lead):
            r1 = play_quietly(('RandomPlayer', 'RandomPlayer', 11, 1, 2, None))
        self.assertEqual((r1['outcome'], r1['aborted_by']), ('aborted', 1))
        self.assertTrue(labels_line_up(r1), (r1['trace'], r1['labels']))
        self.assertNotIn('do not line up', summarize([r1], 0.1))

        # Path 2: both seats pass ask, seat 1 hands in an unmasked action refused by Battle.step
        def bad_on_turn_step(env, player):
            if env.kind == 'turn' and player.pid == 1:
                pivot = player.get_pivot()
                return {'type': ActionType.Common, 'item': pivot.move_infos[0]}   # valid dict shape
            return orig_builtin(env, player)

        orig_prepare = BattleEnv._prepare

        def reject_seat1_turn(self, pid, action):
            if self.kind == 'turn' and pid == 1:
                self._refused(pid)                                  # Battle.step refuses -> Aborted(1)
            return orig_prepare(self, pid, action)

        with mock.patch.object(rec_mod, 'builtin_action', bad_on_turn_step), \
                mock.patch.object(BattleEnv, '_prepare', reject_seat1_turn):
            r2 = play_quietly(('RandomPlayer', 'RandomPlayer', 12, 1, 2, None))
        self.assertEqual((r2['outcome'], r2['aborted_by']), ('aborted', 1))
        self.assertTrue(labels_line_up(r2), (r2['trace'], r2['labels']))
        self.assertEqual(len(r2['labels'][0]), len(r2['labels'][1]))
        self.assertNotIn('do not line up', summarize([r2], 0.1))

        # Path 3: mid-turn forced switch aborts AFTER the turn actions already entered trace
        roar_team = '\n\n'.join([
            'Garchomp @ Leftovers\nAbility: Rough Skin\nEVs: 252 Atk\nJolly Nature\n'
            '- U-turn\n- Earthquake\n- Protect\n- Rest'
        ] * 6)
        fodder_team = '\n\n'.join([
            'Magikarp @ Leftovers\nAbility: Swift Swim\nEVs: 252 HP\nAdamant Nature\n'
            '- Splash\n- Tackle\n- Flail\n- Bubble'
        ] * 6)
        orig_in_turn = rec_mod.builtin_in_turn

        def uturn_on_turn1(env, player):
            if env.kind == 'turn' and player.pid == 0:
                return {'type': ActionType.Common, 'item': player.get_pivot().move_infos[0]}   # U-turn
            return orig_builtin(env, player)

        # Path 3: builtin_in_turn returns None (built-in abort) AFTER turn 1 actions already entered trace
        with mock.patch.object(rec_mod, 'builtin_action', uturn_on_turn1), \
                mock.patch.object(rec_mod, 'builtin_in_turn', lambda env, pid: None):
            r3 = play_quietly(('RandomPlayer', 'RandomPlayer', 12, roar_team, fodder_team, None))
        self.assertEqual((r3['outcome'], r3['aborted_by']), ('aborted', 0))
        self.assertTrue(labels_line_up(r3), (r3['trace'], r3['labels']))
        # Turn 1's actions DID enter trace and labels, while the refused in_turn switch entered neither
        self.assertTrue(any(code == 1 for code, _, _ in r3['trace']))
        self.assertTrue(any(kind == 1 for kind, _, _, _ in r3['labels'][0]))


if __name__ == '__main__':
    unittest.main()
