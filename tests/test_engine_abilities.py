"""Engine tests of abilities that change how a move is resolved or what a Pokemon is: Unaware,
Shield Dust, Multitype, and the list of the abilities Mold Breaker ignores.

Run from the repository root::

    python -m unittest tests.test_engine_abilities -v

What they guard against (all of it was wrong before):

* ``Unaware`` had no effect at all: the second of the two stat calculations of
  ``Utils.use_move`` (the one the move is resolved with) dropped the flag, as it did with
  Mold Breaker.  Unaware ignores the foe's boosts of Attack, Defense, Sp. Atk and Sp. Def,
  nothing else: speed, accuracy and evasion stages count, and so do the Pokemon's own boosts.
* ``Shield Dust`` raised a TypeError as soon as it blocked something: the keyword of the log
  entry was misspelled (``log=`` instead of ``type=``).
* Two names of the list of the abilities Mold Breaker ignores were misspelled (``Multi
  Scale``, ``Pastel Veil ``), so Multiscale and Pastel Veil were never ignored.
* An Arceus holding a Z-crystal could not be built: ``Multitype`` takes its type from plates
  only, but the crystal was looked up in the plate table too (``KeyError: 'Normalium Z'``).
* A Pokemon with Tough Claws, Strong Jaw, Reckless or Mega Launcher that hit itself in
  confusion ended the game: the self-hit has no move flags to read.
* A Ditto with ``Imposter`` never transformed: the engine knew the ability as ``Transposer``.
"""
import contextlib
import io
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from data.pokedex import pokedex                               # noqa: E402
from engine import queries                                      # noqa: E402
from lib.functions import calc_acc_lv, calc_stat_lv             # noqa: E402
from tests.fixtures import (                                    # noqa: E402
    EXCADRILL, _Pinned, _battle, _block, _lost, _mentions, _mon, _pivot, _team, _turn,
    quiet)

EXCADRILL_PLAIN = _mon('Excadrill', 'Leftovers', 'Sand Rush',   # the same Pokemon, no Mold Breaker
                       ['Earthquake', 'Rock Slide', 'Rapid Spin', 'Swords Dance'], nature='Jolly')
QUAGSIRE_MOVES = ['Waterfall', 'Earthquake', 'Toxic', 'Yawn']
QUAGSIRE_UNAWARE = _mon('Quagsire', 'Expert Belt', 'Unaware', QUAGSIRE_MOVES, nature='Relaxed')
QUAGSIRE_PLAIN = _mon('Quagsire', 'Expert Belt', 'Water Absorb', QUAGSIRE_MOVES, nature='Relaxed')
SNORLAX = _mon('Snorlax', 'Expert Belt', 'Thick Fat', ['Body Slam', 'Crunch', 'Yawn', 'Ice Punch'],
               nature='Careful')
MACHAMP = _mon('Machamp', 'Expert Belt', 'Guts', ['Close Combat', 'Ice Punch', 'Knock Off', 'Bullet Punch'])
DUSTOX_MOVES = ['Bug Buzz', 'Sludge Bomb', 'Roost', 'Quiver Dance']
DUSTOX_SHIELD_DUST = _mon('Dustox', 'Expert Belt', 'Shield Dust', DUSTOX_MOVES)
DUSTOX_COMPOUND_EYES = _mon('Dustox', 'Expert Belt', 'Compound Eyes', DUSTOX_MOVES)


def _pangoro(ability):
    """Pangoro with Force Palm: a move whose secondary effect paralyzes (Dustox is no Poison target)."""
    return _mon('Pangoro', 'Expert Belt', ability, ['Force Palm', 'Toxic', 'Drain Punch', 'Bullet Punch'])


