"""Engine tests of single moves: Flying Press, Rage, Sparkling Aria, Uproar, Pain Split, the locked moves
and the Fang moves.

Run from the repository root::

    python -m unittest tests.test_engine_moves -v

What they guard against (all of it was wrong before):

* ``Pain Split`` left the HP of the two as floats (the average of an odd sum is a fraction): the game
  has the average rounded down, for both.
* ``Flying Press`` raised a KeyError on every hit: the Flying part of its type
  effectiveness was looked up with the number of the type instead of its name.
* ``Rage``, ``Sparkling Aria`` and ``Uproar`` raised a KeyError as soon as their effect
  was applied: the volatile status they name had no slot in the Pokemon's ``vstatus``.
* ``Fire Fang``, ``Ice Fang`` and ``Thunder Fang`` never burned, froze, paralyzed or made
  flinch: the list of their two secondary effects was not read from the move data.
* ``Outrage``, ``Petal Dance`` and ``Thrash`` locked the user in for four turns instead of
  two or three, ``Uproar`` for four instead of three; Uproar neither woke anybody up nor
  kept anybody awake.
* ``Freeze-Dry`` was a plain Ice move, in the engine and in the copies of ``calc_type_buff``
  of the old AIs (``lib/tool.py``, ``lib/tool2.py``): its name was compared with ``Freeze
  Dry`` (a space) where the move data says ``Freeze-Dry``, so it was never super effective
  against Water.  The old AIs keep no copy since stage 3 of the architecture refactor: they
  rate a move through ``engine/queries.py``, and the two tests of them ask their ``calc_dmg``.
* A cured status was announced with its code (``brn was cured!``).
* ``Future Sight`` ended the game when it was aimed at a Pokemon still on its first stint
  on the field: ``Pokemon.future`` was set only by ``reset()``, which runs when a Pokemon
  leaves the field.
"""
import contextlib
import io
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from data.moves import Moves                                    # noqa: E402
from lib import tool, tool2                                     # noqa: E402
from lib.const import ActionType                                # noqa: E402
from engine.mon import cure_status, cure_vstatus                # noqa: E402
from tests.battle_steps import round_of                          # noqa: E402
from tests.test_engine_abilities import SNORLAX, _hit, _mon      # noqa: E402
from tests.fixtures import (                                     # noqa: E402
    _Pinned, _battle, _block, _lost, _mentions, _pivot, _team, _turn,
    quiet)

# Cross Chop and Flying Press have the same category, type and power: the damage of the
# two moves differs by the effectiveness of the Flying part of Flying Press
HAWLUCHA = _mon('Hawlucha', 'Leftovers', 'Limber', ['Flying Press', 'Cross Chop', 'Acrobatics', 'Swords Dance'])
TANGROWTH = _mon('Tangrowth', 'Expert Belt', 'Chlorophyll',      # Grass
                 ['Growth', 'Sludge Bomb', 'Focus Blast', 'Earthquake'])
SKARMORY = _mon('Skarmory', 'Expert Belt', 'Keen Eye',           # Steel / Flying
                ['Agility', 'Brave Bird', 'Iron Head', 'Roost'])
GENGAR = _mon('Gengar', 'Expert Belt', 'Cursed Body',            # Ghost / Poison
              ['Hypnosis', 'Shadow Ball', 'Sludge Bomb', 'Focus Blast'])

URSARING_MOVES = ['Rage', 'Close Combat', 'U-turn', 'Stone Edge']
URSARING = _mon('Ursaring', 'Leftovers', 'Guts', URSARING_MOVES)
URSARING_LIFE_ORB = _mon('Ursaring', 'Life Orb', 'Guts', URSARING_MOVES)
# Ursaring with something to switch to: a team of Ursaring, Steelix and four Magikarp
URSARING_TEAM = _team(_block('Ursaring', 'Leftovers', 'Guts', URSARING_MOVES),
                      _block('Steelix', 'Leftovers', 'Sturdy', ['Earthquake', 'Iron Head', 'Stealth Rock', 'Toxic']))
# slow, so that its attacks come after the moves of Ursaring, Garchomp and Dunsparce
SLOW_SNORLAX = _mon('Snorlax', 'Expert Belt', 'Thick Fat', ['Tackle', 'Defense Curl', 'Crunch', 'Yawn'],
                    nature='Brave')

