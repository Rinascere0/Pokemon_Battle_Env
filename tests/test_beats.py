# -*- coding: utf-8 -*-
"""The beats a seat that animates the battle takes: the events of the battle gathered into what is played
as one (``ui/beats.py``).

Run from the repository root::

    python -m unittest tests.test_beats -v

What they guard:

* every line the log makes of an event is in the beats, once, in the order it was told -- in whole games
  played by the arena's engine, with the director fed as the log takes each event (``WholeGames``);
* where a line goes: said before a move lands, as it lands, or after it; the HP that is lost with a line;
  a Pokémon coming out, going back, fainting; a move told after "evolved" or "Z-Power" in the same beat
  (``WhereTheLinesGo``);
* what a seat is sent: its own side and the other one, the clip the catalog has for a move as that seat
  sees it, a Pokémon that came out being the seat's pivot by then (``WhatASeatIsSent``);
* how long a beat takes a client to play (``HowLongItTakes``);
* the log and the game in beat mode: what is kept is sent as a beat, a seat that stops watching gets what was
  kept, and the seats are never asked before what was told is sent; the log waits for no seat -- a beat is sent
  and the thread of the battle goes back at once (stage 4, batch 4j: the pace is the seat's own,
  ``tests/test_play.py``) (``TheLogInBeats``).
"""
import contextlib
import io
import json
import os
import random
import sys
import threading
import time
import unittest
import warnings
from unittest.mock import patch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from engine.events import EventMon, EventSeat                                     # noqa: E402

from engine.ids import logType
from net.ids import Signal

from ui import beats                                                            # noqa: E402
from session.log import _Beats # noqa: E402
from session.log import BattleLog # noqa: E402

A, B = EventSeat(0, 'Alice'), EventSeat(1, 'Bob')
GAR = EventMon(A, 2, 'Garchomp')            # Alice's third Pokémon
AGE = EventMon(A, 4, 'Aegislash')           # Alice's fifth
TAL = EventMon(B, 0, 'Talonflame')          # Bob's first
ROT = EventMon(B, 3, 'Rotom-Wash')          # Bob's fourth
TEXT = BattleLog(None)                      # only its translate: the line the log makes of an event


def told(event, actor=None, target=None, val=0, kind=logType.common, text=None):
    """An event as ``BattleLog.add`` keeps it, with the line the log makes of it."""
    record = {'actor': actor, 'event': event, 'target': target, 'val': val, 'logType': kind}
    return record, TEXT.translate(record) if text is None else text


CLIPS = {
    'moves': {'earthquake': {'move': 'move:earthquake'},
              'icebeam': {'move': 'move:icebeam', 'opp': 'oppmove:icebeam'},
              'protect': {'move': 'move:protect'}},
    'clips': {'move:earthquake': {'n': 55}, 'move:icebeam': {'n': 28}, 'oppmove:icebeam': {'n': 28},
              'move:protect': {'n': 21}, 'common:statup': {'n': 10}, 'common:healthup': {'n': 12}},
}


def play(events, pivots=None, clips=None):
    """Feed ``events`` to a director as they are told (``pivots``: ``{seat: place on the field}`` at the
    time each is told, a function of the seat); the beats, the last one flushed."""
    state = {'pivots': {0: 2, 1: 0}}
    on_field = lambda seat: state['pivots'].get(seat, -1)                          # noqa: E731
    director = beats.Director(CLIPS if clips is None else clips, on_field, latency=0.2)
    out = []
    for item in events:
        if len(item) == 3:                 # an event, its line, and who is on the field from now on
            record, text, pivots = item
            state['pivots'] = dict(pivots)
        else:
            record, text = item
        ended = director.feed(record, text)
        if ended is not None:
            out.append(ended)
    out.append(director.flush())
    return [beat for beat in out if beat is not None]


def lines(part):
    """The lines of a step's start, hit and end, and of a part of lines."""
    if 'lines' in part:
        return [it[1] for it in part['lines'] if it[0] == beats.LOG]
    return {when: [it[1] for it in part[when] if it[0] == beats.LOG] for when in ('start', 'hit', 'end')}


def hp_of(part):
    """The HP a step tells of, with where it is told."""
    return {when: [it for it in part[when] if it[0] == beats.HP] for when in ('start', 'hit', 'end')}


