"""Engine tests of Mold Breaker, Teravolt and Turboblaze.

Run from the repository root::

    python -m unittest tests.test_engine_mold_breaker -v

Regression tests of a bug seen in battle: Excadrill's (Mold Breaker) Earthquake did
not affect Latias-Mega (Levitate).  ``Utils.use_move`` calculates the stats of both
Pokemon twice; the second calculation switched the target's ability, which the first
one had turned off, back on before the move was checked and resolved.
"""
import contextlib
import io
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from lib.const import ActionType                             # noqa: E402
from main.env import Env                                     # noqa: E402
from tests.test_smart_ai import _sheet, _two_teams, quiet    # noqa: E402


class _Pin(object):
    """Stand-in for the engine's generator: every draw returns ``t``."""

    def __init__(self, t):
        self.t = t

    def uniform(self, a, b):
        return a + (b - a) * self.t

    def random(self):
        return self.t

    def randint(self, a, b):
        return a + int(self.t * (b - a + 1))

    def choice(self, seq):
        return seq[int(self.t * len(seq))]

    def choices(self, population, weights=None, cum_weights=None, k=1):
        out = []
        for _ in range(k):
            x, acc = self.t * float(sum(weights)), 0.0
            for item, w in zip(population, weights):
                acc += w
                if x < acc:
                    out.append(item)
                    break
            else:
                out.append(population[-1])
        return out

    def sample(self, population, k):
        pool = list(population)
        return [pool.pop(int(self.t * len(pool))) for _ in range(k)]


class _Pinned(object):
    """Pin the engine's randomness for a block: the default generator of every battle
    (``Env.default_rng``; a battle that owns its generator, as ``BattleEnv`` gives one, is not
    touched).  Nothing is swapped in the engine's modules any more.

    0.5: moves hit, no critical hit, middle damage roll, secondary effects of a 50%+ chance.
    0.2: the same, plus secondary effects of a 30%+ chance (e.g. Gunk Shot's poison).
    """

    def __init__(self, t=0.5):
        self.t = t

    def __enter__(self):
        self.old = Env.default_rng
        Env.default_rng = _Pin(self.t)
        return self

    def __exit__(self, *exc):
        Env.default_rng = self.old
        return False


def _block(name, item, ability, moves):
    """One Pokemon of the engine's team sheet format."""
    return '%s @ %s\nAbility: %s\nEVs: 252 HP\nAdamant Nature\n%s' % (
        name, item, ability, '\n'.join('- ' + m for m in moves))


FODDER = _block('Magikarp', 'Leftovers', 'Swift Swim', ['Splash', 'Tackle', 'Flail', 'Bubble'])


def _team(*blocks):
    """A team sheet: the given Pokemon, filled up to six with Magikarp."""
    return '\n\n'.join(list(blocks) + [FODDER] * (6 - len(blocks)))


def _battle(sheet_a, sheet_b):
    """The engine's ``Game`` of a battle: hand written teams, leads on the field, round 1 open."""
    return _two_teams(sheet_a, sheet_b).g


def _turn(g, move_a, move_b):
    """Both sides use the move with that name (one turn of ``Game.mainloop``).

    Returns the text lines of the turn.
    """
    for player, name in zip(g.players, (move_a, move_b)):
        pivot = player.get_pivot()
        g.send(player.pid, {'type': ActionType.Common,
                            'item': pivot.move_infos[pivot.moves.index(name)]})
    n = len(g.log.log_text)
    with contextlib.redirect_stdout(io.StringIO()):
        g.utils.step_turn(g, g.env, g.round_players, g.moves)
        g.reset_round()
        g.env.step(g.players, g.log)
        g.utils.finish_turn(g.env, g.players)
    g.Round += 1
    return [line.strip() for line in g.log.log_text[n:] if line.strip()]


def _mentions(lines, part):
    return any(part in line for line in lines)


def _pivot(g, pid=1):
    return g.players[pid].get_pivot()


def _lost(g, pid=1):
    """HP points the active Pokemon of player ``pid`` is below its maximum."""
    pkm = _pivot(g, pid)
    return pkm.maxHP - pkm.HP


def _mon(name, item, ability, moves, evs='252 HP', nature='Adamant'):
    return _sheet(name, item, ability, evs, nature, moves)


EXCADRILL = _mon('Excadrill', 'Leftovers', 'Mold Breaker',
                 ['Earthquake', 'Rock Slide', 'Rapid Spin', 'Swords Dance'], nature='Jolly')
GARCHOMP = _mon('Garchomp', 'Leftovers', 'Rough Skin',
                ['Earthquake', 'Outrage', 'Fire Fang', 'Swords Dance'], nature='Jolly')