PRIMARINA = _mon('Primarina', 'Expert Belt', 'Torrent', ['Sparkling Aria', 'Moonblast', 'Psychic', 'Energy Ball'],
                 nature='Modest')
EXPLOUD = _mon('Exploud', 'Leftovers', 'Soundproof', ['Uproar', 'Hyper Voice', 'Crunch', 'Extrasensory'])
# slow, like everything else these moves are used against
BLISSEY = _mon('Blissey', 'Leftovers', 'Natural Cure', ['Protect', 'Soft-Boiled', 'Toxic', 'Seismic Toss'],
               nature='Bold')
EXEGGUTOR = _mon('Exeggutor', 'Leftovers', 'Harvest', ['Hypnosis', 'Psychic', 'Giga Drain', 'Wood Hammer'],
                 nature='Quiet')
REST_SNORLAX = _mon('Snorlax', 'Leftovers', 'Thick Fat', ['Rest', 'Body Slam', 'Crunch', 'Yawn'], nature='Brave')

# Steel takes half from Dragon, Normal and Grass, and Registeel is bulky on both sides: it
# takes all three rampages without fainting
REGISTEEL = _mon('Registeel', 'Leftovers', 'Clear Body', ['Defense Curl', 'Iron Head', 'Earthquake', 'Stealth Rock'])
RAMPAGES = (
    ('Outrage', _mon('Garchomp', 'Leftovers', 'Rough Skin',
                     ['Outrage', 'Earthquake', 'Fire Fang', 'Swords Dance'], nature='Jolly')),
    ('Petal Dance', _mon('Venusaur', 'Leftovers', 'Overgrow', ['Petal Dance', 'Sludge Bomb', 'Growth', 'Sleep Powder'])),
    ('Thrash', _mon('Tauros', 'Leftovers', 'Intimidate', ['Thrash', 'Earthquake', 'Stone Edge', 'Zen Headbutt'])))

FANGS = [('Fire Fang', 'brn'), ('Ice Fang', 'frz'), ('Thunder Fang', 'par')]
GARCHOMP = _mon('Garchomp', 'Expert Belt', 'Rough Skin', ['Fire Fang', 'Ice Fang', 'Thunder Fang', 'Flamethrower'])


def _move_action(player, name):
    pivot = player.get_pivot()
    return {'type': ActionType.Common, 'item': pivot.move_infos[pivot.moves.index(name)]}


def _hand_in(g, pid, move):
    """What a seat hands in for the coming round.  The tests used to hand it to the game itself (``Game.send``),
    which kept it until the round was played; the game keeps no answers since batch 4e of the refactor deleted
    the threaded game, so the tests keep them here: seat by seat, the last one of a seat winning."""
    handed = dict(getattr(g, 'handed', None) or [])
    handed[pid] = move
    g.handed = handed


def _play(g, serve=None):
    """The round both players have sent their action for (``_hand_in``, seat 0 first), played by the flow
    (``round_of``); a switch the engine forces inside the round brings in the Pokemon ``serve`` says.
    Returns the text lines of the round."""
    n = len(g.log.log_text)
    actions = [g.handed[pid] for pid in sorted(g.handed)]
    g.handed = {}
    with contextlib.redirect_stdout(io.StringIO()):
        round_of(g, actions, serve=serve)
    return [line.strip() for line in g.log.log_text[n:] if line.strip()]


def _switch(g, to, foe_move):
    """One turn in which player 0 switches to the Pokemon number ``to`` of its team."""
    _hand_in(g, g.players[0].pid, {'type': ActionType.Switch, 'item': to})
    _hand_in(g, g.players[1].pid, _move_action(g.players[1], foe_move))
    return _play(g)


_OLD_AI_BATTLE = None


