"""Engine tests of Emergency Exit.

Run from the repository root::

    python -m unittest tests.test_engine_exit -v

What they guard against: the game ended with "TypeError: '>=' not supported between instances of
'NoneType' and 'int'" as soon as Emergency Exit switched its Pokemon out.  ``Pokemon.damage``
returned nothing then, and the move that dealt the damage compares what it took with zero.  No
preset team has the ability, so no benchmark or test met it.

What the ability does here: a Pokemon that drops below half of its hit points by damage gives way,
to the Pokemon its player sends in, and the game goes on.  It gives way once the move is over (every
hit of a multi-hit move lands on it, and what follows the hit too), not where the damage landed as
it used to (pending issue 104): ``WhenItGivesWay``.  The switch is a request of the turn flow, like
U-turn's (``tests/test_engine_turn.py``, ``EmergencyExitAsARequest``).
"""
import unittest

from tests.test_engine_mold_breaker import _battle, _block, _mentions, _mon, _pivot, _team, _turn, _Pinned, quiet

WAIT = ['Splash', 'Tackle', 'Growl', 'Rest']
SWEEPER = _mon('Mamoswine', 'Leftovers', 'Thick Fat', ['Earthquake', 'Ice Shard', 'Superpower', 'Protect'],
               evs='252 Atk', nature='Adamant')
ESCAPER = _block('Golisopod', 'Leftovers', 'Emergency Exit', ['Splash', 'Flail', 'Bubble', 'First Impression'])
FODDER = _block('Magikarp', 'Leftovers', 'Swift Swim', WAIT)
KICKER = _mon('Hitmonlee', 'Leftovers', 'Limber', ['Triple Kick', 'Protect', 'Rest', 'Splash'])
NUZZLER = _mon('Mamoswine', 'Leftovers', 'Thick Fat', ['Nuzzle', 'Ice Shard', 'Superpower', 'Protect'],
               evs='252 Atk', nature='Adamant')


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


class WhenItGivesWay(unittest.TestCase):
    """Once the move is over, not where the damage landed (pending issue 104): it used to give way in the
    middle of a multi-hit move, and the later hits went on under its name with another Pokemon on the field;
    what followed the hit (a secondary effect) landed after it had left."""

    def _hit(self, user, move):
        """A turn in which ``user``'s ``move`` takes Golisopod below half (it was just above): the lines of
        the turn, Golisopod, and what is on the field of its seat afterwards."""
        with _Pinned():
            game = _battle(user, _team(ESCAPER, FODDER))
            golisopod = _pivot(game, 1)
            golisopod.HP = golisopod.maxHP // 2 + 1                 # the first hit takes it below half
            lines = _turn(game, move, 'Splash')
        return lines, golisopod, _pivot(game, 1)

    @staticmethod
    def _at(lines, part):
        return next(i for i, line in enumerate(lines) if part in line)

    @quiet
    def test_every_hit_of_a_multihit_move_lands_on_it(self):
        lines, golisopod, came_in = self._hit(KICKER, 'Triple Kick')
        lost = [i for i, line in enumerate(lines) if 'Golisopod lost' in line]
        gives_way = self._at(lines, "Golisopod 's Emergency Exit")
        self.assertEqual(len(lost), 3)                                  # three hits, all on it
        self.assertLess(max(lost), gives_way)
        self.assertLess(gives_way, self._at(lines, 'withdrew Golisopod'))
        self.assertNotIn('Hitmonlee', lines[gives_way])                 # the line names the Pokemon with the
        self.assertGreater(golisopod.HP, 0)                             # ability: it used to name its foe
        self.assertEqual(came_in.name, 'Magikarp')

    @quiet
    def test_what_follows_the_hit_lands_on_it_before_it_goes(self):
        lines, golisopod, came_in = self._hit(NUZZLER, 'Nuzzle')
        paralysed = self._at(lines, 'Golisopod was paralysed')
        gives_way = self._at(lines, "Golisopod 's Emergency Exit")
        self.assertLess(paralysed, gives_way)                           # Nuzzle's paralysis, then the ability
        self.assertLess(gives_way, self._at(lines, 'withdrew Golisopod'))
        self.assertEqual(golisopod.status, 'par')
        self.assertIsNone(came_in.status)


if __name__ == '__main__':
    unittest.main()