class WhereTheLinesGo(unittest.TestCase):
    """What is told goes where it belongs in the beat."""

    def test_a_move_is_one_step_and_the_damage_is_said_as_it_lands(self):
        beats_made = play([
            told('use', GAR, val='Earthquake'), told('lost', TAL, val=72.5), told('effect'),
            told('ct'), told('faint', TAL), told('round', val=3),
        ])
        self.assertEqual([beat['kind'] for beat in beats_made], ['move', 'text'])
        move, faint, round_ = beats_made[0]['parts'] + beats_made[1]['parts']
        self.assertEqual((move['kind'], move['move'], move['user'], move['target']), ('move', 'earthquake', (0, 2), (1, 0)))
        self.assertEqual(lines(move), {'start': ["Alice 's Garchomp used Earthquake!"], 'hit': [
            "(Bob 's Talonflame lost 72.5% of it's health!)", "It's super effective!", 'A critical hit!'], 'end': []})
        self.assertEqual(hp_of(beats_made[0]['parts'][0]), {
            'start': [], 'hit': [[beats.HP, 1, 0, -72.5]], 'end': []})
        self.assertEqual((faint['clip'], faint['kind'], faint['user'], lines(faint)['start']),
                         (beats.FAINT, 'faint', (1, 0), ["Bob 's Talonflame fainted!"]))
        self.assertEqual(lines(round_), ['\nRound 3'])

    def test_what_is_said_of_the_user_before_and_after_the_move(self):
        """Before anything lands a line of the user is said at the start of the move; after it has landed
        everything that is not said of the hit is said at the end -- and in the order it was told."""
        move, recoil, after = play([told('use', TAL, val='Brave Bird'), told('change_type', TAL, val='Flying'),
                                    told('lost', GAR, val=40.0), told('recoil', TAL), told('lost', TAL, val=12.5),
                                    told('round', val=2)])[0]['parts']
        self.assertEqual(lines(move), {
            'start': ["Bob 's Talonflame used Brave Bird!", "Bob 's Talonflame 's type changed to Flying!"],
            'hit': ["(Alice 's Garchomp lost 40.0% of it's health!)"], 'end': []})
        self.assertEqual(hp_of(move)['hit'], [[beats.HP, 0, 2, -40.0]])
        # the recoil is a step of its own on the user (its line starts it); the HP it loses is told right after
        self.assertEqual((recoil['clip'], recoil['user'], lines(recoil)),
                         ('common:healthdown', (1, 0), {'start': ["Bob 's Talonflame was hurt by the recoil!"],
                                                        'hit': [], 'end': []}))
        self.assertEqual(after['lines'], [[beats.LOG, "(Bob 's Talonflame lost 12.5% of it's health!)"],
                                          [beats.HP, 1, 0, -12.5]])

    def test_what_is_said_of_the_user_after_the_move_is_said_at_its_end(self):
        """A line of the user after anything landed is said at the end of the move, in the order told; what
        starts a step of its own (the item knocked off) is said as that step starts, after the move."""
        beat = play([told('use', GAR, val='Earthquake'), told('lost', TAL, val=30.0), told('ct'),
                     told('knockoff', GAR, target=TAL, val='Leftovers'), told('obtain', GAR, val='Leftovers'),
                     told('round', val=2)])[0]
        self.assertEqual(beat['kind'], 'move')
        self.assertEqual([(part.get('clip'), part.get('user')) for part in beat['parts']],
                         [(None, (0, 2)), ('common:useitem', (0, 2)), (None, None)])
        self.assertEqual(lines(beat['parts'][0]), {
            'start': ["Alice 's Garchomp used Earthquake!"],
            'hit': ["(Bob 's Talonflame lost 30.0% of it's health!)", 'A critical hit!'],
            'end': []})
        self.assertEqual(lines(beat['parts'][1]), {'start': ["Alice 's Garchomp knocked off Bob 's Talonflame's Leftovers!"],
                                                   'hit': [], 'end': []})
        self.assertEqual(lines(beat['parts'][2]), ["Alice 's Garchomp obtained Leftovers!"])

    def test_a_miss_and_a_failure_are_said_as_the_move_lands_and_at_its_end(self):
        missed = play([told('use', GAR, val='Earthquake'), told('avoid', TAL), told('round', val=4)])[0]['parts'][0]
        self.assertEqual(lines(missed)['hit'], ["Bob 's Talonflame avoided the attack!"])
        failed = play([told('use', AGE, val='Toxic Spikes'), told('fail'), told('round', val=4)])[0]['parts'][0]
        self.assertEqual((lines(failed)['hit'], lines(failed)['end']), ([], ['But it failed!']))

    def test_healing_is_told_as_a_gain(self):
        beat = play([told('heal', GAR, val=50.0)])[0]
        self.assertEqual(hp_of(beat['parts'][0])['start'], [[beats.HP, 0, 2, 50.0]])

    def test_evolved_and_z_power_are_the_start_of_the_move(self):
        for opener in ('mega', 'zmove'):
            beats_made = play([told(opener, GAR, val='Garchomp-Mega'), told('use', GAR, val='Earthquake'),
                               told('round', val=5)])
            self.assertEqual(len(beats_made), 2, opener)
            parts = beats_made[0]['parts']
            self.assertEqual([part['kind'] for part in parts], ['other', 'move'])
            self.assertEqual((parts[0]['clip'], lines(parts[0])['start'], parts[1]['move']),
                             ('common:megaevolution' if opener == 'mega' else 'common:zpower',
                              lines(parts[0])['start'], 'earthquake'))
            self.assertTrue(lines(parts[0])['start'][0].strip())

    def test_a_move_told_after_a_move_is_a_beat_of_its_own(self):
        """Sleep Talk tells of two moves: each is played as one."""
        beats_made = play([told('use', GAR, val='Sleep Talk'), told('use', GAR, val='Earthquake'),
                           told('lost', TAL, val=10.0), told('round', val=6)])
        self.assertEqual([(beat['kind'], [part.get('move') for part in beat['parts']]) for beat in beats_made],
                         [('move', ['sleeptalk']), ('move', ['earthquake']), ('text', [None])])

    def test_what_follows_a_move_within_the_beat(self):
        """A status, a stat up, healing and damage of end of turn are steps after the move, on the Pokémon
        they are told of; what is told of nobody follows as lines."""
        beat = play([told('use', TAL, val='Scald'), told('lost', GAR, val=20.0), told('status', GAR, val='burned'),
                     told('switch', A, val='Aegislash'), told('round', val=7)])
        self.assertEqual([b['kind'] for b in beat], ['move', 'sendout', 'text'])
        parts = beat[0]['parts']
        self.assertEqual([(part['clip'], part['user']) for part in parts],
                         [(None, (1, 0)), ('common:burn', (0, 2))])
        self.assertEqual(lines(parts[1])['start'], ["Alice 's Garchomp was burned!"])
        end_of_turn = play([told('round', val=8), told('+psn', AGE), told('leftovers', GAR), told('heal', GAR, val=6.25),
                            told('+1', GAR, val='Attack'), told('+Sandstorm', TAL), told('sunnyday'),
                            told('confusion', TAL), told('protect', ROT)])
        self.assertEqual(len(end_of_turn), 1)
        steps = [part for part in end_of_turn[0]['parts'] if 'clip' in part]
        self.assertEqual([(part['clip'], part['user']) for part in steps], [     # the healing is one step
            ('common:poison', (0, 4)), ('common:healthup', (0, 2)), ('common:statup', (0, 2)),
            ('common:healthdown', (1, 0)), ('common:sun', None), ('common:confusion', (1, 0)),
            ('common:protect', (1, 3))])
        self.assertEqual(lines(end_of_turn[0]['parts'][2]), {"start": ["Alice 's Garchomp restored HP with Leftovers."],
                                                           'hit': [], 'end': ["(Alice 's Garchomp was healed 6.25% of it's health!)"]})
        self.assertEqual(hp_of(end_of_turn[0]['parts'][2])['end'], [[beats.HP, 0, 2, 6.25]])

    def test_the_terrain_and_what_is_told_of_a_pokemon_as_the_battle_goes(self):
        """The terrain, as the weather, is a step the battle tells of nobody: played on the field as a
        whole.  What holds a Pokémon, the kinds of protection and the items are steps on the Pokémon told
        of, each with the clip the assets have for it: after the move it came with, or as the turn ends."""
        field = play([told('round', val=6), told('grassyterrain'), told('+grassyterrain', GAR), told('-grassyterrain'),
                      told('psychicterrain'), told('sunnyday')])
        self.assertEqual([(part.get('clip'), part.get('user')) for part in field[0]['parts']], [
            (None, None),                                    # the line of the round
            ('common:grassyterrain', None),                  # the terrain sets in
            ('common:healthup', (0, 2)),                     # what it does to a Pokémon: told of it
            (None, None),                                    # and what is told of nobody: a line
            ('common:psychicterrain', None), ('common:sun', None)])
        self.assertEqual(lines(field[0]['parts'][1])['start'], [told('grassyterrain')[1]])
        self.assertEqual(lines(field[0]['parts'][2])['start'], [told('+grassyterrain', GAR)[1]])
        self.assertEqual(lines(field[0]['parts'][3]), [told('-grassyterrain')[1]])
        self.assertEqual(lines(field[0]['parts'][4])['start'], [told('psychicterrain')[1]])
        # told of nobody for a seat too
        for viewer in (0, 1):
            sent = beats.for_seat(field[0], viewer, CLIPS, lambda seat: 2)['parts']
            self.assertEqual([(part.get('clip'), part.get('user')) for part in sent[1:3]],
                             [('common:grassyterrain', None), ('common:healthup', ['my' if viewer == 0 else 'foe', 2])])
        # after the move: the seed the move left, the protection the other one had
        beat = play([told('use', TAL, val='Giga Drain'), told('lost', GAR, val=10.0), told('+leechseed', GAR),
                     told('round', val=7)])[0]
        self.assertEqual([(part['clip'], part['user']) for part in beat['parts']],
                         [(None, (1, 0)), ('common:leechseed', (0, 2))])
        self.assertEqual(lines(beat['parts'][1])['start'], [told('+leechseed', GAR)[1]])
        beat = play([told('use', GAR, val='Earthquake'), told('+protect', TAL), told('round', val=8)])[0]
        self.assertEqual([(part['clip'], part['user']) for part in beat['parts']],
                         [(None, (0, 2)), ('common:protect', (1, 0))])
        self.assertEqual(lines(beat['parts'][0])['end'], [])            # said as its own step starts
        # as the turn ends: on the Pokémon each is told of, each with its clip
        end = play([told('round', val=9), told('toxicorb', GAR), told('+partiallytrapped', TAL, val='Fire Spin'),
                    told('knockoff', GAR, target=TAL, val='Leftovers'), told('flameorb', TAL), told('recoil', GAR)])
        self.assertEqual([(part.get('clip'), part.get('user')) for part in end[0]['parts']], [
            (None, None), ('common:toxic', (0, 2)), ('common:bind', (1, 0)), ('common:useitem', (0, 2)),
            ('common:burn', (1, 0)), ('common:healthdown', (0, 2))])

    def test_a_pokemon_coming_out_and_one_going_back(self):
        """Coming out is played on the seat's pivot once the switch is made; going back on the one that
        was on the field as it was told."""
        beats_made = play([
            told('switch', A, val='Garchomp'), told('switch', B, val='Talonflame'), told('round', val=1),
            told('withdraw', A, val='Garchomp', text="Alice withdrew Garchomp!"),
            (told('switch', A, val='Aegislash')[0], "Alice sent out Aegislash!", {0: 4, 1: 0}),
            told('stealthrock', A, val=0), told('+spikes', AGE, val=12.5), told('use', TAL, val='Brave Bird'),
        ])
        self.assertEqual([beat['kind'] for beat in beats_made], ['sendout', 'sendout', 'text', 'sendout', 'move'])
        self.assertEqual([(beat['parts'][0]['clip'], beat['parts'][0]['user']) for beat in beats_made[:2]],
                         [(beats.SENDOUT, (0, None)), (beats.SENDOUT, (1, None))])
        sent = beats.for_seat(beats_made[0], 1, CLIPS, lambda seat: 2)['parts'][0]
        self.assertEqual((sent['clip'], sent['user']), (beats.SENDOUT, ['foe', 2]))
        back, out = beats_made[3]['parts'][0], beats_made[3]['parts'][1]
        self.assertEqual((back['clip'], back['user'], back['kind']), (beats.WITHDRAW, (0, 2), 'withdraw'))
        self.assertEqual((out['clip'], out['kind'], lines(out)['start']), (beats.SENDOUT, 'sendout', ["Alice sent out Aegislash!"]))
        # the seat's pivot by the time the beat is sent
        self.assertEqual(beats.for_seat(beats_made[3], 0, CLIPS, lambda seat: 4)['parts'][1]['user'], ['my', 4])
        self.assertEqual([it for it in beats_made[3]['parts'][-1]['lines']], [
            [beats.LOG, 'Pointed stone floated on Alice \'s field.'], [beats.LOG, "Alice 's Aegislash was hurt by Spikes!"]])

    def test_the_loss_ends_the_beat_it_is_told_in(self):
        beats_made = play([told('use', GAR, val='Earthquake'), told('lost', TAL, val=100.0), told('faint', TAL),
                           told('lose', B)])
        self.assertEqual(len(beats_made), 1)
        self.assertEqual(beats.text_of(beats_made[0]).split('\n')[-2:], ["Bob 's Talonflame fainted!", 'Bob lost!'])

    def test_lines_told_before_anything_is_a_beat_of_their_own(self):
        beat = play([told('sunnyday')])[0]
        self.assertEqual((beat['kind'], beat['parts'][0]['clip'], lines(beat['parts'][0])['start']),
                         ('text', 'common:sun', ['The sunlight turned harsh!']))