def _rated_by_the_old_ais(types, key, roost=0):
    """``(what Alpha rates it at, what Beta rates it at)``: the move ``key`` of the move table against a Pokemon of
    ``types`` that holds nothing a rule reads and has Roost up (``roost`` 1) or not, on the observation of
    Hawlucha against Tangrowth.  The old AIs keep no copy of the type chart since stage 3 of the architecture
    refactor: they rate a move through ``engine/queries.py``, over views of an observation (``lib/views.py``), so
    they are asked on a real one.  The user is Hawlucha, with neither an item nor an ability that goes by the
    type effectiveness.  Beta works from a set it guesses for the other side (the usage statistics): one is
    written in by hand."""
    global _OLD_AI_BATTLE
    if _OLD_AI_BATTLE is None:
        _OLD_AI_BATTLE = _battle(HAWLUCHA, TANGROWTH)
    state = _OLD_AI_BATTLE.get_state(0)
    user = state['my_team']['pkms'][state['my_team']['pivot']]
    shown = state['foe_team']['pkms'][state['foe_team']['pivot']]
    env = state['env']

    def target():
        return dict(shown, type=list(types), vstatus=dict(shown['vstatus'], roost=roost), ability='Natural Cure')

    by_beta = target()
    tool2.calc_stats(by_beta, {'ability': 'Natural Cure', 'item': 'Leftovers', 'nature': 'Modest',
                               'spread': {'hp': 252, 'atk': 0, 'def': 0, 'spa': 0, 'spd': 252, 'spe': 0}, 'moves': {}}, env)
    with contextlib.redirect_stdout(io.StringIO()):
        return tool.calc_dmg(user, target(), Moves[key], env), tool2.calc_dmg(user, by_beta, Moves[key], env)


class FlyingPressTests(unittest.TestCase):
    """Flying Press is a Fighting move that counts as a Flying move for the type effectiveness."""

    @quiet
    def test_it_hits_as_fighting_and_as_flying(self):
        press, chop = Moves['flyingpress'], Moves['crosschop']
        self.assertEqual((press['category'], press['type'], press['basePower']),
                         (chop['category'], 'Fighting', chop['basePower']))

        # target types     target     what the foe does    effectiveness of the Flying part
        for types, target, harmless, flying in (('Grass', TANGROWTH, 'Growth', 2),
                                                ('Steel / Flying', SKARMORY, 'Agility', 0.5),
                                                ('Normal', SNORLAX, 'Yawn', 1)):
            by_chop = _hit(HAWLUCHA, target, 'Cross Chop', harmless)
            by_press = _hit(HAWLUCHA, target, 'Flying Press', harmless)
            self.assertGreater(by_chop, 0, types)
            self.assertAlmostEqual(by_press, flying * by_chop, delta=2, msg=types)

    @quiet
    def test_a_ghost_does_not_take_it(self):
        for move in ('Cross Chop', 'Flying Press'):
            g = _battle(HAWLUCHA, GENGAR)
            with _Pinned():
                lines = _turn(g, move, 'Hypnosis')
            self.assertEqual(_lost(g), 0, move)
            self.assertTrue(_mentions(lines, "didn't effect"), move)

    def test_the_old_ais_rate_it_by_the_engine_s_type_chart(self):
        """lib.tool and lib.tool2 kept a copy of calc_type_buff for their dict-shaped Pokemon; they keep none
        since they ask the engine: Flying Press is rated as Fighting and as Flying, and Roost takes the Flying
        type of the target away."""
        water = _rated_by_the_old_ais(('Water',), 'flyingpress')             # neutral, as Fighting and as Flying
        for alpha, beta in zip(_rated_by_the_old_ais(('Grass',), 'crosschop'), water):
            self.assertAlmostEqual(alpha, beta)                              # Flying is super effective, Fighting is not
        for alpha, beta in zip(_rated_by_the_old_ais(('Grass',), 'flyingpress'), water):
            self.assertAlmostEqual(alpha, 2 * beta)
        self.assertEqual(_rated_by_the_old_ais(('Ghost',), 'flyingpress'), (0, 0))
        for alpha, beta in zip(_rated_by_the_old_ais(('Grass', 'Flying'), 'flyingpress'), water):
            self.assertAlmostEqual(alpha, beta)                              # super effective, and not very
        for alpha, beta in zip(_rated_by_the_old_ais(('Grass', 'Flying'), 'flyingpress', roost=1), water):
            self.assertAlmostEqual(alpha, 2 * beta)                          # roosting: no Flying to resist