def _hit(attacker, defender, move, defender_move, attacker_stages=None, defender_stages=None, t=0.5):
    """HP the defender is below its maximum after one turn in which ``attacker`` uses ``move``.

    ``attacker_stages`` / ``defender_stages``: stat stages set before the turn (e.g. ``{'def': 6}``).
    Both hold items that do not heal, so this is the damage of the move.  The defender is the lead that
    took the move (it may have fainted: another Pokemon is on the field after the turn then).
    """
    g = _battle(attacker, defender)
    for pid, stages in ((0, attacker_stages), (1, defender_stages)):
        if stages:
            _pivot(g, pid).stat_lv.update(stages)
    with _Pinned(t):
        _turn(g, move, defender_move)
    lead = g.players[1].pkms[0]
    return lead.maxHP - lead.HP


class UnawareAttackerTests(unittest.TestCase):
    """An Unaware Pokemon attacks: the foe's Defense / Sp. Def stages do not count."""

    @quiet
    def test_the_targets_defence_boost_is_ignored(self):
        plain = _hit(QUAGSIRE_UNAWARE, SNORLAX, 'Waterfall', 'Yawn')
        self.assertGreater(plain, 0)
        self.assertEqual(_hit(QUAGSIRE_UNAWARE, SNORLAX, 'Waterfall', 'Yawn', defender_stages={'def': 6}), plain)

        # the same Pokemon without Unaware does less against the boosted Defense
        control = _hit(QUAGSIRE_PLAIN, SNORLAX, 'Waterfall', 'Yawn')
        self.assertEqual(control, plain)
        self.assertLess(_hit(QUAGSIRE_PLAIN, SNORLAX, 'Waterfall', 'Yawn', defender_stages={'def': 6}), control)

    @quiet
    def test_the_targets_defence_drop_is_ignored_too(self):
        plain = _hit(QUAGSIRE_UNAWARE, SNORLAX, 'Waterfall', 'Yawn')
        self.assertEqual(_hit(QUAGSIRE_UNAWARE, SNORLAX, 'Waterfall', 'Yawn', defender_stages={'def': -6}), plain)
        self.assertGreater(_hit(QUAGSIRE_PLAIN, SNORLAX, 'Waterfall', 'Yawn', defender_stages={'def': -6}), plain)


class UnawareDefenderTests(unittest.TestCase):
    """An Unaware Pokemon is attacked: the attacker's Attack / Sp. Atk stages do not count."""

    @quiet
    def test_the_attackers_boost_is_ignored(self):
        plain = _hit(MACHAMP, QUAGSIRE_UNAWARE, 'Close Combat', 'Yawn')
        self.assertGreater(plain, 0)
        self.assertEqual(_hit(MACHAMP, QUAGSIRE_UNAWARE, 'Close Combat', 'Yawn', attacker_stages={'atk': 6}), plain)

        # the same Pokemon without Unaware takes more from the boosted attack
        control = _hit(MACHAMP, QUAGSIRE_PLAIN, 'Close Combat', 'Yawn')
        self.assertEqual(control, plain)
        self.assertGreater(_hit(MACHAMP, QUAGSIRE_PLAIN, 'Close Combat', 'Yawn', attacker_stages={'atk': 6}), control)

    @quiet
    def test_the_attackers_drop_is_ignored_too(self):
        plain = _hit(MACHAMP, QUAGSIRE_UNAWARE, 'Close Combat', 'Yawn')
        self.assertGreater(plain, 0)
        self.assertEqual(_hit(MACHAMP, QUAGSIRE_UNAWARE, 'Close Combat', 'Yawn', attacker_stages={'atk': -6}), plain)

        # the same Pokemon without Unaware takes less from the weakened attack
        control = _hit(MACHAMP, QUAGSIRE_PLAIN, 'Close Combat', 'Yawn')
        self.assertEqual(control, plain)
        self.assertLess(_hit(MACHAMP, QUAGSIRE_PLAIN, 'Close Combat', 'Yawn', attacker_stages={'atk': -6}), control)

    @quiet
    def test_its_own_boosts_still_count(self):
        jolteon = _mon('Jolteon', 'Expert Belt', 'Quick Feet', ['Shadow Ball', 'Thunderbolt', 'Pin Missile', 'Dig'],
                       nature='Timid')
        plain = _hit(jolteon, QUAGSIRE_UNAWARE, 'Shadow Ball', 'Yawn')
        self.assertGreater(plain, 0)
        self.assertLess(_hit(jolteon, QUAGSIRE_UNAWARE, 'Shadow Ball', 'Yawn', defender_stages={'spd': 2}), plain)

    @quiet
    def test_mold_breaker_ignores_unaware(self):
        # Mold Breaker: the attacker's boost counts against the Unaware Pokemon ...
        unboosted = _hit(EXCADRILL, QUAGSIRE_UNAWARE, 'Rock Slide', 'Yawn')
        self.assertGreater(unboosted, 0)
        self.assertGreater(_hit(EXCADRILL, QUAGSIRE_UNAWARE, 'Rock Slide', 'Yawn', attacker_stages={'atk': 4}),
                           unboosted)

        # ... while it does not for the same attacker without Mold Breaker
        plain = _hit(EXCADRILL_PLAIN, QUAGSIRE_UNAWARE, 'Rock Slide', 'Yawn')
        self.assertEqual(plain, unboosted)
        self.assertEqual(_hit(EXCADRILL_PLAIN, QUAGSIRE_UNAWARE, 'Rock Slide', 'Yawn', attacker_stages={'atk': 4}),
                         plain)