class WhatASeatIsSent(unittest.TestCase):

    def test_the_sides_and_the_clip_as_each_seat_sees_them(self):
        beats_made = play([told('use', TAL, val='Ice Beam'), told('lost', GAR, val=30.0),
                           told('use', GAR, val='Ice Beam'), told('avoid', TAL),
                           told('use', GAR, val='Double-Edge'), told('round', val=2)])
        self.assertEqual([beat['kind'] for beat in beats_made], ['move', 'move', 'move', 'text'])
        field = lambda seat: 0 if seat == 1 else 2                                  # noqa: E731
        alice = [beats.for_seat(beat, 0, CLIPS, field)['parts'][0] for beat in beats_made[:3]]
        self.assertEqual(beats.for_seat(beats_made[0], 0, CLIPS, field)['v'], 1)
        first, second, third = alice
        # Bob's Ice Beam, as Alice sees it: the OppMove clip, on the foe and her own Pokémon
        self.assertEqual((first['clip'], first['user'], first['target']), ('oppmove:icebeam', ['foe', 0], ['my', 2]))
        self.assertEqual(first['hit'], [[beats.LOG, "(Alice 's Garchomp lost 30.0% of it's health!)"],
                                        [beats.HP, 'my', 2, -30.0]])
        self.assertEqual((second['clip'], second['user'], second['target'], second['hit']),
                         ('move:icebeam', ['my', 2], ['foe', 0], [[beats.LOG, "Bob 's Talonflame avoided the attack!"]]))
        self.assertEqual((third['clip'], third['move']), (None, 'doubleedge'))      # no clip: a flash of its type
        bob = [beats.for_seat(beat, 1, CLIPS, field)['parts'][0] for beat in beats_made[:3]]
        self.assertEqual([(part['clip'], part['user'], part['target']) for part in bob],
                         [('move:icebeam', ['my', 0], ['foe', 2]), ('oppmove:icebeam', ['foe', 2], ['my', 0]),
                          (None, ['foe', 2], ['my', 0])])
        self.assertEqual(bob[0]['hit'][1], [beats.HP, 'foe', 2, -30.0])
        json.dumps(bob)                              # it travels as JSON

    def test_a_move_of_the_catalog_for_one_side_only(self):
        beats_made = play([told('use', ROT, val='Protect'), told('protect', ROT), told('use', GAR, val='Protect'),
                           told('fail')])
        clips = {'moves': {'protect': {'move': 'move:protect'}}, 'clips': {'move:protect': {'n': 21}}}
        parts = [part for made in beats_made for part in beats.for_seat(made, 0, clips, lambda seat: 2)['parts']]
        self.assertEqual([part['clip'] for part in parts], ['move:protect', 'common:protect', 'move:protect'])
        self.assertEqual([part['user'] for part in parts], [['foe', 3], ['foe', 3], ['my', 2]])
        # Alice's Protect, as Bob sees it: no OppMove either, the Move one is played
        self.assertEqual([part['clip'] for part in beats.for_seat(beats_made[1], 1, clips, lambda seat: 3)['parts']],
                         ['move:protect'])

    def test_a_move_made_on_the_user_itself_is_played_on_it_alone(self):
        """Slack Off, Swords Dance, Protect: the move is made on the Pokémon using it.  Its step says so -- the
        target is the user itself, as each seat is sent it -- and a line of it told with the move that starts
        no step of its own is said as the move lands, as the lines of a Pokémon struck are.  (The target was
        always the other side's Pokémon on the field: the clip, made for a game that shows one sprite as the user
        and as the target, posed that one as well -- the other side yawned when Slack Off was used.)"""
        beats_made = play([told('use', GAR, val='Slack Off'), told('heal', GAR, val=50.0), told('round', val=2)])
        move, gain = beats_made[0]['parts'][:2]
        self.assertEqual((move['move'], move['user'], move['target']), ('slackoff', (0, 2), (0, 2)))
        self.assertEqual(lines(move), {'start': ["Alice 's Garchomp used Slack Off!"], 'hit': [], 'end': []})
        self.assertEqual(hp_of(move), {'start': [], 'hit': [], 'end': []})           # the HP regained: the step of its own
        self.assertEqual((gain['clip'], gain['user'], gain['target'], lines(gain)['start'], hp_of(gain)['start']),
                         ('common:healthup', (0, 2), None, [told('heal', GAR, val=50.0)[1]], [[beats.HP, 0, 2, 50.0]]))
        for seat, side in ((0, 'my'), (1, 'foe')):
            part = beats.for_seat(beats_made[0], seat, CLIPS, lambda s: 2)['parts'][0]
            self.assertEqual((part['user'], part['target']), ([side, 2], [side, 2]))
        move = play([told('use', GAR, val='Conversion'), told('change_type', GAR, val='Flying'), told('round', val=2)])[0]['parts'][0]
        self.assertEqual(lines(move), {'start': ["Alice 's Garchomp used Conversion!"], 'hit': [told('change_type', GAR, val='Flying')[1]],
                                       'end': []})
        # a move made on the other side is as it was
        move = play([told('use', GAR, val='Earthquake'), told('lost', TAL, val=72.5)])[0]['parts'][0]
        self.assertEqual((move['user'], move['target']), ((0, 2), (1, 0)))
        # what the move data says of it, by the engine's own rule (Utils.resolve_move)
        self.assertEqual([beats.on_itself(name) for name in (
            'Slack Off', 'Swords Dance', 'Protect', 'Reflect', 'Light Screen', 'Celebrate', 'Extreme Evoboost',
            'Earthquake', 'Growl', 'Leaf Blade', 'Heal Pulse', 'Z-Celebrate', 'no such move')],
            [True, True, True, True, True, True, True, False, False, False, False, False, False])