class FreezeDryTests(unittest.TestCase):
    """Freeze-Dry is an Ice move that is super effective against Water."""

    @quiet
    def test_it_hits_water_four_times_as_hard_as_ice_does(self):
        # Ice Beam and Freeze-Dry from the same Pokemon against pure Water: same type, so the
        # same stab.  Ice is not very effective against Water (a half), Freeze-Dry super
        # effective (twice): four times as hard.  The powers differ, hence the expected ratio.
        lapras = _mon('Lapras', 'Leftovers', 'Water Absorb',
                      ['Freeze-Dry', 'Ice Beam', 'Surf', 'Body Slam'], nature='Modest')
        milotic = _mon('Milotic', 'Expert Belt', 'Marvel Scale', ['Haze', 'Hydro Pump', 'Dragon Pulse', 'Ice Beam'])
        by_ice_beam = _hit(lapras, milotic, 'Ice Beam', 'Haze')
        by_freeze_dry = _hit(lapras, milotic, 'Freeze-Dry', 'Haze')
        self.assertGreater(by_ice_beam, 0)
        expected = by_ice_beam * Moves['freezedry']['basePower'] * 4 / float(Moves['icebeam']['basePower'])
        self.assertAlmostEqual(by_freeze_dry, expected, delta=5)

        g = _battle(lapras, milotic)
        with _Pinned():
            lines = _turn(g, 'Freeze-Dry', 'Haze')
        self.assertTrue(_mentions(lines, "It's super effective!"))

    def test_the_old_ais_rate_it_by_the_engine_s_type_chart(self):
        """lib.tool and lib.tool2 kept a copy of calc_type_buff for their dict-shaped Pokemon; they keep none
        since they ask the engine: Freeze-Dry against Water is a half, four times."""
        electric = _rated_by_the_old_ais(('Electric',), 'freezedry')         # Ice as Ice
        for types, times in ((('Water',), 2), (('Grass',), 2), (('Fire',), 0.5)):
            for alpha, beta in zip(_rated_by_the_old_ais(types, 'freezedry'), electric):
                self.assertAlmostEqual(alpha, times * beta, types)


class RageTests(unittest.TestCase):
    """Rage: until it switches out, the user's Attack rises by one stage every time a move of the
    foe hits it."""

    @quiet
    def test_every_hit_of_the_foe_raises_the_attack(self):
        g = _battle(URSARING, SLOW_SNORLAX)
        me = _pivot(g, 0)
        with _Pinned():
            _turn(g, 'Rage', 'Defense Curl')            # not attacked: nothing rises
            self.assertEqual(me.stat_lv['atk'], 0)

            for hit in (1, 2, 3):
                _turn(g, 'Rage', 'Tackle')
                self.assertEqual(me.stat_lv['atk'], hit)

    @quiet
    def test_it_is_over_once_the_user_switches_out(self):
        g = _battle(URSARING_TEAM, SLOW_SNORLAX)
        me = _pivot(g, 0)
        with _Pinned():
            _turn(g, 'Rage', 'Tackle')
            self.assertEqual(me.stat_lv['atk'], 1)

            _switch(g, 1, 'Tackle')                      # Steelix comes in ...
            _switch(g, 0, 'Tackle')                      # ... and Ursaring again
            self.assertEqual(me.vstatus['rage'], 0)

            _turn(g, 'Close Combat', 'Tackle')           # hit again: no Rage any more
        self.assertEqual(me.stat_lv['atk'], 0)

    @quiet
    def test_damage_that_is_not_a_move_of_the_foe_does_not_count(self):
        g = _battle(URSARING_LIFE_ORB, SLOW_SNORLAX)
        me = _pivot(g, 0)
        with _Pinned():
            _turn(g, 'Rage', 'Defense Curl')
        self.assertLess(me.HP, me.maxHP)                 # the recoil of the Life Orb
        self.assertEqual(me.stat_lv['atk'], 0)

    @quiet
    def test_without_rage_the_attack_does_not_rise(self):
        g = _battle(URSARING, SLOW_SNORLAX)
        me = _pivot(g, 0)
        with _Pinned():
            _turn(g, 'Close Combat', 'Tackle')
        self.assertLess(me.HP, me.maxHP)
        self.assertEqual(me.stat_lv['atk'], 0)


class SparklingAriaTests(unittest.TestCase):
    """Sparkling Aria damages the target and cures its burn."""

    @quiet
    def test_it_cures_the_targets_burn(self):
        plain = _hit(PRIMARINA, SNORLAX, 'Sparkling Aria', 'Yawn')
        self.assertGreater(plain, 0)

        g = _battle(PRIMARINA, SNORLAX)
        foe = _pivot(g)
        foe.status = 'brn'
        with _Pinned():
            lines = _turn(g, 'Sparkling Aria', 'Yawn')
        self.assertIsNone(foe.status)
        self.assertTrue(_mentions(lines, "'s burn was cured!"))
        # cured by the move: the burn deals no damage at the end of the turn
        self.assertEqual(_lost(g), plain)

        g = _battle(PRIMARINA, SNORLAX)
        foe = _pivot(g)
        foe.status = 'par'
        with _Pinned():
            _turn(g, 'Sparkling Aria', 'Yawn')
        self.assertEqual(foe.status, 'par')               # only a burn is cured


