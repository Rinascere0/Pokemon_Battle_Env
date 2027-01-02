# -*- coding: utf-8 -*-
"""The desktop window's plan of a beat and geometry of what it draws (``ui/fx_plan.py``) next to the page's
(``web/fx.js``): every function is run on the same inputs in node and the answers have to be the same.  A beat
timed as the page times it is timed as ``ui/beats.py`` times it, which is what the battle waits for the seat
that animates.  node has to be on the PATH; without it the cases that compare are skipped.  One function the page
no longer has (``state_at``: since batch 4h of the refactor the server works the page's states out) is compared
with what the page's answered, kept in the fixture of the wording (``tools/wording_fixture.py``).
"""
import json
import os
import random
import unittest

from ui import beats
from ui import fx_plan as plan

import tools.wording_fixture as W
from tests.test_web_client_js import _node, _run_fx

CLIPS = {'clips': {'move:earthquake': {'n': 55, 'hit': 9}, 'move:icebeam': {'n': 28, 'hit': 5},
                   'oppmove:icebeam': {'n': 28, 'hit': None}, 'common:statup': {'n': 20, 'hit': 4},
                   'move:thunderbolt': {'n': 27, 'hit': 2}, 'common:rain': {'n': 30, 'hit': 3},
                   'common:sun': {'n': 1, 'hit': 0}},
         'moves': {'earthquake': {'move': 'move:earthquake'}, 'icebeam': {'move': 'move:icebeam', 'opp': 'oppmove:icebeam'},
                   'thunderbolt': {'move': 'move:thunderbolt'}}}
OWNS = (None, plan.SENDOUT, plan.WITHDRAW, plan.FAINT, plan.HIT, 'common:statup', 'common:rain', 'common:nope')


def close(a, b):
    """Python's answer against what the page printed (JSON): the same, numbers to within a rounding of printing."""
    if isinstance(a, dict):
        return isinstance(b, dict) and a.keys() == b.keys() and all(close(a[k], b[k]) for k in a)
    if isinstance(a, (list, tuple)):
        return isinstance(b, (list, tuple)) and len(a) == len(b) and all(close(x, y) for x, y in zip(a, b))
    if isinstance(a, bool) or isinstance(b, bool) or a is None or b is None:
        return a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) <= 1e-9 * max(1.0, abs(a), abs(b))
    return a == b


def _items(rng, n):
    out = []
    for _ in range(n):
        if rng.random() < 0.6:
            out.append(['log', 'line %d' % rng.randrange(1000)])
        else:
            out.append(['hp', rng.choice(['my', 'foe']), rng.randrange(6), round(rng.uniform(-100, 30), 2)])
    return out


def _beats(rng, count):
    """Beats as a seat is sent them (``main/beats.for_seat``): anything the engine can tell, in any order."""
    out = []
    for _ in range(count):
        parts = []
        for _ in range(rng.randrange(0, 7)):
            kind = rng.choice(('lines', 'move', 'faint', 'withdraw', 'sendout', 'other', 'other'))
            if kind == 'lines':
                parts.append({'lines': _items(rng, rng.randrange(0, 8))})
                continue
            part = {'kind': kind, 'user': rng.choice([['my', 0], ['foe', 2]]) if kind == 'move' else rng.choice([['my', 0], ['foe', 2], ['foe', None], None]),
                    'target': rng.choice([None, ['my', 0], ['foe', 1]])}
            if kind == 'move':
                part['move'] = rng.choice(list(CLIPS['moves']) + ['growl'])
                entry = CLIPS['moves'].get(part['move'])
                part['clip'] = entry['move'] if entry else None       # what for_seat gives: None when the catalog has none
            else:
                part['clip'] = rng.choice(OWNS)
            for when in ('start', 'hit', 'end'):
                part[when] = _items(rng, rng.randrange(0, 4))
            parts.append(part)
        out.append({'v': 1, 'kind': 'text', 'parts': parts})
    return out


def _laid(beat, clips, speed):
    got = plan.plan(beat, clips, speed)
    return [got['length'], [[c['t'], c['phase'], c['part'], c['items']] for c in got['cues']],
            [[s['t0'], s['t1'], s['hit']] for s in got['steps']]]


def _state(rng):
    team = lambda: {'pivot': rng.randrange(3), 'pkms': [{'name': 'x', 'alive': rng.random() < 0.8, 'hp_perc': round(rng.random(), 3)}
                                                        for _ in range(3)]}
    return {'round': rng.randrange(50), 'my_team': team(), 'foe_team': team(), 'env': {'weather': None}}