class HowLongItTakes(unittest.TestCase):

    def test_a_clip_by_its_frames_and_a_step_without_one_by_what_it_is(self):
        director = beats.Director(CLIPS, None)
        beats_made = play([told('use', GAR, val='Earthquake'), told('lost', TAL, val=72.5), told('faint', TAL),
                           told('switch', B, val='Rotom-Wash'), told('round', val=3),
                           told('use', GAR, val='Double-Edge'), told('+1', GAR, val='Attack'),
                           told('heal', GAR, val=5.0), told('confusion', TAL)])
        move, out, _, rest = beats_made
        self.assertAlmostEqual(director.seconds(move), 55 / 20.0 + 0.35 + 0.7 + 0.35)
        self.assertAlmostEqual(director.seconds(out), 0.6 + 0.35)
        # a move the catalog has no clip for, a stat up, healing, a confusion without a clip, the item
        # knocked off (one step: the Trick that follows goes on in it) and two lines of no step
        rest = play([told('round', val=3), told('use', GAR, val='Double-Edge'), told('+1', GAR, val='Attack'),
                     told('heal', GAR, val=5.0), told('confusion', TAL), told('knockoff', GAR, target=TAL, val='Leftovers'),
                     told('trick', GAR, target=TAL), told('obtain', GAR, val='Leftovers'), told('drop', GAR)])[1]
        self.assertAlmostEqual(director.seconds(rest),
                               0.5 + 0.35 + 0.5 + 0.35 + 0.6 + 0.35 + 0.25 + 0.35 + 0.25 + 0.35 + 2 * 0.2)
        self.assertEqual(director.seconds(play([told('round', val=4)])[0]), 0.2)