class RampageTests(unittest.TestCase):
    """Outrage, Petal Dance and Thrash lock the user in for two or three turns, then confuse it."""

    def _rampage(self, move, user, t):
        """Play ``move`` until the user is free again: (game, user, turns the lock lasted)."""
        g = _battle(user, REGISTEEL)
        me = _pivot(g, 0)
        turns = 0
        with _Pinned(t):
            while turns == 0 or me.lock_move:
                self.assertLess(turns, 10, '%s is still locked after %d turns' % (move, turns))   # it lasts two or three
                _turn(g, move, 'Defense Curl')
                turns += 1
        return g, me, turns

    @quiet
    def test_it_lasts_two_or_three_turns(self):
        for move, user in RAMPAGES:
            # the draw between two and three turns: up to one half two turns, from one half three
            for t, turns in ((0.05, 2), (0.45, 2), (0.5, 3), (0.95, 3)):
                g, me, lasted = self._rampage(move, user, t)
                self.assertEqual(lasted, turns, (move, t))
                self.assertEqual(me.move_mask, [True, True, True, True], (move, t))

    @quiet
    def test_the_user_is_confused_only_when_it_is_over(self):
        for move, user in RAMPAGES:
            g = _battle(user, REGISTEEL)
            me = _pivot(g, 0)
            with _Pinned(0.5):
                _turn(g, move, 'Defense Curl')
                self.assertEqual(me.lock_move, move)
                self.assertEqual(me.move_mask, [True, False, False, False])
                self.assertEqual(me.vstatus['confusion'], 0, move)      # not while it rampsages
            g, me, turns = self._rampage(move, user, 0.5)               # 0.5: a confusion of three turns
            self.assertGreater(me.vstatus['confusion'], 0, move)


class UproarTests(unittest.TestCase):
    """Uproar locks the user into it for three turns.  While it lasts nobody on the field sleeps:
    it wakes up whoever sleeps, and no sleep takes."""

    @quiet
    def test_it_lasts_three_turns(self):
        g = _battle(EXPLOUD, SLOW_SNORLAX)
        me = _pivot(g, 0)
        with _Pinned():
            for turn in (1, 2):
                lost = _lost(g)
                lines = _turn(g, 'Uproar', 'Defense Curl')
                self.assertTrue(_mentions(lines, 'used Uproar!'))
                self.assertGreater(_lost(g), lost)
                self.assertEqual(me.lock_move, 'Uproar')
                self.assertEqual(me.move_mask, [True, False, False, False])

            lines = _turn(g, 'Uproar', 'Defense Curl')               # the third turn
            self.assertTrue(_mentions(lines, 'used Uproar!'))
        self.assertIsNone(me.lock_move)                             # over: the user chooses freely again
        self.assertEqual(me.move_mask, [True, True, True, True])

    @quiet
    def test_nobody_falls_asleep_while_it_lasts(self):
        # Hypnosis by the slower foe fails on the three turns, on the third one too, although
        # the last Uproar has already landed; on the next turn it works again
        g = _battle(EXPLOUD, EXEGGUTOR)
        me = _pivot(g, 0)
        with _Pinned():
            for turn in (1, 2, 3):
                lines = _turn(g, 'Uproar', 'Hypnosis')
                self.assertTrue(_mentions(lines, 'used Hypnosis!'), turn)
                self.assertIsNone(me.status, turn)
                self.assertTrue(_mentions(lines, 'is kept awake by the uproar!'), turn)

            _turn(g, 'Hyper Voice', 'Hypnosis')
        self.assertEqual(me.status, 'slp')

    @quiet
    def test_it_wakes_up_sleeping_pokemon(self):
        g = _battle(EXPLOUD, BLISSEY)
        foe = _pivot(g)
        foe.status, foe.status_turn = 'slp', 2
        with _Pinned():
            lines = _turn(g, 'Uproar', 'Soft-Boiled')
        self.assertIsNone(foe.status)
        self.assertTrue(_mentions(lines, 'woke up!'))

    @quiet
    def test_even_rest_fails_until_it_is_over(self):
        g = _battle(EXPLOUD, REST_SNORLAX)
        foe = _pivot(g)
        foe.HP = foe.maxHP // 2
        with _Pinned():
            for turn in (1, 2, 3):
                lines = _turn(g, 'Uproar', 'Rest')
                self.assertTrue(_mentions(lines, 'used Rest!'), turn)
                self.assertTrue(_mentions(lines, 'is kept awake by the uproar!'), turn)
                self.assertIsNone(foe.status, turn)                 # no sleep, so no healing either
                self.assertLess(foe.HP, foe.maxHP, turn)

            _turn(g, 'Hyper Voice', 'Rest')
        self.assertEqual(foe.status, 'slp')
        self.assertEqual(foe.HP, foe.maxHP)

    @quiet
    def test_it_is_over_as_soon_as_the_move_fails(self):
        g = _battle(EXPLOUD, BLISSEY)
        me = _pivot(g, 0)
        with _Pinned():
            _turn(g, 'Uproar', 'Soft-Boiled')
            self.assertEqual(me.lock_move, 'Uproar')

            _turn(g, 'Uproar', 'Protect')                           # protected: the user calms down
        self.assertIsNone(me.lock_move)
        self.assertEqual(me.move_mask, [True, True, True, True])
        self.assertEqual(me.vstatus['uproar'], 0)                  # and nobody is kept awake any more


