"""Engine tests of Emergency Exit.

Run from the repository root::

    python -m unittest tests.test_engine_exit -v

What they guard against: the game ended with "TypeError: '>=' not supported between instances of
'NoneType' and 'int'" as soon as Emergency Exit switched its Pokemon out.  ``Pokemon.damage``
returned nothing then, and the move that dealt the damage compares what it took with zero.  No
preset team has the ability, so no benchmark or test met it.

What the ability does here: a Pokemon that drops below half of its hit points by damage gives way
at once, to the Pokemon its player sends in, and the game goes on.  (By the rules it gives way
once the move's effects are over: that is another matter, ``docs/PENDING_ISSUES.md``.)
"""
import unittest

from tests.test_engine_mold_breaker import _battle, _block, _mentions, _mon, _pivot, _team, _turn, _Pinned, quiet

WAIT = ['Splash', 'Tackle', 'Growl', 'Rest']
SWEEPER = _mon('Mamoswine', 'Leftovers', 'Thick Fat', ['Earthquake', 'Ice Shard', 'Superpower', 'Protect'],
               evs='252 Atk', nature='Adamant')
ESCAPER = _block('Golisopod', 'Leftovers', 'Emergency Exit', ['Splash', 'Flail', 'Bubble', 'First Impression'])
FODDER = _block('Magikarp', 'Leftovers', 'Swift Swim', WAIT)


class EmergencyExitTests(unittest.TestCase):

    @quiet
    def test_the_game_goes_on_when_the_pokemon_gives_way(self):
        with _Pinned():
            game = _battle(SWEEPER, _team(ESCAPER, FODDER))
            _pivot(game, 1).HP = 250                                 # the hit takes it below half
            lines = _turn(game, 'Earthquake', 'Splash')
            self.assertTrue(_mentions(lines, 'Emergency Exit'))
            self.assertIsNot(_pivot(game, 1), game.players[1].pkms[0])     # it gave way: a Magikarp is on the field
            self.assertEqual(_pivot(game, 1).name, 'Magikarp')
            self.assertIsNone(game.log.loser)                             # ... and nobody lost
            _turn(game, 'Ice Shard', 'Splash')                            # the game goes on
            self.assertIsNone(game.log.loser)

    @quiet
    def test_it_gives_way_only_when_the_hit_takes_it_below_half(self):
        with _Pinned():
            game = _battle(SWEEPER, _team(ESCAPER, FODDER))
            lines = _turn(game, 'Earthquake', 'Splash')              # at full health: it stays
            self.assertEqual(_pivot(game, 1).name, 'Golisopod')
            self.assertFalse(_mentions(lines, 'Emergency Exit'))
            self.assertGreater(_pivot(game, 1).HP, _pivot(game, 1).maxHP / 2)

    @quiet
    def test_the_damage_is_what_the_move_took(self):
        with _Pinned():
            game = _battle(SWEEPER, _team(ESCAPER, FODDER))
            golisopod = _pivot(game, 1)
            golisopod.HP = 250
            _turn(game, 'Earthquake', 'Splash')
            self.assertLess(golisopod.HP, golisopod.maxHP / 2)                # below half, as the ability asks
            self.assertGreater(golisopod.HP, 0)


if __name__ == '__main__':
    unittest.main()