class TheCatalog(unittest.TestCase):
    """The clips the director names and the assets (``resource/assets/fx/index.json``, written by
    ``tools/anim_import.py``): a step is played with the clip meant for it only when the assets carry it."""

    def test_every_clip_the_director_names_is_in_the_assets(self):
        path = os.path.join(ROOT, 'resource', 'assets', 'fx', 'index.json')
        if not os.path.isfile(path):
            raise unittest.SkipTest('the assets carry no animations (resource/assets/fx)')
        clips = beats.catalog(path)['clips']
        named = set(beats.STATUS_CLIPS.values()) | set(beats.STAT_UP.values()) | set(beats.STAT_DOWN.values())
        self.assertEqual(sorted((named | set(beats.CLIP_OF.values()) | set(beats.OTHERS.values())) - set(clips)), [])
        # what stays on the field while a weather or a terrain lasts: the clips the field is told of say how
        # (4 standard weathers + 2 primal weathers reusing sun/rain + 4 terrains = 10; Delta Stream has no keep clip)
        kept = [clips[clip] for event, clip in beats.OTHERS.items() if event in beats.FIELD]
        self.assertEqual(len(kept), 10)
        for info in kept:
            self.assertIn('keep', info)
            self.assertLess(info['keep'].get('hold', 0), info['n'])


class WholeGames(unittest.TestCase):
    """Whole games, fed to a director as the log takes each event: the beats carry the log, line for line."""

    # The games are the ones AlphaPlayer plays today; the assertions are structural (beats carry the log line for
    # line), so the paths may move with the scoring.
    ALPHA_SEAT = 'AlphaPlayer'

    def _play(self, seed, team_a, team_b):
        from ai.arena import SyncGame, load_player
        from ai.players import AlphaPlayer, RandomPlayer
        random.seed(seed)
        players = [load_player(self.ALPHA_SEAT, seed, team_a), load_player(self.ALPHA_SEAT, seed + 1, team_b)]
        game = SyncGame(players)
        shown = []
        log = game.g.log
        log.watch(beats.Director(CLIPS, lambda seat: game.g._pivot(seat), latency=0))
        game.g.send_beat = shown.append                         # and what it would be sent is kept
        taken = []
        take = log.add
        log.add = lambda *args, **kwargs: (take(*args, **kwargs), taken.append(log.log_text[-1]))
        with contextlib.redirect_stdout(io.StringIO()):          # what the engine prints on the way
            outcome = game.run()
        log.flush()
        self.assertEqual(game.g.log.loser is not None, outcome == 'ok', outcome)
        return shown, taken, game

    def test_the_beats_are_the_log_line_for_line_and_in_order(self):
        for seed, teams in enumerate([(1, 2), (3, 17), (20, 5), (40, 41), (7, 8), (12, 13)]):
            shown, taken, game = self._play(seed, *teams)
            self.assertGreater(len(shown), 20, (seed, teams))
            self.assertGreater(len(taken), 120, (seed, teams))
            self.assertEqual('\n'.join(beats.text_of(beat) for beat in shown), '\n'.join(taken), (seed, teams))
            for beat in shown:
                self.assertIn(beat['kind'], ('move', 'sendout', 'text'))
                for part in beat['parts']:
                    self.assertNotEqual(part.get('move'), '', 'a move step names its move')
                    if 'clip' in part and part['kind'] == 'move':
                        self.assertIsNotNone(part['user'])
                json.dumps(beats.for_seat(beat, 1, CLIPS, lambda seat: game.g._pivot(seat)))

    def test_every_beat_of_a_game_names_real_pokemon(self):
        """Who a step is played on is a Pokémon of that seat's team, and a move's target was on the field."""
        shown, _, game = self._play(0, 1, 2)
        for beat in shown:
            for part in beat['parts']:
                for who in (part.get('user'), part.get('target')):
                    if who is not None and who[1] is not None:
                        self.assertGreaterEqual(who[1], 0)
                        self.assertLess(who[1], len(game.g.players[who[0]].pkms), (beat['kind'], part['clip']))