@unittest.skipIf(_node() is None, 'node is not on the PATH')
class SameAsThePageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rng = random.Random(20261204)

    def test_a_beat_is_planned_as_the_page_plans_it(self):
        """How long a beat takes, when each part's lines are shown and when its step is played: the same at every
        speed, whatever a beat is made of."""
        rng = self.rng
        cases = []
        for beat in _beats(rng, 240):
            for speed in (1, 2, 4, None):
                cases.append({'beat': beat, 'speed': speed})
        cases.append({'beat': {'parts': []}, 'speed': 1})
        cases.append({'beat': {}, 'speed': 1})
        got = _run_fx({'cases': [{'beat': c['beat'], 'speed': c['speed']} for c in cases], 'clips': CLIPS}, """
var out = INPUT.cases.map(function (c) {
  var p = FX.plan(c.beat, INPUT.clips.clips, c.speed);
  return [p.length, p.cues.map(function (cue) { return [cue.t, cue.phase, cue.part, cue.items]; }),
          p.steps.map(function (s) { return [s.t0, s.t1, s.hit]; })];
});
process.stdout.write(JSON.stringify(out));""")
        for case, row in zip(cases, got):
            mine = _laid(case['beat'], CLIPS['clips'], case['speed'])
            self.assertTrue(close(mine, row), (case['speed'], json.dumps(case['beat'])[:400], mine[:1], row[:1]))

    def test_a_mega_evolution_s_step_ends_its_cue_as_its_clip_is_over(self):
        """A Mega Evolution opens a move's beat with a step of its own clip (``ui/beats.py`` ``OTHERS``: 43 frames,
        2.15 s).  Its end cue -- the one that sets the Pokemon to its other form (``tests/test_beats.py``: the cues
        before it keep the form it had) -- comes as the clip is over, not after the 350 ms the other steps keep for
        the HP bar, which has nothing to walk there: the Pokemon changes as the animation is done (the user's word
        of 2026-12-22; the cue was after the pause until 2026-12-23, and the form changed as the clip began).  The
        beat takes as long as before: the pause is still there before what follows, as the battle waits for it.
        The same on the page."""
        clips = {'clips': dict(CLIPS['clips'], **{'common:megaevolution': {'n': 43, 'hit': 7}, 'move:playrough': {'n': 40, 'hit': 8}}),
                 'moves': dict(CLIPS['moves'], playrough={'move': 'move:playrough'})}
        beat = {'v': 1, 'kind': 'move', 'parts': [
            {'kind': 'other', 'clip': plan.MEGA_CLIP, 'user': ['my', 0], 'target': ['my', 0],
             'start': [['log', 'Mawile mega evolved!']], 'hit': [], 'end': []},
            {'kind': 'move', 'clip': 'move:playrough', 'move': 'playrough', 'user': ['my', 0], 'target': ['foe', 1],
             'start': [['log', 'Mawile-Mega used Play Rough!']], 'hit': [['hp', 'foe', 1, -30]], 'end': []}]}
        self.assertEqual(plan.MEGA_CLIP, 'common:megaevolution')
        self.assertEqual(beats.OTHERS['mega'], plan.MEGA_CLIP)
        got = _run_fx({'beat': beat, 'clips': clips}, """
var p = FX.plan(INPUT.beat, INPUT.clips.clips, 1);
process.stdout.write(JSON.stringify([p.length, p.cues.map(function (cue) { return [cue.t, cue.phase, cue.part, cue.items]; }),
                                     p.steps.map(function (s) { return [s.t0, s.t1, s.hit]; }), FX.MEGA_CLIP]));""")
        self.assertTrue(close(_laid(beat, clips['clips'], 1), got[:3]), (_laid(beat, clips['clips'], 1), got[:3]))
        self.assertEqual(got[3], plan.MEGA_CLIP)
        laid = plan.plan(beat, clips['clips'], 1)
        self.assertEqual([(c['phase'], c['t']) for c in laid['cues']],
                         [('start', 0), ('hit', 350), ('end', 2150),       # the clip's end: the form changes
                          ('start', 2500), ('hit', 2900), ('end', 4850)])  # the pause (350) kept before the move
        self.assertEqual(laid['length'], 4850)
        self.assertAlmostEqual(laid['length'] / 1000.0,
                               beats.Director(clips, lambda seat: 0).seconds({'kind': 'move', 'parts': beat['parts']}), places=6)
        # another step with the same length ends its cue after the pause, as every step does
        other = {'v': 1, 'kind': 'move', 'parts': [dict(beat['parts'][0], clip='common:statup')]}
        laid = plan.plan(other, dict(clips['clips'], **{'common:statup': {'n': 43, 'hit': 7}}), 1)
        self.assertEqual([(c['phase'], c['t']) for c in laid['cues']], [('start', 0), ('hit', 350), ('end', 2500)])

    def test_what_a_beat_takes_is_what_the_battle_waits(self):
        """The plan's length is ``Director.seconds``: the battle waits no longer than the window takes."""
        rng = self.rng
        director = beats.Director(CLIPS, lambda seat: 0)
        for beat in _beats(rng, 300):
            self.assertAlmostEqual(_laid(beat, CLIPS['clips'], 1)[0] / 1000.0,
                                   director.seconds({'kind': beat['kind'], 'parts': beat['parts']}), places=6)

    def test_how_long_a_step_takes_and_when_a_move_lands(self):
        rng = self.rng
        parts = []
        for _ in range(120):
            parts.append({'kind': 'move', 'clip': rng.choice([None, 'move:earthquake', 'oppmove:icebeam', 'move:thunderbolt', 'common:rain']),
                          'move': rng.choice(list(CLIPS['moves']) + ['growl']), 'user': ['my', 0]})
            parts.append({'kind': rng.choice(['other', 'faint', 'withdraw', 'sendout']), 'clip': rng.choice(OWNS), 'user': ['foe', 1]})
        got = _run_fx({'parts': parts, 'clips': CLIPS}, """
process.stdout.write(JSON.stringify(INPUT.parts.map(function (p) { return [FX.seconds(p, INPUT.clips.clips), FX.lands(p, INPUT.clips.clips)]; })));""")
        for part, (seconds, lands) in zip(parts, got):
            self.assertEqual([plan.seconds(part, CLIPS['clips']), plan.lands(part, CLIPS['clips'])], [seconds, lands], part)
        self.assertEqual(plan.seconds({'kind': 'move', 'clip': None}, None), 0.5)        # without a catalog at all
        self.assertEqual(plan.lands({'kind': 'other', 'clip': None}, None), 125.0)

    def test_the_lines_of_a_beat(self):
        rng = self.rng
        beats_ = _beats(rng, 60)
        got = _run_fx({'beats': beats_}, "process.stdout.write(JSON.stringify(INPUT.beats.map(FX.lines)));")
        for beat, told in zip(beats_, got):
            self.assertEqual(plan.lines(beat), told)

    def test_what_a_blow_does_to_the_camera(self):
        ages = [0, 0.001, 0.05, 1 / 12, 0.1, 0.19, 0.2, 0.25, 0.3, 0.34, 0.35, 0.4, -1, 1]
        powers = [0, 0.2, 0.4, 0.75, 1]
        got = _run_fx({'ages': ages, 'powers': powers}, """
var out = [];
INPUT.ages.forEach(function (age) { INPUT.powers.forEach(function (p) { [false, true].forEach(function (calm) {
  out.push([age, p, calm, FX.blow(age, p, calm)]); }); }); });
out.push(INPUT.powers.concat([19.9, 20, 30, 50, 80, 100]).map(FX.powerOf));
process.stdout.write(JSON.stringify(out));""")
        rows, powers_of = got[:-1], got[-1]
        for age, power, calm, one in rows:
            self.assertTrue(close(plan.blow(age, power, calm), one), (age, power, calm))
        self.assertEqual([plan.power_of(p) for p in powers + [19.9, 20, 30, 50, 80, 100]], powers_of)
        # what a blow does: a shake that dies out, a push-in only for a heavy one
        at_once = plan.blow(0, 0.4, False)
        self.assertEqual(abs(at_once['y']), 4.0)
        self.assertEqual(plan.blow(0.2, 0.4, False)['z'], 1.0)
        self.assertAlmostEqual(plan.blow(0.15, 1, False)['z'], 1.06)

    def test_how_a_pokemon_is_shown_while_a_step_is_drawn(self):
        rng = self.rng
        side = {'name': 'my', 'sprite': {'height': 90}, 'scale': 1.8}
        runs = [{'own': own, 'user': user, 'target': target, 'length': length, 'color': color}
                for own in (plan.SENDOUT, plan.WITHDRAW, plan.FAINT, plan.HIT, 'glow', 'common:statup')
                for user in ('my', 'foe') for target in (None, 'my', 'foe') for length in (250, 500, 600, 700)
                for color in (None, [200, 100, 50])]
        rng.shuffle(runs)
        cases = [{'run': run, 'side': side, 't': round(rng.uniform(-0.1, 0.9), 4), 'calm': rng.random() < 0.5,
                  'from': [210, 265], 'to': [421, 144]} for run in runs[:400]]
        got = _run_fx({'cases': cases}, """
process.stdout.write(JSON.stringify(INPUT.cases.map(function (c) { return FX.pose(c.run, c.side, c.t, c.calm, c.from, c.to); })));""")
        for case, shown in zip(cases, got):
            self.assertTrue(close(plan.pose(case['run'], _Obj(case['side']), case['t'], case['calm'], case['from'], case['to']), shown),
                            case)
        rest = {'dx': 0.0, 'dy': 0.0, 'scale': 1.0, 'alpha': 1.0, 'flash': 0.0, 'solid': (255, 255, 255)}
        self.assertTrue(close(plan.pose({}, _Obj(side), 0, False, (0, 0), (0, 0)), rest))

    def test_the_pokeball_on_sendout_and_withdraw_matches_the_page(self):
        sides = [{'name': 'my', 'place': [210, 265]}, {'name': 'foe', 'place': [421, 144]}]
        cases = [{'run': {'own': own, 'user': user}, 'side': side, 't': t, 'calm': calm, 'w': 600, 'h': 370}
                 for own in (plan.SENDOUT, plan.WITHDRAW, plan.FAINT, plan.HIT)
                 for user in ('my', 'foe') for side in sides for calm in (False, True)
                 for t in (0.0, 0.05, 0.15, 0.25, 0.35, 0.45, 0.55)]
        got = _run_fx({'cases': cases}, """
process.stdout.write(JSON.stringify(INPUT.cases.map(function (c) { return FX.ball(c.run, c.side, c.t, c.calm, c.w, c.h); })));""")
        for case, shown in zip(cases, got):
            self.assertTrue(close(plan.ball(case['run'], _Obj(case['side']), case['t'], case['calm'], case['w'], case['h']), shown),
                            case)

    def test_the_clips_of_a_tall_phone_shrink_with_the_field(self):
        """The pictures of a clip used to draw at EFFECT_SCALE of their pixels wherever the window stood: on a
        phone held upright they came out desk-size in a field a third as wide (the user's word 2026-12-21).
        The multiple now follows the field (600 is the desk's), and the Poké Ball follows it with its ``k``."""
        widths = [342, 598, 600, 680, 800]
        got = _run_fx({'widths': widths}, """
process.stdout.write(JSON.stringify(INPUT.widths.map(function (w) { return FX.effectScale(w); })));""")
        for w, shown in zip(widths, got):
            self.assertTrue(close(plan.effect_scale(w), shown), w)
        self.assertEqual(plan.effect_scale(600), plan.EFFECT_SCALE)
        self.assertAlmostEqual(plan.effect_scale(342), plan.EFFECT_SCALE * 342 / 600, delta=1e-9)
        sides = [{'name': 'my', 'place': [210, 265]}, {'name': 'foe', 'place': [421, 144]}]
        cases = [{'run': {'own': own, 'user': user}, 'side': side, 't': t, 'calm': False, 'w': w, 'h': h}
                 for own in (plan.SENDOUT, plan.WITHDRAW) for user in ('my', 'foe') for side in sides
                 for t in (0.0, 0.2, 0.5, 0.7) for w, h in ((600, 370), (342, 142))]
        got = _run_fx({'cases': cases}, """
process.stdout.write(JSON.stringify(INPUT.cases.map(function (c) { return FX.ball(c.run, c.side, c.t, c.calm, c.w, c.h); })));""")
        for case, shown in zip(cases, got):
            self.assertTrue(close(plan.ball(case['run'], _Obj(case['side']), case['t'], case['calm'], case['w'], case['h']), shown),
                            case)
            big = plan.ball(case['run'], _Obj(case['side']), case['t'], False, 600, 370)
            small = plan.ball(case['run'], _Obj(case['side']), case['t'], False, 342, 142)
            if big is None:
                self.assertIsNone(small, case)
                continue
            self.assertAlmostEqual(small['k'], 342 / 600, delta=1e-9, msg=case)
            self.assertAlmostEqual(small['r'], big['r'] * 342 / 600, delta=1e-9, msg=case)
            if small.get('burst'):
                self.assertAlmostEqual(small['burst']['r'], big['burst']['r'] * 342 / 600, delta=1e-9, msg=case)

    def test_the_screen_of_a_clip_on_the_field(self):
        rng = self.rng
        users = [[210, 265], [225, 255], [210, 265.5], [300, 200], [100, 100], [0, 0]]
        got = _run_fx({}, """
var out = [];
%s.map(function (user) { %s.map(function (target) { [false, true].forEach(function (home) {
  var m = FX.mapper(user, target, home, function (x, y) { return [x * 600 / 512, y * 370 / 384]; });
  out.push([user, target, home, m.mirror, [[128, 224, 1], [384, 96, 2], [256, 192, 3], [0, 384, 4], [384, 224, 1], [128, 96, 2], [300, 100, 4],
                                           [128, 224, 1, -1], [384, 96, 3, -2], [384, 96, 3], [128, 96, 2, -2], [300, 100, 4, -1]]
    .map(function (p) { return [p, m.at(p[0], p[1], p[2], p[3])]; })]);
}); }); });
process.stdout.write(JSON.stringify(out));""" % (json.dumps(users), json.dumps(users)))
        for user, target, home, mirror, points in got:
            mine = plan.mapper(tuple(user), tuple(target), home, lambda x, y: (x * 600 / 512, y * 370 / 384))
            self.assertEqual(mine.mirror, mirror, (user, target, home))
            for point, at in points:                          # a cel of a Pokémon says which slot is its own
                x, y, focus = point[:3]
                pattern = point[3] if len(point) > 3 else None
                self.assertTrue(close(mine.at(x, y, focus, pattern), at), (user, target, home, x, y, focus, pattern))
        # the user to the left of the target as the clip was made: not mirrored; the other way about: mirrored
        self.assertFalse(plan.mapper((210, 265), (421, 144), False).mirror)
        self.assertTrue(plan.mapper((421, 144), (210, 265), False).mirror)
        # one Pokémon is both: a Pokémon's cel keeps its distance from its own slot (whatever it was made for), a
        # picture focused on the target from the target's slot, any other from the user's (what was made for "the
        # two of them" lies by the user -- a glow drawn on it for Calm Mind was a screen away)
        home = plan.mapper((200, 200), (200, 200), True)
        self.assertEqual((home.mirror, home.at(128, 224, 2), home.at(384, 96, 1), home.at(384, 146, 3), home.at(138, 217, 3),
                          home.at(0, 0, 4), home.at(96, 188, 3), home.at(384, 96, 3, -2), home.at(128, 96, 3, -1)),
                         (False, (200, 200), (200, 200), (456, 122), (210, 193), (0, 0), (168, 164), (200, 200), (200, 72)))
        # the distances are the clip's own at the field's size (pending issue 129): the same home, the screen
        # of a 598 x 368 field
        kx, ky = 598 / 512, 368 / 384
        big = plan.mapper((210, 265), (210, 265), True, lambda x, y: (x * 598 / 512, y * 368 / 384))
        self.assertEqual((big.at(384, 146, 3), big.at(384, 96, 3, -2)),
                         ((210 + 256 * kx, 265 - 78 * ky), (210, 265)))
        # the line run backwards (pending issue 128): a picture made for one Pokémon's place keeps its
        # distance from that Pokémon's own place, at the field's size, and is not flipped -- a flame drawn
        # under the target stays under it; the pictures between the two ride the line and are mirrored
        rev = plan.mapper((433, 156), (222, 277), False, lambda x, y: (x * 598 / 512, y * 368 / 384))
        self.assertTrue(rev.mirror)
        sx, sy = (222 - 433) / 256, (277 - 156) / -128
        self.assertEqual(rev.at(384, 60, 1), (222 + 0 * kx, 277 - 36 * ky))       # the target's: over its head
        self.assertEqual(rev.at(128, 250, 2), (433 + 0 * kx, 156 + 26 * ky))      # the user's: below it
        self.assertEqual(rev.at(256, 192, 3), (433 + 128 * sx, 156 - 32 * sy))    # between the two: on the line
        self.assertEqual(rev.at(384, 96, 3, -2), (222, 277))                      # the target's Pokémon cel, clamped on neither axis: its own place

    def test_the_clamped_line_leaves_the_target_on_its_place(self):
        """On a phone the two centres stand in a column: the clip's line keeps some length by the clamp, but the
        clamp no longer ends it at the target's own place -- there the target's cel stands on the target (the
        page's way too), so a move's echo is drawn around the Pokémon itself and not a span to the side (the
        portrait "two foes").  Where no axis is clamped (a desk) the line stretches as it always did."""
        cases = [(262, 107, 262, 35), (200, 200, 230, 210), (200, 420, 780, 90)]
        points = [(384, 96, 1, -2), (390, 96, 1, -2), (128, 224, 1, -1), (148, 224, 1, -1)]
        got = _run_fx({}, """
var out = [];
%s.map(function (c) {
  var m = FX.mapper([c[0], c[1]], [c[2], c[3]], false);
  out.push(%s.map(function (p) { return m.at(p[0], p[1], p[2], p[3]); }));
});
process.stdout.write(JSON.stringify(out));""" % (json.dumps(cases), json.dumps(points)))
        for c, page in zip(cases, got):
            mine = plan.mapper(c[:2], c[2:], False)
            for p, at in zip(points, page):
                self.assertTrue(close(mine.at(*p), at), (c, p))
        # the target's cel on the target where an axis is clamped, its own offsets kept
        self.assertEqual(plan.mapper((262, 107), (262, 35), False).at(384, 96, 1, -2), (262, 35))
        self.assertEqual(plan.mapper((262, 107), (262, 35), False).at(390, 96, 1, -2), (268, 35))
        self.assertEqual(plan.mapper((200, 200), (230, 210), False).at(384, 96, 1, -2), (230, 210))
        # no clamp: the clip's screen stretches between the two as it always did
        m = plan.mapper((200, 420), (780, 90), False)
        self.assertEqual((m.at(384, 96, 1, -2), m.at(390, 96, 1, -2), m.at(148, 224, 1, -1)),
                         ((780.0, 90.0), (793.59375, 90.0), (245.3125, 420.0)))

    def test_whose_pokemon_a_clip_s_two_cels_stand_for(self):
        """The sides whose Pokémon a clip's two cels stand for: the step's user and target -- but for an ``OppMove``
        clip, made for the other side's using the move, the other way round (it is played as it was made, with the
        two exchanged).  The same on the page."""
        cases = [['oppmove:leafblade', 'foe', 'my'], ['move:leafblade', 'foe', 'my'], ['common:statup', 'my', None],
                 ['oppmove:slackoff', 'foe', 'foe'], ['move:slackoff', 'my', 'my'], ['oppmove:uturn', None, 'foe'],
                 ['move:x', 'foe', None], [None, 'my', 'foe'], ['OppMove:Leaf Blade', 'foe', 'my']]
        got = _run_fx({'cases': cases}, """
process.stdout.write(JSON.stringify(INPUT.cases.map(function (c) {
  return FX.actors({clip: c[0] === null ? null : {id: c[0]}, user: c[1], target: c[2]});
})));""")
        for (clip, user, target), page in zip(cases, got):
            mine = plan.actors(clip, user, target)
            self.assertEqual((list(mine), page), ([user, target or user], [user, target or user]) if not str(clip or '').startswith('oppmove:')
                             else ([target or user, user], [target or user, user]), (clip, user, target))

    def test_the_cues_of_a_beat_are_the_same_at_every_speed(self):
        """Which cues a beat has -- their number, their order, what each of them tells of the field -- does not depend
        on the speed; their times do.  The server gives a page the states its window is set to along a beat in the
        order of the cues of the plan at speed 1 (``ui/fx_plan.cue_states``, batch 4h of the refactor), and the page
        reads them at the number of the cue of the plan it made at its own speed (``web/fx.js`` ``_cue``): the two
        lists go together only because of this.  On beats made by chance (the 950 beats of the animated corpus were
        checked the same way when the batch's mutation check was made)."""
        rng = random.Random(20261211)

        def shape(cues):
            return [(cue['phase'], cue['part'], cue['items']) for cue in cues]
        for beat in _beats(rng, 400):
            one = plan.plan(beat, CLIPS, 1)['cues']
            for speed in (2, 4):
                self.assertEqual(shape(plan.plan(beat, CLIPS, speed)['cues']), shape(one))

    def test_over_what_a_cel_is_drawn(self):
        got = _run_fx({}, """
var out = [];
[0, 1, 2, 3, 4, 5].forEach(function (priority) { [0, 1, 2, 3, 4].forEach(function (focus) {
  [[{z: 45}, {z: 50}], [null, null], [{z: 45}, null], [null, {z: 50}]].forEach(function (sides) {
    out.push([priority, focus, sides[0] ? sides[0].z : null, sides[1] ? sides[1].z : null,
              FX.layer(priority, focus, sides[0], sides[1])]);
  }); }); });
process.stdout.write(JSON.stringify(out));""")
        for priority, focus, user, target, z in got:
            mine = plan.layer(priority, focus, _Z(user) if user is not None else None, _Z(target) if target is not None else None)
            self.assertEqual(mine, z, (priority, focus, user, target))
        self.assertEqual([plan.layer(0, 1, None, None), plan.layer(1, 1, None, None)], [10, 80])

    def test_how_big_a_pokemon_is_shown_and_how_its_pixels_are_scaled(self):
        sizes = [[232, 234, 96, 96], [232, 234, 172, 166], [206, 226, 96, 96], [206, 226, 100, 150], [250, 250, 96, 96], [0, 0, 96, 96]]
        zooms = [1.8, 1.75, 2, 1.5, 0.9, 1.26, 1.4]
        got = _run_fx({'sizes': sizes, 'zooms': zooms, 'devices': [1, 1.25, 1.5, 2, 2.5, 3]}, """
var out = {fit: INPUT.sizes.map(function (s) { return FX.fit(s[0], s[1], s[2], s[3]); }), sampling: []};
INPUT.zooms.forEach(function (z) { INPUT.devices.forEach(function (d) { [0, 30, 90, 360].forEach(function (a) {
  [[true, z, z], [false, z, z], [true, z, z * 1.1]].forEach(function (how) {
    out.sampling.push([how[1], how[2], a, d, how[0], FX.sampling(how[1], how[2], a, d, how[0])]); }); }); }); });
process.stdout.write(JSON.stringify(out));""")
        for size, fitted in zip(sizes, got['fit']):
            self.assertTrue(close(plan.fit(*size), fitted), size)
        for zoom_x, zoom_y, angle, device, sharp, how in got['sampling']:
            self.assertEqual(plan.sampling(zoom_x, zoom_y, angle, device, sharp), how, (zoom_x, zoom_y, angle, device, sharp))
        self.assertEqual([plan.fit(232, 234, 96, 96), round(plan.fit(232, 234, 172, 166), 4), plan.fit(206, 226, 100, 150)],
                         [1.62, 1.214, 1.356])
        self.assertEqual([plan.sampling(1.8, 1.8, 0, 1, True), plan.sampling(2, 2, 0, 1, True), plan.sampling(1.8, 1.8, 0, 1.5, True)],
                         [2, 0, 3])

    def test_the_planes_of_a_clip_follow_its_timings(self):
        rng = self.rng
        cases = []
        for _ in range(150):
            frames = rng.randrange(1, 25)
            timings = []
            for _ in range(rng.randrange(0, 7)):
                start = rng.randrange(frames)
                which, colour = rng.choice(['bg', 'fg']), [rng.randrange(256), rng.randrange(256), rng.randrange(256), rng.choice([0, 128, 255])]
                if rng.random() < 0.6:
                    timings.append([start, which, 'set', rng.random() < 0.6, rng.randrange(256), rng.randrange(-40, 200), rng.randrange(-40, 200), colour])
                else:
                    timings.append([start, which, 'move', rng.choice([0, 1, 5, 12, 30]), rng.choice([None, 0, 80, 255]),
                                    rng.choice([None, 120]), rng.choice([None, -30]), rng.choice([None, [9, 8, 7, 6], colour])])
            cases.append({'frames': frames, 'timings': timings})
        got = _run_fx({'cases': cases}, "process.stdout.write(JSON.stringify(INPUT.cases.map(function (c) { return FX.planeStates(c.timings, c.frames); })));")
        for case, states in zip(cases, got):
            mine = plan.plane_states([[t[0], t[1], t[2], bool(t[3]) if t[2] == 'set' else t[3], *t[4:]] if t[2] == 'set' else list(t) for t in case['timings']], case['frames'])
            self.assertEqual(len(mine), case['frames'])
            self.assertTrue(close(mine, states), case)

    def test_the_field_as_it_is_at_a_point_of_the_beat(self):
        """The state of the field as it is at a point of a beat, on the cases the page's own function was run against
        until batch 4h of the refactor (200 made by chance and one with no state).  Since the batch the server works
        the page's states out with ``state_at`` and the page's function is gone; what it answered for them is kept in
        the fixture of the wording (the family ``state_at``; when they were kept the cases were put against the page's
        function once more, 201 of 201 the same).  The state given is not changed."""
        rows = W.read()['state_at']
        self.assertEqual(len(rows), 201)
        self.assertIsNone(rows[-1][0][0])                                   # the one with no state comes last
        for case, kept in rows:
            state, unapplied, faints = case
            before = json.loads(json.dumps(state))
            self.assertTrue(close(plan.state_at(state, unapplied, faints), kept), case)
            self.assertEqual(state, before)                                 # the state it was given is not changed
        self.assertEqual(rows[-1][1], {})
        state = {'my_team': {'pivot': 0, 'pkms': [{'alive': False, 'hp_perc': 0.0}]}, 'foe_team': {'pkms': [{'alive': True, 'hp_perc': 0.4}]}}
        untouched = json.loads(json.dumps(state))
        shown = plan.state_at(state, [['hp', 'my', 0, -60.0]], [['my', 0]])
        self.assertEqual((shown['my_team']['pkms'][0]['alive'], shown['my_team']['pkms'][0]['hp_perc']), (True, 0.6))
        self.assertEqual(state, untouched)
        # what an item tells of is in per cent, the state's ``hp_perc`` a share: a drain of a quarter of the HP
        # that the beat tells of later leaves a Pokémon at three quarters shown at half; a recoil, at 85 %
        at = lambda told: plan.state_at({'my_team': {'pkms': [{'hp_perc': 0.75}]}}, [told], [])['my_team']['pkms'][0]['hp_perc']
        self.assertEqual((round(at(['hp', 'my', 0, 25.0]), 6), round(at(['hp', 'my', 0, -10.0]), 6)), (0.5, 0.85))

    def test_where_the_plates_stand_over_a_pokemon(self):
        """What stands over a Pokémon on the field is placed from what is drawn of it: the first row any of its
        frames draws on (ink_top), and the tops of its badges, its name and its HP bar over that (plate_tops)."""
        rng = self.rng
        cases = []
        for _ in range(150):
            w, h, n = rng.randrange(1, 40), rng.randrange(1, 40), rng.randrange(1, 5)
            frames = []
            for _ in range(n):
                first = rng.randrange(0, h + 1)
                frames.append([0, 0, 0, 0] * (w * first) + [c for y in range(first, h) for _ in range(w)
                                                            for c in (0, 0, 0, 255 if rng.random() < 0.3 else 0)])
            cases.append({'w': w, 'h': h, 'frames': frames})
        cases += [{'w': 96, 'h': 190, 'frames': [[0, 0, 0, 0] * (96 * 60) + [1, 2, 3, 255] * (96 * 130)]},
                  {'w': 7, 'h': 6, 'frames': [[0] * (7 * 6 * 4)]}]
        tops = [t / 2 for t in range(-24, 401)]
        got = _run_fx({'sprites': cases, 'tops': tops}, """
var out = {ink: INPUT.sprites.map(function (s) { return FX.inkTop(s.w, s.h, s.frames.map(function (f) { return new Uint8Array(f); })); }),
           plates: INPUT.tops.map(function (t) { return FX.plateTops(t); }), constants: [FX.PLATE_GAP, FX.PLATE_BAR, FX.PLATE_STEP, FX.PLATE_TOP]};
process.stdout.write(JSON.stringify(out));""")
        for case, top in zip(cases, got['ink']):
            self.assertEqual(plan.ink_top(case['w'], case['h'], [bytes(f) for f in case['frames']]), top, (case['w'], case['h']))
        for top, plates in zip(tops, got['plates']):
            self.assertTrue(close(plan.plate_tops(top), plates), top)
        self.assertEqual((plan.PLATE_GAP, plan.PLATE_BAR, plan.PLATE_STEP, plan.PLATE_TOP), tuple(got['constants']))
        # what that comes to: over a Pokémon whose top-most pixel is 100 under the field's top, the HP bar at 74
        # and the name and the badges a row over it each; all three pushed down together where the badges
        # would stand over the field's top
        self.assertEqual((plan.plate_tops(100), plan.plate_tops(50)), ((30, 52, 74), (7, 29, 51)))
        self.assertEqual(plan.ink_top(96, 190, [bytes(96 * 60 * 4) + bytes([1, 2, 3, 255]) * 96 * 130]), 60)
        self.assertEqual(plan.ink_top(7, 6, [bytes(7 * 6 * 4)]), 6)

    def test_where_the_feet_of_a_pokemon_stand(self):
        """On a phone's page the stage draws a Pokémon with its feet on the ground, not in the middle of the
        air (the user's word of 2026-12-21): the ground is its zone's bottom edge less the layout's inset
        (``feet_of`` -- the picture's ground on its side, the static pictures' line held upright), and the
        drawn centre stands so that the feet reach it (``place_of``).  A desk has no ground: the Pokémon
        keeps the middle of its zone, which a theme's scene and plates are tuned to (the stage of the desktop
        window draws so: ui/fx_stage.py Side.layout, no feet there)."""
        rng = self.rng
        zones = [(43, 160, 232, 234), (326, 69, 206, 226), (30, 72, 150, 72), (0, 0, 132, 72), (10, 5, 90, 60)]
        cases = []
        for zone in zones:
            for layout in ('tall', 'wide', 'desktop', None):
                for side in ('my', 'foe'):
                    feet = plan.feet_of(zone, layout, side)
                    for h, scale in ((80, 1.0), (100, 1.5), (12, 0.4), (200, 0.9)):
                        cases.append({'zone': list(zone), 'layout': layout, 'side': side, 'feet': feet,
                                      'h': h, 'scale': scale})
        got = _run_fx({'cases': cases}, "process.stdout.write(JSON.stringify(INPUT.cases.map(function (c) {"
                       " return [FX.feetOf(c.zone, c.layout, c.side), FX.placeOf(c.zone, c.feet, c.h, c.scale)]; })));")
        self.assertEqual(len(got), len(cases))
        for case, (feet, place) in zip(cases, got):
            self.assertEqual(feet, case['feet'], case)
            self.assertEqual(place, list(plan.place_of(case['zone'], case['feet'], case['h'], case['scale'])), case)
            if case['feet'] is None:                   # a desk: the middle of the zone, as it has always been
                self.assertEqual(place[1], plan.js_round(case['zone'][1] + case['zone'][3] / 2), case)
            else:                                      # the drawn bottom edge lands on the ground (to the round)
                self.assertAlmostEqual(place[1] + case['h'] * case['scale'] / 2, case['feet'], delta=0.5, msg=case)
        # and what the insets come to on the field of the spec (600 x 370): the zones of a phone on its side
        # (client.css [data-fx="on"]) put the feet at 342 and 232; held upright a line from the zone's bottom
        # (the static pictures' own, client.css [data-layout="tall"] .pivot)
        self.assertEqual([plan.feet_of(zone, 'wide', side) for zone, side in
                          (((43, 160, 232, 234), 'my'), ((326, 69, 206, 226), 'foe'))], [342, 232])
        self.assertEqual([plan.feet_of(zone, 'tall', side) for zone, side in
                          (((30, 72, 150, 72), 'my'), ((30, 72, 150, 72), 'foe'))], [140, 138])

    def test_the_window_is_laid_out_as_the_page_s_style_sheet_says(self):
        """Where the two Pokémon and their plates stand on the window is read off the page's style sheet: the same
        numbers on both clients (the page places them from the window's top-left, as Qt does)."""
        import re
        with open(os.path.join(os.path.dirname(__file__), '..', 'web', 'client.css'), encoding='utf-8') as f:
            css = re.sub(r'/\*.*?\*/', '', f.read(), flags=re.S)       # without its comments

        rules = [(selectors.strip(), body) for selectors, body in re.findall(r'([^{}]+)\{([^}]*)\}', css)]

        def says(selector, keys):
            """What the rules whose selector list has ``selector`` say of ``keys`` (left, top, width, height:
            px, the last rule winning)."""
            got = {}
            for selectors, body in rules:
                if selector in [one.strip() for one in selectors.split(',')]:
                    got.update(dict(re.findall(r'(left|top|width|height):\s*(-?[\d.]+)px', body)))
            return tuple(float(got[k]) for k in keys)

        # with the animations off the two stand where their own rule has them (left, top), in the box of .pivot
        for side in ('my', 'foe'):
            self.assertEqual(plan.ZONES['off'][side], says('#%sPivot' % side, ('left', 'top')) + says('.pivot', ('width', 'height')), side)
            self.assertEqual(plan.ZONES['on'][side], says('[data-fx="on"] #%sPivot' % side, ('left', 'top', 'width', 'height')), side)
            on = '[data-fx="on"] #%sPivot' % side
            for group, suffix in (('badges', 'Badges'), ('caption', 'Caption'), ('hp', 'MaxHP')):
                self.assertEqual(plan.PLATES['off'][side][group], says('#%sPivot%s' % (side, suffix), ('left', 'top')), (side, group))
                self.assertEqual(plan.PLATES['on'][side][group], says(on + suffix, ('left', 'top')), (side, group, 'on'))
        self.assertEqual(plan.FIELD_AT, (0, 12))
        self.assertIn('left: 0; top: 12px; width: 600px; height: 370px', css)      # the backdrop's box (.field-backdrop)

    def test_what_the_page_and_the_window_take_from_the_same_places(self):
        """The steps the clients draw themselves, how long they take, the weather and the terrain: named as
        ``ui/beats.py`` names them on both sides."""
        self.assertEqual(plan.FIELD, beats.FIELD)
        self.assertEqual((plan.SENDOUT, plan.WITHDRAW, plan.FAINT, plan.HIT), (beats.SENDOUT, beats.WITHDRAW, beats.FAINT, beats.HIT))
        got = _run_fx({}, "process.stdout.write(JSON.stringify([FX.OWN, FX.LATENCY, FX.AFTER_CLIP, FX.MOST_LINES, FX.HIT_AT, FX.SPRITE_SCALE, FX.ZONE_SHARE, FX.EFFECT_SCALE, FX.SPEEDS, FX.BLOW_SECONDS, FX.STRUCK]));")
        own, latency, after, most, hit_at, sprite, share, effect, speeds, blow_seconds, struck = got
        self.assertEqual(own, {'fx:sendout': 0.6, 'fx:withdraw': 0.4, 'fx:faint': 0.7, 'fx:hit': 0.5, 'other': 0.25})
        self.assertEqual(beats.OWN_SECONDS, {'fx:sendout': 0.6, 'fx:withdraw': 0.4, 'fx:faint': 0.7, 'fx:hit': 0.5, None: 0.25})
        self.assertEqual((latency, plan.LATENCY), (200, 200))
        self.assertEqual((after, most, hit_at), (plan.AFTER_CLIP, plan.MOST_LINES, plan.HIT_AT))
        self.assertEqual((sprite, share, effect, speeds, blow_seconds, struck),
                         (plan.SPRITE_SCALE, plan.ZONE_SHARE, plan.EFFECT_SCALE, list(plan.SPEEDS), plan.BLOW_SECONDS, plan.STRUCK))
        # what the page keeps to itself (web/fx.js: PUSH, LAYER): the same numbers there
        self.assertEqual((plan.PUSH, plan.LAYER), (0.06, 0.8))


class _Obj(object):
    """What the page is given as a JSON object (a side, its sprite, a plane's picture): with its attributes."""

    def __init__(self, value):
        for key, one in value.items():
            setattr(self, key, _Obj(one) if isinstance(one, dict) else one)


class _Z(object):
    def __init__(self, z):
        self.z = z


if __name__ == '__main__':
    unittest.main()