class UnawareScopeTests(unittest.TestCase):
    """Unaware ignores the four battle stats of the foe, and nothing else."""

    @quiet
    def test_raw_stats_keep_speed_accuracy_and_evasion(self):
        g = _battle(QUAGSIRE_UNAWARE, SNORLAX)
        quagsire = _pivot(g, 0)
        quagsire.stat_lv.update({'atk': 4, 'def': 4, 'spa': 4, 'spd': 4, 'spe': 2, 'accuracy': -1, 'evasion': 2})
        with contextlib.redirect_stdout(io.StringIO()):
            quagsire.calc_stat(g.env, None, raw=True)
        stats = quagsire.stats
        self.assertEqual((quagsire.Atk, quagsire.Def, quagsire.Satk, quagsire.Sdef),
                         (stats['atk'], stats['def'], stats['spa'], stats['spd']))
        self.assertEqual(quagsire.Spe, int(stats['spe'] * 2))                      # stage +2 doubles
        self.assertEqual((quagsire.Acc, quagsire.Eva), (calc_acc_lv(-1), calc_acc_lv(2)))

    @quiet
    def test_an_accuracy_drop_of_this_turn_counts_against_the_foe_of_an_unaware_pokemon(self):
        # Unaware lowers Snorlax's accuracy with Mud-Slap, then Snorlax attacks
        quagsire = _mon('Quagsire', 'Expert Belt', 'Unaware', ['Mud-Slap', 'Waterfall', 'Toxic', 'Yawn'],
                        nature='Timid')
        snorlax = _mon('Snorlax', 'Expert Belt', 'Thick Fat', ['Body Slam', 'Crunch', 'Rest', 'Yawn'], nature='Brave')
        g = _battle(quagsire, snorlax)
        with _Pinned(0.8):           # a sure hit out of one accuracy stage misses; the rest lands
            lines = _turn(g, 'Mud-Slap', 'Body Slam')
        self.assertTrue(_mentions(lines, 'Accuracy fell'))
        self.assertTrue(_mentions(lines, 'avoided the attack'))
        self.assertEqual(_lost(g, 0), 0)              # Body Slam never landed

    @quiet
    def test_a_confusion_self_hit_uses_the_pokemons_own_boosts(self):
        def self_damage(defender, defence_stage):
            g = _battle(MACHAMP, defender)
            machamp = _pivot(g, 0)
            machamp.vstatus['confusion'] = 3
            machamp.stat_lv['def'] = defence_stage
            with _Pinned(0.2):        # it hits itself in confusion
                _turn(g, 'Close Combat', 'Yawn')
            return _lost(g, 0)

        boosted = self_damage(QUAGSIRE_UNAWARE, 6)
        self.assertGreater(boosted, 0)
        self.assertLess(boosted, self_damage(QUAGSIRE_UNAWARE, 0))   # the boosted Defense did count
        self.assertEqual(boosted, self_damage(QUAGSIRE_PLAIN, 6))     # the foe's Unaware changes nothing