class PainSplitTests(unittest.TestCase):
    """Pain Split leaves both at the average of their HP, rounded down to a whole number, and neither above its
    own maximum.  Until 2026-12-13 the average was a fraction whenever the sum was odd (pending issue 39), and
    the HP of the two stayed floats for the rest of the game."""

    MEW = _mon('Mew', 'Expert Belt', 'Synchronize', ['Pain Split', 'Protect', 'Splash', 'Rest'])         # 404 HP
    SHUCKLE = _mon('Shuckle', 'Expert Belt', 'Sturdy', ['Splash', 'Protect', 'Rest', 'Splash'])          # 244 HP

    def _split(self, mine, its):
        """One round in which Mew, at ``mine`` HP, uses Pain Split on Shuckle at ``its`` HP: the two HP after it."""
        g = _battle(self.MEW, self.SHUCKLE)
        me, foe = _pivot(g, 0), _pivot(g)
        me.HP, foe.HP = mine, its
        with _Pinned():
            _turn(g, 'Pain Split', 'Splash')
        return me.HP, foe.HP

    @quiet
    def test_an_odd_sum_leaves_both_at_the_whole_number_below_the_average(self):
        self.assertEqual(self._split(100, 243), (171, 171))             # the average is 171.5
        self.assertEqual(self._split(243, 244), (243, 243))             # the user is the lower one: 243.5

    @quiet
    def test_the_hp_are_whole_numbers_afterwards(self):
        for mine, its in ((404, 244), (404, 243), (243, 243)):
            for hp in self._split(mine, its):
                self.assertIsInstance(hp, int, (mine, its))

    @quiet
    def test_neither_ends_above_its_own_maximum(self):
        self.assertEqual(self._split(301, 244), (272, 244))             # 272.5 rounded down; Shuckle is full at 244
        self.assertEqual(self._split(404, 243), (323, 244))             # the average 323.5 is above Shuckle's maximum
        self.assertEqual(self._split(404, 244), (324, 244))


class StatusLogTests(unittest.TestCase):
    """A cured status is announced by its name."""

    @quiet
    def test_every_status_has_its_text(self):
        g = _battle(EXPLOUD, BLISSEY)
        foe = _pivot(g)
        for code, text in (('brn', "'s burn was cured!"), ('psn', "'s poison was cured!"),
                           ('tox', "'s poison was cured!"), ('par', "'s paralysis was cured!"),
                           ('slp', 'woke up!'), ('frz', 'thawed out!')):
            foe.status = code
            n = len(g.log.log_text)
            cure_status(g.log, foe, g.env, g.players)
            self.assertIsNone(foe.status, code)
            self.assertTrue(_mentions(g.log.log_text[n:], text), code)

        foe.vstatus['taunt'] = 2
        n = len(g.log.log_text)
        cure_vstatus(g.log, foe, g.env, g.players, 'taunt')
        self.assertTrue(_mentions(g.log.log_text[n:], "'s taunt was cured!"))


