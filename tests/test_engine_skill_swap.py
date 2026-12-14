"""Engine tests of Skill Swap.

Run from the repository root::

    python -m unittest tests.test_engine_skill_swap -v

What they guard against: Skill Swap ended the game with "TypeError: can only concatenate
str (not "bool") to str" as soon as one of the two abilities cannot be swapped.  Five games
of an evaluation on other Gen 7 OU teams met it with Battle Bond; no preset team has the
move, so no benchmark or test did.  ``Pokemon.set_ability`` answers ``False`` when it
refuses to change an ability, and the move's code then wrote that ``False`` into the
target's ability.

The move fails and nobody changes when the target's or the user's ability cannot be swapped,
and the game goes on; ordinary abilities are still exchanged.
"""
import unittest

from tests.fixtures import (                                                                         # noqa: F401
                                            FODDER, _battle, _lost, _mentions, _mon, _pivot, _team, _turn, _Pinned,
                                            quiet)

STARMIE = _mon('Starmie', 'Leftovers', 'Natural Cure', ['Skill Swap', 'Scald', 'Thunderbolt', 'Ice Beam'],
               nature='Timid')
UNSWAPPABLE = (('Greninja-Ash', 'Battle Bond'), ('Darmanitan', 'Zen Mode'), ('Aegislash', 'Stance Change'))
WAIT = ['Splash', 'Tackle', 'Growl', 'Rest']


def _swap(sheet_a, sheet_b):
    """One pinned turn in which the lead of player 0 uses Skill Swap and the foe waits.

    Both sheets are whole teams: ``_mon`` makes six alike Pokemon.
    """
    game = _battle(sheet_a, sheet_b)
    with _Pinned():
        lines = _turn(game, 'Skill Swap', 'Splash')
    return game, lines


class SkillSwapTests(unittest.TestCase):
    @quiet
    def test_a_target_whose_ability_cannot_be_swapped_is_left_alone(self):
        for species, ability in UNSWAPPABLE:
            with self.subTest(target=ability):
                game, lines = _swap(STARMIE, _mon(species, 'Leftovers', ability, WAIT))
                self.assertEqual((_pivot(game, 0).ability, _pivot(game, 1).ability), ('Natural Cure', ability))
                self.assertFalse(_mentions(lines, 'ability was changed'))

    @quiet
    def test_a_user_whose_ability_cannot_be_swapped_is_left_alone(self):
        for species, ability in UNSWAPPABLE:
            with self.subTest(user=ability):
                game, lines = _swap(_mon(species, 'Leftovers', ability, ['Skill Swap'] + WAIT[:3]), _team(FODDER))
                self.assertEqual((_pivot(game, 0).ability, _pivot(game, 1).ability), (ability, 'Swift Swim'))
                self.assertFalse(_mentions(lines, 'ability was changed'))

    @quiet
    def test_ordinary_abilities_are_exchanged(self):
        game, lines = _swap(STARMIE, _team(FODDER))
        self.assertEqual((_pivot(game, 0).ability, _pivot(game, 1).ability), ('Swift Swim', 'Natural Cure'))
        self.assertTrue(_mentions(lines, "Starmie 's ability was changed to Swift Swim"))
        self.assertTrue(_mentions(lines, "Magikarp 's ability was changed to Natural Cure"))

    @quiet
    def test_the_game_goes_on_after_a_failed_swap(self):
        game, _ = _swap(STARMIE, _mon('Greninja-Ash', 'Choice Specs', 'Battle Bond', WAIT))
        with _Pinned():
            _turn(game, 'Scald', 'Splash')
        self.assertGreater(_lost(game, 1), 0)
        self.assertEqual((_pivot(game, 0).ability, _pivot(game, 1).ability), ('Natural Cure', 'Battle Bond'))


if __name__ == '__main__':
    unittest.main()