class IgnoreListTests(unittest.TestCase):
    """The abilities Mold Breaker ignores: real names, and Multiscale among them."""

    @staticmethod
    def _ignored():
        return queries.MOLD_BREAKER_SEES_THROUGH     # the list the rule asks (engine/queries.py)

    def test_every_ability_of_the_list_exists(self):
        known = set()
        for info in pokedex.values():
            known |= set((info.get('abilities') or {}).values())
        ignored = self._ignored()
        self.assertEqual(sorted(set(ignored) - known), [], 'misspelled abilities in the list Mold Breaker ignores')
        self.assertIn('Multiscale', ignored)
        self.assertIn('Pastel Veil', ignored)

    @quiet
    def test_mold_breaker_ignores_multiscale(self):
        dragonite = _mon('Dragonite', 'Expert Belt', 'Multiscale', ['Dragon Dance', 'Outrage', 'Fire Punch', 'Earthquake'])

        def damage(user):
            g = _battle(user, dragonite)
            with _Pinned():
                _turn(g, 'Rock Slide', 'Dragon Dance')
            return _lost(g)

        half = damage(EXCADRILL_PLAIN)         # Multiscale halves the damage at full HP
        self.assertGreater(half, 0)
        broken = damage(EXCADRILL)
        self.assertGreater(broken, half)
        self.assertAlmostEqual(broken, 2 * half, delta=1)


class ShieldDustTests(unittest.TestCase):
    """Shield Dust blocks the secondary effects of the foe's move without raising an error."""

    @quiet
    def test_the_secondary_effect_is_blocked(self):
        g = _battle(_pangoro('Iron Fist'), DUSTOX_SHIELD_DUST)
        with _Pinned(0.2):            # Force Palm lands and its 30% paralysis would happen
            lines = _turn(g, 'Force Palm', 'Quiver Dance')
        self.assertGreater(_lost(g), 0)                    # the move itself did damage
        self.assertIsNone(_pivot(g).status)
        self.assertTrue(_mentions(lines, 'Shield Dust'))

    @quiet
    def test_without_shield_dust_the_secondary_effect_happens(self):
        g = _battle(_pangoro('Iron Fist'), DUSTOX_COMPOUND_EYES)
        with _Pinned(0.2):
            _turn(g, 'Force Palm', 'Quiver Dance')
        self.assertEqual(_pivot(g).status, 'par')

    @quiet
    def test_mold_breaker_gets_past_shield_dust(self):
        g = _battle(_pangoro('Mold Breaker'), DUSTOX_SHIELD_DUST)
        with _Pinned(0.2):
            lines = _turn(g, 'Force Palm', 'Quiver Dance')
        self.assertEqual(_pivot(g).status, 'par')
        self.assertFalse(_mentions(lines, 'Shield Dust'))

    @quiet
    def test_nothing_is_announced_when_there_is_no_secondary_effect(self):
        g = _battle(_pangoro('Iron Fist'), DUSTOX_SHIELD_DUST)
        with _Pinned(0.2):
            lines = _turn(g, 'Bullet Punch', 'Quiver Dance')
        self.assertGreater(_lost(g), 0)
        self.assertFalse(_mentions(lines, 'Shield Dust'))

    @quiet
    def test_sheer_force_takes_the_secondary_effect_away_first(self):
        nidoking = _mon('Nidoking', 'Expert Belt', 'Sheer Force', ['Ice Beam', 'Earth Power', 'Sludge Wave', 'Flamethrower'])
        g = _battle(nidoking, DUSTOX_SHIELD_DUST)
        with _Pinned(0.2):            # Ice Beam's 10% freeze would happen
            lines = _turn(g, 'Ice Beam', 'Quiver Dance')
        self.assertGreater(_lost(g), 0)
        self.assertIsNone(_pivot(g).status)
        self.assertFalse(_mentions(lines, 'Shield Dust'))


