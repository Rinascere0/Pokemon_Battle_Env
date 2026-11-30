"""Engine tests of Gastro Acid.

Run from the repository root::

    python -m unittest tests.test_engine_gastro_acid -v

What they guard against: Gastro Acid ended the game with "TypeError: can only concatenate
str (not "NoneType") to str" as soon as it suppressed an ability.  A suppressed ability has
no name, and the log line of a changed ability expects one.  No preset team has the move, so
no benchmark or test met it.

What the move does here: the target's ability is turned off until it switches out, an ability
that cannot be suppressed (Battle Bond, Stance Change, ...) is left alone, and the game goes on.
Trace of a suppressed ability does not end the game either: the log line that names the traced
ability expects a name as well.
"""
import contextlib
import io
import unittest

from lib.const import ActionType
from tests.test_engine_mold_breaker import _block, _battle, _lost, _mentions, _mon, _pivot, _team, _turn, _Pinned, quiet

WAIT = ['Splash', 'Tackle', 'Growl', 'Rest']
MEW = _mon('Mew', 'Leftovers', 'Synchronize', ['Gastro Acid', 'Earthquake', 'Splash', 'Recover'], nature='Timid')
FLYGON = _block('Flygon', 'Leftovers', 'Levitate', WAIT)
RALTS = _block('Ralts', 'Focus Sash', 'Trace', WAIT)
UNSUPPRESSABLE = (('Greninja-Ash', 'Battle Bond'), ('Aegislash', 'Stance Change'))


def _step(game, action_a, action_b):
    """One pinned turn; for each side a move of that name, or (an int) a switch to that place of the team."""
    for player, action in zip(game.players, (action_a, action_b)):
        if isinstance(action, int):
            action = {'type': ActionType.Switch, 'item': action}
        else:
            pivot = player.get_pivot()
            action = {'type': ActionType.Common, 'item': pivot.move_infos[pivot.moves.index(action)]}
        game.send(player.pid, action)
    with contextlib.redirect_stdout(io.StringIO()):
        game.utils.step_turn(game, game.env, game.round_players, game.moves)
        game.reset_round()
        game.env.step(game.players, game.log)
        game.utils.finish_turn(game.env, game.players)
    game.Round += 1
    return [line.strip() for line in game.log.log_text if line.strip()]


class GastroAcidTests(unittest.TestCase):
    @quiet
    def test_it_turns_the_targets_ability_off(self):
        with _Pinned():
            control = _battle(MEW, _team(FLYGON))
            _turn(control, 'Splash', 'Splash')
            _turn(control, 'Earthquake', 'Splash')
            self.assertEqual(_lost(control, 1), 0)                    # Levitate keeps Earthquake off, as always

            game = _battle(MEW, _team(FLYGON))
            lines = _turn(game, 'Gastro Acid', 'Splash')
            self.assertEqual(_pivot(game, 1).ability, None)
            self.assertTrue(_mentions(lines, "Flygon 's ability was suppressed"))
            _turn(game, 'Earthquake', 'Splash')
            self.assertGreater(_lost(game, 1), 0)

    @quiet
    def test_the_suppression_ends_when_the_target_switches_out(self):
        with _Pinned():
            game = _battle(MEW, _team(FLYGON))
            _turn(game, 'Gastro Acid', 'Splash')
            _step(game, 'Splash', 1)                                 # Flygon gives way to a Magikarp
            _step(game, 'Splash', 0)                                 # and comes back
            self.assertEqual(_pivot(game, 1).ability, 'Levitate')
            _turn(game, 'Earthquake', 'Splash')
            self.assertEqual(_lost(game, 1), 0)

    @quiet
    def test_trace_of_a_suppressed_ability_does_not_end_the_game(self):
        with _Pinned():
            game = _battle(_team(_block('Mew', 'Leftovers', 'Synchronize', ['Gastro Acid', 'Splash', 'Growl', 'Recover']),
                                       RALTS), _team(FLYGON))
            _turn(game, 'Gastro Acid', 'Splash')
            lines = _step(game, 1, 'Splash')                         # Ralts comes in and traces
            self.assertEqual(_pivot(game, 0).ability, None)          # it traced an ability that is off
            self.assertTrue(_mentions(lines, "traced the opponent's ability, but it is suppressed"))
            lines = _turn(game, 'Tackle', 'Splash')                  # the game goes on
            self.assertTrue(_mentions(lines, 'Ralts used Tackle'))

    @quiet
    def test_an_ability_that_cannot_be_suppressed_is_left_alone(self):
        for species, ability in UNSUPPRESSABLE:
            with self.subTest(target=ability):
                with _Pinned():
                    game = _battle(MEW, _mon(species, 'Leftovers', ability, WAIT))
                    lines = _turn(game, 'Gastro Acid', 'Splash')
                    self.assertEqual(_pivot(game, 1).ability, ability)
                    self.assertFalse(_mentions(lines, 'ability was suppressed'))
                    _turn(game, 'Earthquake', 'Splash')             # the game goes on
                    self.assertGreater(_lost(game, 1), 0)


if __name__ == '__main__':
    unittest.main()