class FangMovesTests(unittest.TestCase):
    """Fire Fang, Ice Fang and Thunder Fang: each hit rolls a 10% status and a 10% flinch."""

    @quiet
    def test_each_can_leave_a_status(self):
        for move, status in FANGS:
            g = _battle(GARCHOMP, SLOW_SNORLAX)
            foe = _pivot(g)
            with _Pinned(0.05):                          # both chances succeed
                _turn(g, move, 'Tackle')
            self.assertEqual(foe.status, status, move)

    @quiet
    def test_each_can_make_the_foe_flinch(self):
        for move, status in FANGS:
            g = _battle(GARCHOMP, SLOW_SNORLAX)
            foe = _pivot(g)
            foe.status = 'brn'                          # a status of its own: only the flinch can show
            with _Pinned(0.05):
                lines = _turn(g, move, 'Tackle')
            self.assertEqual(foe.status, 'brn', move)
            self.assertTrue(_mentions(lines, 'flinch'), move)

    @quiet
    def test_without_luck_nothing_happens(self):
        for move, status in FANGS:
            g = _battle(GARCHOMP, SLOW_SNORLAX)
            foe = _pivot(g)
            with _Pinned(0.5):
                lines = _turn(g, move, 'Tackle')
            self.assertIsNone(foe.status, move)
            self.assertFalse(_mentions(lines, 'flinch'), move)

    @quiet
    def test_serene_grace_doubles_the_chance(self):
        for ability, status in (('Serene Grace', 'brn'), ('Run Away', None)):
            dunsparce = _mon('Dunsparce', 'Expert Belt', ability, ['Fire Fang', 'Ice Fang', 'Thunder Fang', 'Glare'])
            g = _battle(dunsparce, SLOW_SNORLAX)
            with _Pinned(0.15):                         # between the chance with and without Serene Grace
                _turn(g, 'Fire Fang', 'Defense Curl')
            self.assertEqual(_pivot(g).status, status, ability)


XATU = _block('Xatu', 'Leftovers', 'Magic Bounce', ['Future Sight', 'Psychic', 'Roost', 'U-turn'])


class FutureSightTests(unittest.TestCase):
    @quiet
    def test_it_can_be_aimed_at_a_pokemon_still_on_its_first_stint(self):
        """``Pokemon.future`` was set only by ``reset()``, which runs when a Pokemon leaves the
        field.  A lead that had never switched had none, so the first Future Sight aimed at
        it ended the game: ``AttributeError: 'Pokemon' object has no attribute 'future'``."""
        g = _battle(_team(), _team(XATU))              # the Magikarp lead faces Xatu from round 1
        with _Pinned():
            lines = _turn(g, 'Splash', 'Future Sight')
        self.assertTrue(_mentions(lines, 'Future Sight'))
        aimed = g.players[0].pkms[0]                   # Turn 0 sets slot attack without crashing or hitting yet (#24)
        self.assertTrue(aimed.alive)
        self.assertIsNotNone(g.env.slot_condition[0]['future'])
        with _Pinned():                                # 2 turns later, Future Sight strikes and knocks out Magikarp
            _turn(g, 'Splash', 'Roost')
            _turn(g, 'Splash', 'Roost')
        self.assertFalse(aimed.alive)
        self.assertIsNone(g.env.slot_condition[0]['future'])


TOXAPEX = _block('Toxapex', 'Leftovers', 'Regenerator', ['Baneful Bunker', 'Scald', 'Recover', 'Toxic'])


class BanefulBunkerTests(unittest.TestCase):
    """The poison of Baneful Bunker against whatever runs into it."""

    @quiet
    def test_a_contact_move_is_blocked_and_poisons_the_attacker(self):
        """The poison was asked for without the environment: ``add_status('psn')`` raised
        ``TypeError: missing 1 required positional argument: 'env'`` and ended the game."""
        g = _battle(_team(), _team(TOXAPEX))
        with _Pinned():
            _turn(g, 'Tackle', 'Baneful Bunker')
        self.assertEqual(_lost(g, 1), 0)                # protected
        self.assertEqual(_pivot(g, 0).status, 'psn')

    @quiet
    def test_a_move_that_keeps_its_distance_is_blocked_and_poisons_nobody(self):
        g = _battle(_team(), _team(TOXAPEX))
        with _Pinned():
            _turn(g, 'Bubble', 'Baneful Bunker')
        self.assertEqual(_lost(g, 1), 0)
        self.assertIsNone(_pivot(g, 0).status)