ARCEUS_MOVES = ['Judgment', 'Recover', 'Calm Mind', 'Earth Power']


class ArceusMultitypeTests(unittest.TestCase):
    """Multitype follows the plate in hand; a Z-crystal leaves Arceus a Normal type."""

    @quiet
    def test_it_takes_its_type_from_a_plate_and_keeps_it_with_a_z_crystal(self):
        team = _team(_block('Arceus', 'Normalium Z', 'Multitype', ARCEUS_MOVES),
                     _block('Arceus', 'Pixie Plate', 'Multitype', ARCEUS_MOVES))
        g = _battle(team, _team())
        self.assertEqual(g.players[0].pkms[0].base_attr, ['Normal'])
        self.assertEqual(g.players[0].pkms[1].base_attr, ['Fairy'])


SELF_HIT_READS_FLAGS = ('Tough Claws', 'Strong Jaw', 'Reckless', 'Mega Launcher')


class ConfusionSelfHitTests(unittest.TestCase):
    """The confusion self-hit is resolved as the move ``ConfusionHit``, which has no ``flags``.
    A Pokemon with an ability that reads the flags of the move (Tough Claws, Strong Jaw,
    Reckless, Mega Launcher) ended the game as soon as it hit itself in confusion:
    ``TypeError: argument of type 'NoneType' is not iterable``.  Former PENDING_ISSUES #2."""

    def _self_hit(self, ability):
        """Binacle with that ability (player 0) hits itself in confusion: the HP it lost, the game.
        (The helpers of the mold breaker tests read player 1 by default.)"""
        binacle = _mon('Binacle', 'Expert Belt', ability, ['Slash', 'Protect', 'Harden', 'Growl'])
        g = _battle(binacle, _team())
        _pivot(g, 0).vstatus['confusion'] = 3
        with _Pinned(0.2):            # it hits itself in confusion
            _turn(g, 'Slash', 'Splash')
        return _lost(g, 0), g

    @quiet
    def test_the_abilities_that_read_the_flags_do_not_end_the_game(self):
        for ability in SELF_HIT_READS_FLAGS:
            with self.subTest(ability=ability):
                lost, g = self._self_hit(ability)
                self.assertGreater(lost, 0)                  # it hurt itself in confusion
                with _Pinned():
                    _turn(g, 'Slash', 'Splash')              # and the battle goes on

    @quiet
    def test_tough_claws_does_not_raise_the_self_hit(self):
        # the self-hit is not a contact move, so the ability leaves its damage alone
        self.assertEqual(self._self_hit('Tough Claws')[0], self._self_hit('Sniper')[0])


class ImposterTests(unittest.TestCase):
    """Ditto's Imposter transforms it into the foe as it comes in.  The engine knew the ability
    only as ``Transposer``, a name no Pokemon has (former PENDING_ISSUES #53): a Ditto with the
    real ability never changed, and preset 49 carried the misspelling to match the code."""

    @quiet
    def test_it_transforms_into_the_foe_as_it_comes_in(self):
        ditto = _block('Ditto', 'Choice Scarf', 'Imposter', ['Transform'] * 4)
        g = _battle(_team(ditto), _team())            # against a Magikarp lead
        lead = _pivot(g, 0)
        self.assertEqual(lead.name, 'Magikarp')
        self.assertTrue(lead.transform)
        self.assertEqual(lead.moves, _pivot(g, 1).moves)


if __name__ == '__main__':
    unittest.main()