LATIAS_MEGA = _mon('Latias-Mega', 'Latiasite', 'Levitate',
                   ['Calm Mind', 'Dragon Pulse', 'Recover', 'Hidden Power [Fire]'],
                   evs='248 HP', nature='Timid')
TORNADUS = _mon('Tornadus', 'Leftovers', 'Prankster', ['Agility', 'Hurricane', 'Focus Blast', 'Taunt'],
                nature='Timid')
GYARADOS_MEGA = _mon('Gyarados-Mega', 'Gyaradosite', 'Mold Breaker',
                     ['Waterfall', 'Crunch', 'Dragon Dance', 'Earthquake'])
VAPOREON = _mon('Vaporeon', 'Expert Belt', 'Water Absorb', ['Wish', 'Scald', 'Ice Beam', 'Protect'],
                nature='Bold')
SNORLAX_IMMUNITY = _mon('Snorlax', 'Leftovers', 'Immunity',
                        ['Body Slam', 'Crunch', 'Yawn', 'Ice Punch'], nature='Careful')
SNORLAX_THICK_FAT = _mon('Snorlax', 'Leftovers', 'Thick Fat',
                         ['Body Slam', 'Crunch', 'Yawn', 'Ice Punch'], nature='Careful')
ELECTIVIRE = _mon('Electivire', 'Expert Belt', 'Motor Drive',
                  ['Thunder Punch', 'Ice Punch', 'Cross Chop', 'Earthquake'])
HEATRAN = _mon('Heatran', 'Expert Belt', 'Flash Fire', ['Flash Cannon', 'Earth Power', 'Protect', 'Toxic'],
               nature='Calm')


def _pangoro(ability):
    return _mon('Pangoro', 'Leftovers', ability, ['Gunk Shot', 'Toxic', 'Drain Punch', 'Parting Shot'])


class MoldBreakerTests(unittest.TestCase):
    """The damaging moves of a Mold Breaker user ignore the target's ability."""

    @quiet
    def test_ground_move_reaches_levitate(self):
        # the reported battle: Excadrill's Earthquake "didn't effect" Latias-Mega
        g = _battle(EXCADRILL, LATIAS_MEGA)
        self.assertEqual(_pivot(g).ability, 'Levitate')
        with _Pinned():
            lines = _turn(g, 'Earthquake', 'Calm Mind')
        self.assertGreater(_lost(g), 0)
        self.assertFalse(_mentions(lines, "didn't effect"))

    @quiet
    def test_levitate_still_blocks_without_mold_breaker(self):
        g = _battle(GARCHOMP, LATIAS_MEGA)
        with _Pinned():
            lines = _turn(g, 'Earthquake', 'Calm Mind')
        self.assertEqual(_lost(g), 0)
        self.assertTrue(_mentions(lines, "didn't effect"))

    @quiet
    def test_type_immunity_is_not_an_ability(self):
        # a pure Flying type stays immune to Earthquake, Mold Breaker or not
        g = _battle(EXCADRILL, TORNADUS)
        with _Pinned():
            lines = _turn(g, 'Earthquake', 'Agility')
        self.assertEqual(_lost(g), 0)
        self.assertTrue(_mentions(lines, "didn't effect"))

    @quiet
    def test_water_absorb_does_not_take_the_move(self):
        g = _battle(GYARADOS_MEGA, VAPOREON)
        with _Pinned():
            lines = _turn(g, 'Waterfall', 'Wish')
        self.assertGreater(_lost(g), 0)
        self.assertFalse(_mentions(lines, 'Water Absorb'))

    @quiet
    def test_ability_is_back_once_the_move_is_over(self):
        g = _battle(EXCADRILL, LATIAS_MEGA)
        excadrill, latias = _pivot(g, 0), _pivot(g)
        excadrill.turn = True
        with contextlib.redirect_stdout(io.StringIO()), _Pinned():
            g.utils.use_move(excadrill, latias, excadrill.move_infos[0], g.env, g.players, True)
        self.assertGreater(latias.maxHP - latias.HP, 0)
        self.assertEqual(latias.ability, 'Levitate')

    @quiet
    def test_ability_is_back_at_the_end_of_the_turn(self):
        # Latias floats: Grassy Terrain must not heal it at the end of a turn in which a Mold
        # Breaker move hit it, even when that move was the last one of the turn
        g = _battle(EXCADRILL, LATIAS_MEGA)
        g.env.set_terrain('grassyterrain', None, g.log)
        with _Pinned():
            lines = _turn(g, 'Earthquake', 'Calm Mind')
        self.assertGreater(_lost(g), 0)
        self.assertFalse(_mentions(lines, 'Grassy Terrain'))

    @quiet
    def test_secondary_effect_of_a_damaging_move_ignores_immunity(self):
        g = _battle(_pangoro('Mold Breaker'), SNORLAX_IMMUNITY)
        with _Pinned(0.2):
            _turn(g, 'Gunk Shot', 'Yawn')
        self.assertEqual(_pivot(g).status, 'psn')

    @quiet
    def test_secondary_effect_without_mold_breaker(self):
        g = _battle(_pangoro('Iron Fist'), SNORLAX_IMMUNITY)
        with _Pinned(0.2):
            _turn(g, 'Gunk Shot', 'Yawn')
        self.assertIsNone(_pivot(g).status)

    @quiet
    def test_status_moves_do_not_ignore_the_ability(self):
        # Mold Breaker applies to damaging moves only: Toxic still fails against Immunity ...
        g = _battle(_pangoro('Mold Breaker'), SNORLAX_IMMUNITY)
        with _Pinned():
            _turn(g, 'Toxic', 'Yawn')
        self.assertIsNone(_pivot(g).status)

        # ... while it poisons a target whose ability does not protect it
        g = _battle(_pangoro('Mold Breaker'), SNORLAX_THICK_FAT)
        with _Pinned():
            _turn(g, 'Toxic', 'Yawn')
        self.assertEqual(_pivot(g).status, 'tox')

    @quiet
    def test_recalculated_stats_keep_the_ability_off(self):
        g = _battle(EXCADRILL, LATIAS_MEGA)
        latias = _pivot(g)
        with contextlib.redirect_stdout(io.StringIO()):
            latias.calc_stat(g.env, None, moldbreak=True)
            self.assertIsNone(latias.ability)
            latias.calc_stat(g.env, None, moldbreak=True)       # use_move calculates twice
            self.assertIsNone(latias.ability)
            latias.calc_stat(g.env, None)
        self.assertEqual(latias.ability, 'Levitate')


