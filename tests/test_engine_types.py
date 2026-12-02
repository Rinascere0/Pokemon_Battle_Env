"""Engine tests of a Pokemon's types against the dex's.

Run from the repository root::

    python -m unittest tests.test_engine_types -v

What they guard against: once a Pokemon had switched out, its types were the dex's own list
(``Pokemon.reset`` gave it ``base_attr``).  Trick-or-Treat and Forest's Curse add a type to
that list and Burn Up removes one from it, so the dex changed with the Pokemon, and every
Pokemon of that species built afterwards in the same process started with the other types.
No preset team has any of the three moves, so no benchmark or test met it.
"""
import contextlib
import io
import unittest

from data.pokedex import pokedex
from lib.const import ActionType
from ai.smart_ai.sim import NullLog
from engine.mon import change_type
from tests.test_engine_mold_breaker import _battle, _block, _mon, _pivot, _team, _Pinned, quiet

WAIT = ['Splash', 'Tackle', 'Growl', 'Rest']
GENGAR = _mon('Gengar', 'Leftovers', 'Levitate', ['Trick-or-Treat', 'Splash', 'Tackle', 'Growl'])
MOLTRES = _mon('Moltres', 'Leftovers', 'Pressure', ['Burn Up', 'Splash', 'Tackle', 'Growl'], nature='Timid')
SLOWBRO = _block('Slowbro', 'Leftovers', 'Oblivious', WAIT)
SLOWBRO_TYPES = ['Water', 'Psychic']
VOLCARONA = _block('Volcarona', 'Leftovers', 'Flame Body', WAIT)


def _dex_types(name):
    return pokedex[name.lower()]['types']


def _turn(game, action_a, action_b):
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


def _that_switched_out(sheet_a, sheet_b, pid):
    """The lead of side ``pid`` of a battle, after it gave way to the next Pokemon of its team:
    the state in which ``reset`` handed it the dex's list of types."""
    game = _battle(sheet_a, sheet_b)
    pkm = _pivot(game, pid)
    _turn(game, 'Splash', 1) if pid == 1 else _turn(game, 1, 'Splash')
    assert not pkm.switch_on and pkm is not _pivot(game, pid)
    return pkm


class TheDexKeepsItsTypes(unittest.TestCase):
    @quiet
    def test_a_pokemon_that_switched_out_owns_its_types(self):
        with _Pinned():
            pkm = _that_switched_out(GENGAR, _team(SLOWBRO), 1)
        self.assertEqual(pkm.attr, pkm.base_attr)
        self.assertIsNot(pkm.attr, pkm.base_attr)

    @quiet
    def test_a_type_added_stays_with_that_pokemon(self):
        with _Pinned():
            pkm = _that_switched_out(GENGAR, _team(SLOWBRO), 1)
            dex = _dex_types('Slowbro')
            change_type(NullLog(), pkm, None, None, 'Ghost', add=True)     # a type list is all it touches
            self.assertEqual(pkm.attr, SLOWBRO_TYPES + ['Ghost'])
            self.assertEqual(dex, SLOWBRO_TYPES)
            later = _battle(GENGAR, _team(SLOWBRO))
            self.assertEqual([mon.attr for mon in later.players[1].pkms if mon.name == 'Slowbro'], [SLOWBRO_TYPES])

    @quiet
    def test_a_type_removed_stays_with_that_pokemon(self):
        with _Pinned():
            pkm = _that_switched_out(MOLTRES, _team(SLOWBRO), 0)
            dex = _dex_types('Moltres')
            change_type(NullLog(), pkm, None, None, 'Fire', add=-1)
            self.assertEqual(pkm.attr, ['Flying'])
            self.assertEqual(dex, ['Fire', 'Flying'])
            later = _battle(MOLTRES, _team(SLOWBRO))
            self.assertEqual([mon.attr for mon in later.players[0].pkms], [['Fire', 'Flying']] * 6)


class InBattle(unittest.TestCase):
    @quiet
    def test_trick_or_treat_on_a_pokemon_that_came_back_changes_it_only(self):
        dex = _dex_types('Slowbro')
        self.addCleanup(dex.__setitem__, slice(None), SLOWBRO_TYPES)      # should the dex change after all
        with _Pinned():
            game = _battle(GENGAR, _team(SLOWBRO))
            slowbro = _pivot(game, 1)
            _turn(game, 'Splash', 1)                                     # Slowbro gives way to a Magikarp
            _turn(game, 'Splash', 0)                                     # ... and comes back
            self.assertIs(_pivot(game, 1), slowbro)
            lines = _turn(game, 'Trick-or-Treat', 'Splash')
            self.assertEqual(slowbro.attr, SLOWBRO_TYPES + ['Ghost'])
            self.assertTrue(any('Slowbro' in line and 'Ghost' in line for line in lines))
            self.assertEqual(_dex_types('Slowbro'), SLOWBRO_TYPES)

            later = _battle(GENGAR, _team(SLOWBRO))
            self.assertEqual(_pivot(later, 1).attr, SLOWBRO_TYPES)

    @quiet
    def test_burn_up_by_a_pokemon_that_came_back_changes_it_only(self):
        dex = _dex_types('Moltres')
        self.addCleanup(dex.__setitem__, slice(None), ['Fire', 'Flying'])
        with _Pinned():
            game = _battle(MOLTRES, _team(VOLCARONA))
            moltres = _pivot(game, 0)
            _turn(game, 1, 'Splash')                                     # Moltres gives way to another one
            _turn(game, 0, 'Splash')                                     # ... and comes back
            self.assertIs(_pivot(game, 0), moltres)
            _turn(game, 'Burn Up', 'Splash')
            self.assertEqual(moltres.attr, ['Flying'])
            self.assertEqual(_dex_types('Moltres'), ['Fire', 'Flying'])
            self.assertEqual(_pivot(game, 1).attr, ['Bug', 'Fire'])


if __name__ == '__main__':
    unittest.main()