class TheLogInBeats(unittest.TestCase):
    """``BattleLog`` and ``Game`` when a seat animates the battle."""

    def _game(self):
        import session.game as main_game
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            game = main_game.Game(game_id=0, mode='test')
        game.players.clear()                   # the computer players it builds are not needed
        game.players = [main_game.build_ai('alpha'), main_game.build_ai('alpha')]
        for place, player in enumerate(game.players):
            player.set_game(game, place, game.env, game.log, 'p%d' % place)
        game.log.print_log = False
        game.env.outlet = None
        game.sent = []
        game.send_beat = lambda beat: game.sent.append(beat)
        return game

    def test_nothing_is_sent_by_the_event_once_a_seat_watches(self):
        game = self._game()
        log = game.log
        sent = []
        log.game.send_log = sent.append
        self.assertIsNone(log.beats)
        log.watch(beats.Director(CLIPS, lambda seat: game._pivot(seat), latency=0))
        self.assertIs(log.beats.director.clips, CLIPS)
        log.add(actor=A, event='round', val=1)
        log.add(actor=GAR, event='use', val='Earthquake')
        self.assertEqual(sent, [])                             # kept, not sent by the event
        self.assertEqual([beat['kind'] for beat in game.sent], ['text'])     # the round ended with the move
        log.add(actor=TAL, event='lost', val=50.0)
        log.add(actor=A, event='switch', val='Aegislash')      # starts the next beat: the move is sent
        self.assertEqual([beat['kind'] for beat in game.sent], ['text', 'move'])
        self.assertEqual([part['move'] for part in game.sent[1]['parts'] if part.get('move')], ['earthquake'])
        log.flush()
        self.assertEqual([beat['kind'] for beat in game.sent], ['text', 'move', 'sendout'])

    def test_a_seat_that_stops_watching_gets_what_was_kept_then_the_events_again(self):
        game = self._game()
        sent = []
        game.log.game.send_log = sent.append
        game.log.watch(beats.Director(CLIPS, None, latency=0))
        game.log.add(actor=A, event='round', val=1)
        self.assertEqual(game.sent, [])                         # kept while nothing else starts
        game.log.watch(None)
        game.log.add(actor=GAR, event='use', val='Earthquake')
        self.assertEqual([beat['kind'] for beat in game.sent], ['text'])     # what was kept went first, as it was kept
        self.assertEqual(sent, ["Alice 's Garchomp used Earthquake!"])        # then the events again, one by one
        self.assertEqual(len(game.sent), 1)

    def test_a_copy_of_the_log_keeps_no_beats_and_is_asked_for_nothing(self):
        """A copy of the battle's log, as the AIs make one, keeps no beats (``_Beats`` is not copied) and what a
        seat asked of the log while a beat was in the making does not reach it: the copy's events go one by one,
        whether the copy was made while something was asked for or not."""
        game = self._game()
        sent = []
        game.log.game.send_log = sent.append
        game.log.watch(beats.Director(CLIPS, None, latency=0))
        game.log.add(actor=A, event='round', val=1)
        game.log.asked = None                     # as a copy made just then would have it, with no beats
        game.log.beats = None                     # (``_Beats.__deepcopy__`` answers None)
        game.log.add(actor=GAR, event='use', val='Earthquake')
        self.assertEqual((sent, game.log.asked, game.log.beats), (["Alice 's Garchomp used Earthquake!"], False, None))

    def test_a_beat_is_sent_and_the_thread_of_the_battle_goes_back_at_once(self):
        """Since batch 4j of the refactor the pace is the seat's own (``session/play.py``): a beat is sent and the
        thread of the battle goes back to the engine at once, however long the beat takes and whether or not the seat
        ever says it showed it.  (Until then the battle waited here for ``presented``, for the beat's length and
        ``GRACE``: five seconds and more for this one.)"""
        game = self._game()
        game.log.watch(beats.Director({'moves': {}, 'clips': {}}, None, latency=5.0))
        gone = []
        began = time.perf_counter()
        thread = threading.Thread(target=lambda: (game.log.add(actor=A, event='round', val=1), game.log.flush(),
                                                  gone.append(True)))
        thread.start()
        thread.join(5)
        spent = time.perf_counter() - began
        self.assertEqual((gone, [beat['kind'] for beat in game.sent]), ([True], ['text']))
        self.assertLess(spent, 2.0)                # neither five seconds of latency, nor the beat's length and the grace

    def test_a_line_is_told_at_once_however_long_the_pace(self):
        """One by one, the line reaches the seats as it is told: the thread of the battle does not sleep the pace
        (``BattleLog.latency``, five seconds here) -- a seat's play queue holds it for that long instead."""
        game = self._game()
        sent = []
        game.log.game.send_log = sent.append
        game.log.set_latency(5.0)
        game.log.watch(beats.Director({'moves': {}, 'clips': {}}, None, latency=0))
        game.log.watch(None)
        began = time.perf_counter()
        with contextlib.redirect_stdout(io.StringIO()):
            game.log.add(actor=A, event='round', val=1)
        self.assertLess(time.perf_counter() - began, 1.0)
        self.assertEqual(sent, ['\nRound 1'])

    def test_the_log_has_no_door_for_a_seat_to_say_it_showed_a_beat(self):
        """``presented`` is the client's (``Client.presented``: it tells the seat's play queue).  How long a seat takes
        to show a beat is asked of the game (``beat_seconds``) for that queue to wait; None when no seat animates."""
        game = self._game()
        log = game.log
        self.assertEqual((log.beats, hasattr(log, 'presented'), hasattr(log, '_wait'), game.beat_seconds(None)),
                         (None, False, False, None))
        self.assertEqual(_Beats.__slots__, ('director', 'lock'))
        log.watch(beats.Director({'moves': {}, 'clips': {}}, None, latency=5.0))
        with contextlib.redirect_stdout(io.StringIO()):
            log.add(actor=A, event='round', val=1)
            log.flush()
        self.assertEqual(([beat['kind'] for beat in game.sent], log.beat_seconds(game.sent[0]),
                          game.beat_seconds(game.sent[0]), hasattr(log.beats, 'shown')), (['text'], 5.0, 5.0, False))
        log.watch(None)
        self.assertEqual((log.beats, game.beat_seconds(game.sent[0])), (None, None))