class SiblingAbilityTests(unittest.TestCase):
    """Teravolt and Turboblaze work like Mold Breaker."""

    @quiet
    def test_teravolt_ignores_motor_drive(self):
        zekrom = _mon('Zekrom', 'Leftovers', 'Teravolt', ['Fusion Bolt', 'Bolt Strike', 'Dragon Claw', 'Outrage'])
        g = _battle(zekrom, ELECTIVIRE)
        with _Pinned():
            _turn(g, 'Fusion Bolt', 'Thunder Punch')
        self.assertGreater(_lost(g), 0)
        self.assertEqual(_pivot(g).stat_lv['spe'], 0)

    @quiet
    def test_motor_drive_without_teravolt(self):
        jolteon = _mon('Jolteon', 'Expert Belt', 'Quick Feet',
                       ['Thunderbolt', 'Shadow Ball', 'Hyper Beam', 'Pin Missile'], nature='Timid')
        g = _battle(jolteon, ELECTIVIRE)
        with _Pinned():
            _turn(g, 'Thunderbolt', 'Thunder Punch')
        self.assertEqual(_lost(g), 0)
        self.assertEqual(_pivot(g).stat_lv['spe'], 1)

    @quiet
    def test_turboblaze_ignores_flash_fire(self):
        reshiram = _mon('Reshiram', 'Leftovers', 'Turboblaze',
                        ['Blue Flare', 'Dragon Pulse', 'Focus Blast', 'Flamethrower'], nature='Modest')
        g = _battle(reshiram, HEATRAN)
        with _Pinned():
            _turn(g, 'Flamethrower', 'Flash Cannon')
        self.assertGreater(_lost(g), 0)
        self.assertFalse(_pivot(g).flash_fire)

    @quiet
    def test_flash_fire_without_turboblaze(self):
        charizard = _mon('Charizard', 'Leftovers', 'Blaze',
                         ['Flamethrower', 'Air Slash', 'Focus Blast', 'Dragon Pulse'], nature='Modest')
        g = _battle(charizard, HEATRAN)
        with _Pinned():
            _turn(g, 'Flamethrower', 'Flash Cannon')
        self.assertEqual(_lost(g), 0)
        self.assertTrue(_pivot(g).flash_fire)


AMPHAROS_MEGA = _block('Ampharos-Mega', 'Ampharosite', 'Mold Breaker',
                       ['Volt Switch', 'Thunderbolt', 'Dragon Pulse', 'Focus Blast'])
GARDEVOIR_TRACE = _block('Gardevoir', 'Leftovers', 'Trace', ['Moonblast', 'Psychic', 'Calm Mind', 'Protect'])
GYARADOS_INTIMIDATE = _block('Gyarados', 'Leftovers', 'Intimidate',
                             ['Waterfall', 'Crunch', 'Dragon Dance', 'Earthquake'])