INCINEROAR = _block('Incineroar', 'Darkinium Z', 'Intimidate', ['Parting Shot', 'Knock Off', 'Flare Blitz', 'Fake Out'])
HURT_SNORLAX = _block('Snorlax', 'Leftovers', 'Thick Fat', ['Body Slam', 'Earthquake', 'Defense Curl', 'Crunch'])


class ZPartingShotTests(unittest.TestCase):
    @quiet
    def test_it_heals_the_replacement_instead_of_ending_the_game(self):
        """The Z effect was stored on the Pokemon itself (``user.slotCondition``), which has no
        such attribute: ``AttributeError: 'Pokemon' object has no attribute 'slotCondition'``.
        It belongs to the side's slot conditions, where the next Pokemon to come in is healed
        and cured, as the rule says.  With issue 41 fixed, Parting Shot also lowers the foe's
        Attack and Special Attack and switches the user out immediately."""
        g = _battle(_team(INCINEROAR, HURT_SNORLAX), _team())
        g.players[0].pkms[1].HP = g.players[0].pkms[1].maxHP // 3       # Snorlax will come in hurt
        g.players[0].pkms[1].status = 'psn'                             # and poisoned
        foe = _pivot(g, 1)
        _hand_in(g, g.players[0].pid, {'type': ActionType.Z_Move, 'item': _pivot(g, 0).move_infos[0]})
        _hand_in(g, g.players[1].pid, _move_action(g.players[1], 'Splash'))
        with _Pinned():
            lines = _play(g, serve=lambda seat: 1)                      # Parting Shot switches Snorlax in at once
        self.assertTrue(_mentions(lines, 'Parting Shot'))
        self.assertEqual((foe.stat_lv['atk'], foe.stat_lv['spa']), (-2, -1))  # Intimidate (-1) + Parting Shot (-1/-1)
        self.assertEqual(_pivot(g, 0).name, 'Snorlax')
        self.assertIsNone(_pivot(g, 0).status)                           # and cured
        self.assertEqual(_lost(g, 0), 0)                                 # healed in full
        self.assertFalse(g.env.get_slotcond(_pivot(g, 0))['heal'])       # slot condition consumed on switch-in


SALAMENCE = _block('Salamence', 'Salamencite', 'Intimidate', ['Dragon Dance', 'Double-Edge', 'Earthquake', 'Roost'])


class MegaEvolutionTests(unittest.TestCase):
    def _mega_and_play(self, g):
        """Player 0 orders a mega evolution with its first move, the foe uses Splash; the turn is played."""
        lead = _pivot(g, 0)
        _hand_in(g, g.players[0].pid, {'type': ActionType.Mega, 'item': lead.move_infos[0]})
        _hand_in(g, g.players[1].pid, _move_action(g.players[1], 'Splash'))
        with _Pinned():
            return _play(g)

    @quiet
    def test_magic_room_does_not_stop_it(self):
        """Magic Room, Klutz and Embargo blank ``item`` for the turn, and ``mega_evolve`` read
        the X or Y off it: ``TypeError: 'NoneType' object is not subscriptable``.  The stone
        is still held (``base_item``), and mega stones are not affected by them."""
        g = _battle(_team(SALAMENCE), _team())
        g.env.pseudo_weather['magicroom'] = 3
        self._mega_and_play(g)
        self.assertEqual(_pivot(g, 0).name, 'Salamence-Mega')

    @quiet
    def test_without_the_stone_the_order_is_played_as_the_plain_move(self):
        """``mega`` is settled when the team is loaded, so a Salamence whose Salamencite was
        knocked off could still be ordered to mega evolve, with the same crash."""
        g = _battle(_team(SALAMENCE), _team())
        lead = _pivot(g, 0)
        lead.item = lead.base_item = None                     # as Knock Off leaves it
        lines = self._mega_and_play(g)
        self.assertEqual(lead.name, 'Salamence')
        self.assertTrue(_mentions(lines, 'Dragon Dance'))
        self.assertEqual(lead.stat_lv['atk'], 1)


if __name__ == '__main__':
    unittest.main()