class StandingPerCue(unittest.TestCase):
    """Per-cue standings kept by ``Director`` when ``standing`` is given, and the v2 patches ``for_seat`` sends."""

    MY0 = EventMon(A, 0, 'Garchomp')

    @staticmethod
    def _mon(name, hp, *, pivot=True, types=('Ground', 'Dragon')):
        return {'name': name, 'hp_perc': hp, 'is_pivot': pivot, 'type': list(types), 'alive': hp > 0}

    @classmethod
    def _pair(cls, my_name, my_hp, foe_name, foe_hp, *, foe_round=True):
        """A pair of per-seat states ``(seat0, seat1)`` in the shape ``Game.get_state`` returns."""
        s0 = {
            'my_team': {'pkms': [cls._mon(my_name, my_hp)], 'masks': {'move': [1, 1, 1, 1], 'z': [0, 0, 0, 0]}},
            'foe_team': {'pkms': [cls._mon(foe_name, round(foe_hp, 2) if foe_round else foe_hp)]},
            'env': {'weather': {'name': 'none'}, 'terrain': {'name': 'none'}},
        }
        s1 = {
            'my_team': {'pkms': [cls._mon(foe_name, foe_hp)], 'masks': {'move': [1, 1, 1, 1], 'z': [0, 0, 0, 0]}},
            'foe_team': {'pkms': [cls._mon(my_name, round(my_hp, 2) if foe_round else my_hp)]},
            'env': {'weather': {'name': 'none'}, 'terrain': {'name': 'none'}},
        }
        return (s0, s1)

    def _run(self, script):
        """Feed ``[(standing_at_event, (event, text)), ...]`` to a Director and return the beats."""
        state = [None]
        director = beats.Director(CLIPS, {0: 0, 1: 0}.get, latency=0, standing=lambda: state[0])
        out = []
        for standing, (event, text) in script:
            state[0] = standing
            beat = director.feed(event, text)
            if beat is not None:
                out.append(beat)
        beat = director.flush()
        if beat is not None:
            out.append(beat)
        return out

    def test_a_mega_evolution_s_pokemon_is_the_other_form_as_its_clip_is_over(self):
        """``mega`` is told of before the Pokemon is the other form (``engine/mon.py`` ``mega_evolve``), and every
        cue of its step but the last is as the battle stands as the event is told: the Pokemon is shown in its
        other form once the clip of the evolution is over (the user's word of 2026-12-22 -- until 2026-12-23 the
        cues were settled as the next event was told, and the form changed as the clip began).  The end cue takes
        the standing of the event told after it, as any cue does: the other form, and the HP it tells of put
        back."""
        before = self._pair('Garchomp', 1.0, 'Talonflame', 1.0)
        after = self._pair('Garchomp-Mega', 1.0, 'Talonflame', 1.0)
        got = self._run([
            (before, told('mega', self.MY0, val='Garchomp-Mega', text="Alice 's Garchomp mega evolved!")),
            (after, told('use', self.MY0, val='Earthquake')),
        ])
        self.assertEqual([b['kind'] for b in got], ['move'])
        cues = got[0]['cues']
        self.assertEqual([[c[0]['my_team']['pkms'][0]['name'], c[1]['foe_team']['pkms'][0]['name']] for c in cues[:3]],
                         [['Garchomp', 'Garchomp'], ['Garchomp', 'Garchomp'], ['Garchomp-Mega', 'Garchomp-Mega']])
        self.assertEqual([c is None for c in cues[3:]], [True] * 3)     # the move's own step: not settled yet
        # the clip alone, as the beat ends: its end cue is the form then
        got = self._run([(before, told('mega', self.MY0, val='Garchomp-Mega')),
                         (after, told('use', self.MY0, val='Earthquake'))])
        self.assertEqual(got[0]['cues'][2][0]['my_team']['pkms'][0]['name'], 'Garchomp-Mega')

    def test_hp_of_the_next_damage_or_heal_is_put_back_on_the_prior_cue(self):
        """Non-lethal damage and healing are applied before their line is told; the prior cue puts that HP back,
        on both the viewer's own side and the opponent's rounded ``hp_perc``."""
        full = self._pair('Garchomp', 1.0, 'Talonflame', 1.0)
        hit = self._pair('Garchomp', 1.0, 'Talonflame', 0.567)       # foe lost 43.3% (seat 0 sees 0.57)
        recoil = self._pair('Garchomp', 0.9, 'Talonflame', 0.567)    # self lost 10.0%
        healed = self._pair('Garchomp', 0.9625, 'Talonflame', 0.567) # self healed 6.25%
        got = self._run([
            (full, told('use', self.MY0, val='Earthquake')),
            (hit, told('lost', TAL, val=43.3)),
            (recoil, told('lost', self.MY0, val=10.0)),
            (healed, told('heal', self.MY0, val=6.25)),
        ])
        self.assertEqual(len(got), 1)
        cues = got[0]['cues']
        # Cue 0 (move start): settled at 'lost' on Talonflame -> Talonflame's HP put back to 1.0 for both seats.
        self.assertEqual(cues[0][0]['foe_team']['pkms'][0]['hp_perc'], 1.0)
        self.assertEqual(cues[0][1]['my_team']['pkms'][0]['hp_perc'], 1.0)
        # Cue 1 (move hit): settled at recoil 'lost' on Garchomp -> Talonflame is hit, Garchomp still 1.0.
        self.assertEqual(cues[1][0]['foe_team']['pkms'][0]['hp_perc'], 0.57)
        self.assertEqual(cues[1][0]['my_team']['pkms'][0]['hp_perc'], 1.0)
        self.assertEqual(cues[1][1]['foe_team']['pkms'][0]['hp_perc'], 1.0)
        # Cue 2 (move end, recoil line): settled at 'heal' -> Garchomp's heal put back to 0.9.
        self.assertEqual(cues[2][0]['my_team']['pkms'][0]['hp_perc'], 0.9)
        self.assertEqual(cues[2][1]['foe_team']['pkms'][0]['hp_perc'], 0.9)
        # Cue 3 (heal line): last cue, unsettled (None -> falls back to beat's end state).
        self.assertIsNone(cues[3])

    def test_withdraw_cue_keeps_the_pokemon_that_is_going_back(self):
        """The withdraw cue uses the standing as ``withdraw`` is told, while the outgoing Pokémon is still out."""
        out_gar = self._pair('Garchomp', 0.8, 'Talonflame', 1.0)
        in_age = self._pair('Aegislash', 1.0, 'Talonflame', 1.0)
        got = self._run([
            (out_gar, told('withdraw', A, val='Garchomp')),
            (in_age, told('switch', A, val='Aegislash')),
        ])
        self.assertEqual([b['kind'] for b in got], ['sendout'])
        cues = got[0]['cues']
        # Withdraw step is cues 0..2; cue 0 keeps Garchomp on the field.
        self.assertEqual(cues[0][0]['my_team']['pkms'][0]['name'], 'Garchomp')

    def test_for_seat_sends_v2_patches_that_rebuild_each_cue_standing(self):
        from ui import fx_plan
        before = self._pair('Garchomp', 1.0, 'Talonflame', 1.0)
        after = self._pair('Garchomp-Mega', 1.0, 'Talonflame', 1.0)
        got = self._run([
            (before, told('mega', self.MY0, val='Garchomp-Mega', text="Alice 's Garchomp mega evolved!")),
            (after, told('use', self.MY0, val='Earthquake')),
        ])
        # Beat 0 has 6 cues (mega step + move step): cues 0 and 1 (the clip of the evolution) are as ``before`` --
        # the end state's own: no patch -- and cue 2 (as the clip is over) is ``after``: a v2 patch against
        # ``before``.
        wire = beats.for_seat(got[0], 0, CLIPS, {0: 0, 1: 0}.get, end=before[0])
        self.assertEqual(wire['v'], 2)
        self.assertEqual(len(wire['cues']), 6)
        self.assertEqual([c is None for c in wire['cues'][:3]], [True, True, False])
        self.assertEqual(fx_plan.patched(before[0], wire['cues'][2]), after[0])
        self.assertIsNone(wire['cues'][3])
        # Against the end state ``after`` it is the other way round: cue 2 is the end state's own, cues 0 and 1
        # patch the form back.
        same = beats.for_seat(got[0], 0, CLIPS, {0: 0, 1: 0}.get, end=after[0])
        self.assertIsNone(same['cues'][2])
        self.assertEqual([c is None for c in same['cues'][:2]], [False, False])
        self.assertEqual(fx_plan.patched(after[0], same['cues'][0]), before[0])
        self.assertEqual(fx_plan.patched(after[0], same['cues'][1]), before[0])

    def test_detached_isolates_type_and_masks(self):
        types = ['Ground', 'Dragon']
        move_mask = [1, 1, 1, 1]
        state = self._pair('Garchomp', 1.0, 'Talonflame', 1.0)[0]
        state['my_team']['pkms'][0]['type'] = types
        state['my_team']['masks']['move'] = move_mask
        snap = beats.detached(state)
        types.append('Water')
        move_mask[0] = 0
        self.assertEqual(snap['my_team']['pkms'][0]['type'], ['Ground', 'Dragon'])
        self.assertEqual(snap['my_team']['masks']['move'], [1, 1, 1, 1])


if __name__ == '__main__':
    unittest.main()