METAGROSS_CLEAR_BODY = _mon('Metagross-Mega', 'Metagrossite', 'Clear Body',
                            ['Calm Mind', 'Zen Headbutt', 'Meteor Mash', 'Earthquake'])


def _replaced_by_slot_1(g):
    """Make forced / pivot switches bring in slot 1 (what ``Game.call_switch`` asks the player for)."""
    def call_switch(player):
        g.utils.check_switch(g.env, [player, g.players[1 - player.pid]],
                             [{'type': ActionType.Switch, 'item': 1}, None], check=False)
    g.call_switch = call_switch


class AfterPivotTests(unittest.TestCase):
    """Once the move of a Mold Breaker user is over, the foe has its real ability back."""

    @quiet
    def test_trace_copies_the_ability_mold_breaker_ignored(self):
        g = _battle(_team(AMPHAROS_MEGA, GARDEVOIR_TRACE), LATIAS_MEGA)
        _replaced_by_slot_1(g)
        with _Pinned():
            _turn(g, 'Volt Switch', 'Calm Mind')
        self.assertGreater(_lost(g), 0)                         # Levitate did not block it
        self.assertEqual((g.players[0].pivot, _pivot(g).ability), (1, 'Levitate'))
        self.assertEqual(g.players[0].pkms[1].current_ability, 'Levitate')   # what Trace copied

    @quiet
    def test_foe_is_shown_with_its_real_ability_while_the_replacement_is_chosen(self):
        g = _battle(_team(AMPHAROS_MEGA, GARDEVOIR_TRACE), LATIAS_MEGA)
        _pivot(g).ability_revealed = True
        shown = []

        def call_switch(player):               # the observation the switching player decides on
            shown.append(g.get_state(player.pid)['foe_team']['pkms'][g.players[1 - player.pid].pivot])
            g.utils.check_switch(g.env, [player, g.players[1 - player.pid]],
                                 [{'type': ActionType.Switch, 'item': 1}, None], check=False)
        g.call_switch = call_switch
        with _Pinned():
            _turn(g, 'Volt Switch', 'Calm Mind')
        self.assertEqual([foe['ability'] for foe in shown], ['Levitate'])

    @quiet
    def test_intimidate_of_the_replacement_meets_clear_body(self):
        # Volt Switch: Mega Ampharos' move ignored Clear Body, Gyarados' Intimidate must not
        g = _battle(_team(AMPHAROS_MEGA, GYARADOS_INTIMIDATE), METAGROSS_CLEAR_BODY)
        _replaced_by_slot_1(g)
        with _Pinned():
            _turn(g, 'Volt Switch', 'Calm Mind')
        self.assertGreater(_lost(g), 0)
        self.assertEqual(g.players[0].pivot, 1)
        self.assertEqual(_pivot(g).stat_lv['atk'], 0)

    @quiet
    def test_intimidate_after_a_red_card_switch(self):
        # Red Card: the Mold Breaker user is forced out after its move
        excadrill = _block('Excadrill', 'Red Card', 'Mold Breaker',
                           ['Rock Slide', 'Rapid Spin', 'Swords Dance', 'Earthquake'])
        metagross = _mon('Metagross-Mega', 'Red Card', 'Clear Body',
                         ['Calm Mind', 'Zen Headbutt', 'Meteor Mash', 'Earthquake'])
        g = _battle(_team(excadrill, GYARADOS_INTIMIDATE), metagross)
        _replaced_by_slot_1(g)
        with _Pinned():
            _turn(g, 'Rock Slide', 'Calm Mind')
        self.assertGreater(_lost(g), 0)
        self.assertEqual(g.players[0].pivot, 1)
        self.assertEqual(_pivot(g).stat_lv['atk'], 0)


class SuctionCupsTests(unittest.TestCase):
    """Forced switching moves of a Mold Breaker user get past Suction Cups."""

    @quiet
    def test_circle_throw_forces_out_suction_cups(self):
        octillery = _mon('Octillery', 'Leftovers', 'Suction Cups', ['Rest', 'Octazooka', 'Ice Beam', 'Fire Blast'])
        for ability, forced_out in (('Mold Breaker', True), ('Iron Fist', False)):
            g = _battle(_mon('Pangoro', 'Leftovers', ability, ['Circle Throw', 'Gunk Shot', 'Toxic', 'Drain Punch']),
                        octillery)
            _replaced_by_slot_1(g)
            with _Pinned():
                _turn(g, 'Circle Throw', 'Rest')
            self.assertEqual(g.players[1].pivot == 1, forced_out, ability)


if __name__ == '__main__':
    unittest.main()
