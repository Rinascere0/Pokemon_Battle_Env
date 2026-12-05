# -*- coding: utf-8 -*-
"""The beats a seat that animates the battle takes: the events of the battle gathered into what is played
as one (``main/beats.py``).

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
* the log and the game in beat mode: what is kept is sent as a beat, a seat that has shown one lets the
  battle go on, and the seats are never asked before what was told is sent (``TheLogInBeats``).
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
from lib.const import Signal, logType                                             # noqa: E402
from main import beats                                                            # noqa: E402
from main.log import BattleLog                                                    # noqa: E402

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
        kept = [clips[clip] for event, clip in beats.OTHERS.items() if event in beats.FIELD]
        self.assertEqual(len(kept), 8)
        for info in kept:
            self.assertIn('keep', info)
            self.assertLess(info['keep'].get('hold', 0), info['n'])


class WholeGames(unittest.TestCase):
    """Whole games, fed to a director as the log takes each event: the beats carry the log, line for line."""

    # The seats are AlphaPlayer as it was before its scoring asked the engine's queries (the main batch of stage 3,
    # ``tests/equivalence_seats.py``): the games below were chosen by the paths AlphaPlayer took then, and with the
    # AlphaPlayer of today they are other games -- one of them 149 lines where the test wants more than 150.
    ALPHA_AS_IT_WAS = 'tests.equivalence_seats:AlphaAsItWas'

    def _play(self, seed, team_a, team_b):
        from ai.arena import SyncGame, load_player
        from main.player import AlphaPlayer, RandomPlayer
        random.seed(seed)
        players = [load_player(self.ALPHA_AS_IT_WAS, seed, team_a), load_player(self.ALPHA_AS_IT_WAS, seed + 1, team_b)]
        game = SyncGame(players)
        shown = []
        log = game.g.log
        log.watch(beats.Director(CLIPS, lambda seat: game.g._pivot(seat), latency=0))
        log.beats.shown.wait = lambda timeout=None: True      # the seat is taken to have shown a beat at once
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
            self.assertGreater(len(taken), 150, (seed, teams))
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
        import main.game as main_game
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

    def _shown_at_once(self, game):
        """The seat is taken to have shown every beat at once."""
        game.log.beats.shown.wait = lambda timeout=None: True

    def test_nothing_is_sent_by_the_event_once_a_seat_watches(self):
        game = self._game()
        log = game.log
        sent = []
        log.game.send_log = sent.append
        self.assertIsNone(log.beats)
        log.watch(beats.Director(CLIPS, lambda seat: game._pivot(seat), latency=0))
        self.assertIs(log.beats.director.clips, CLIPS)
        self._shown_at_once(game)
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
        self._shown_at_once(game)
        game.log.add(actor=A, event='round', val=1)
        self.assertEqual(game.sent, [])                         # kept while nothing else starts
        game.log.watch(None)
        game.log.add(actor=GAR, event='use', val='Earthquake')
        self.assertEqual([beat['kind'] for beat in game.sent], ['text'])     # what was kept went first, as it was kept
        self.assertEqual(sent, ["Alice 's Garchomp used Earthquake!"])        # then the events again, one by one
        self.assertEqual(len(game.sent), 1)

    def test_a_seat_that_stops_watching_lets_the_battle_go_on_at_once(self):
        """A page cuts the beat it is playing short when its animations are switched off, and never says it
        showed it: the battle, kept waiting for that beat, is let go at once.  What the director still kept
        then is sent by the battle with its next event (it alone may read the game), as it was kept, and
        nothing is waited for on the seat's side."""
        game = self._game()
        game.log.watch(beats.Director({'moves': {}, 'clips': {}}, None, latency=5.0))
        gone = []
        thread = threading.Thread(target=lambda: (game.log.add(actor=A, event='round', val=1), game.log.flush(),
                                                  gone.append(True)))
        thread.start()
        time.sleep(0.1)                       # the battle waits for the round's beat: five seconds, and the moment more
        self.assertEqual(gone, [])
        started = time.perf_counter()
        game.log.watch(None)                  # comes back at once ...
        thread.join(1)
        spent = time.perf_counter() - started
        self.assertEqual(gone, [True])        # ... and the battle with it
        self.assertLess(spent, 1.0)
        # a beat kept by the director, as one is while nothing else starts: the seat's side is not kept
        # waiting for it, and the battle sends it with its next event
        game = self._game()
        sent = []
        game.log.game.send_log = sent.append
        game.log.watch(beats.Director({'moves': {}, 'clips': {}}, None, latency=5.0))
        thread = threading.Thread(target=lambda: (game.log.add(actor=A, event='round', val=1), game.log.flush(),
                                                  gone.append(True)))
        thread.start()
        time.sleep(0.05)
        game.log.presented()                  # shown: the battle goes on
        thread.join(3)
        game.log.add(actor=GAR, event='use', val='Earthquake')
        self.assertEqual([beat['kind'] for beat in game.sent], ['text'])
        started = time.perf_counter()
        game.log.watch(None)
        self.assertLess(time.perf_counter() - started, 1.0)
        self.assertEqual([beat['kind'] for beat in game.sent], ['text'])
        game.log.add(actor=TAL, event='lost', val=50.0)
        self.assertEqual([beat['kind'] for beat in game.sent], ['text', 'move'])
        self.assertEqual(sent, [told('lost', actor=TAL, val=50.0)[1]])       # the events again, one by one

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

    def test_the_battle_waits_a_moment_past_a_beat_s_own_length(self):
        """The message takes a moment to reach the page and its clock starts there, and a clip may come late:
        the battle waits GRACE past the beat's own length for ``presented``, and a page that says it later
        than the beat's length is still waited for.  One that never says it is not waited for beyond that."""

        class Shown(object):                       # what the battle asks of the event, without the waiting
            waits = []

            def clear(self):
                pass

            def set(self):
                pass

            def wait(self, timeout=None):
                self.waits.append(timeout)

        game = self._game()
        game.log.watch(beats.Director({'moves': {}, 'clips': {}}, None, latency=0.2))
        game.log.beats.shown = Shown()
        game.log.add(actor=A, event='round', val=1)
        game.log.flush()
        self.assertEqual(Shown.waits, [0.2 + beats.GRACE])       # the beat's own length, and the moment more
        # and for real: a page that comes to say it a little after the beat's own length
        game = self._game()
        game.log.watch(beats.Director({'moves': {}, 'clips': {}}, None, latency=0.2))
        gone = []
        thread = threading.Thread(target=lambda: (game.log.add(actor=A, event='round', val=1), game.log.flush(),
                                                  gone.append(True)))
        thread.start()
        time.sleep(0.2 + beats.GRACE / 2)           # past the beat's own length, within the moment
        self.assertEqual(gone, [])                  # the battle still waits for the page
        game.log.presented()
        thread.join(2)
        self.assertEqual(gone, [True])

    def test_presented_lets_the_battle_go_on_and_the_end_wakes_it_too(self):
        game = self._game()
        game.log.watch(beats.Director({'moves': {}, 'clips': {}}, None, latency=5.0))
        gone = []
        thread = threading.Thread(target=lambda: (game.log.add(actor=A, event='round', val=1), game.log.flush(),
                                                  gone.append(True)))
        started = time.perf_counter()
        thread.start()
        time.sleep(0.05)
        game.log.presented()                                   # the seat has shown it: no five seconds of latency
        thread.join(2)
        self.assertEqual(gone, [True])
        self.assertLess(time.perf_counter() - started, 2.0)
        thread = threading.Thread(target=lambda: (game.log.add(actor=A, event='round', val=2), game.log.flush(),
                                                  gone.append(True)))
        thread.start()
        time.sleep(0.05)
        game.force_end()                                       # the battle is ended from outside: nothing is waited for
        thread.join(2)
        self.assertEqual(gone, [True, True])


if __name__ == '__main__':
    unittest.main()
