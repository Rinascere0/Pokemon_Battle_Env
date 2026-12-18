"""Engine tests of the generator and the outlet of a battle (phase 1a of the architecture refactor).

Run from the repository root::

    python -m unittest tests.test_engine_rng -v

What they guard.  The engine draws its random numbers from ``Env.rng`` and reports through
``Env.outlet`` of the battle it plays.  Before, it drew from the module level ``random`` of its
own modules and printed: a battle that had to own its draws (``BattleEnv``) and the simulations
of the Smart AI swapped those modules while the engine ran for them, so two battles could not
run at the same time in one process, and a test fixed the randomness by swapping modules too.
The last test keeps a draw or a print on the module level out of the engine, outside the few
places named in it.
"""
import ast
import os
import random
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from engine.env import Env                                       # noqa: E402
from tests.battle_steps import round_of                         # noqa: E402
from tests.fixtures import _battle, _mon, _pivot                  # noqa: E402
from tests.test_engine_moves import _move_action               # noqa: E402
from tests.fixtures import quiet                               # noqa: E402

# both take a few hits without going down: what four turns of the battle below need
STEELIX = _mon('Steelix', 'Leftovers', 'Sturdy', ['Earthquake', 'Iron Head', 'Protect', 'Toxic'])
BLASTOISE = _mon('Blastoise', 'Leftovers', 'Torrent', ['Surf', 'Ice Beam', 'Protect', 'Rest'])
TURNS = (('Iron Head', 'Ice Beam'),) * 4
MODULE_RANDOM = random                      # the module every engine module imports
# where a draw is still the module's own, on purpose: before a battle exists (a Pokemon is built,
# the tier and the opponent of a game are drawn) or the player's own (a built-in AI picks a move)
MODULE_DRAWS = {
    'engine/pokemon.py': ('__init__',),
    'session/game.py': ('genius_style', 'net_model', 'search_player'),   # the opponent of a game: its character, the network of
                                                                         # level "net", or the seed pair of the search levels
    'ai/players.py': ('gen_action', 'gen_switch', 'gen_move'),
    'session/match.py': ('deal_tier',),           # the tier of a game, drawn there since stage 4c of the refactor
}
# the engine's files, and where the tier of a game is dealt (a draw before a battle exists, on purpose); with them
# the rule layer of stage 5 (engine/hooks.py, data/dex.py, engine/effects/, engine/rules/...: registries and numbers
# today, the handlers of the rules from batch 5b on), listed by tools/rule_names.py
import tools.rule_names as rule_names                                 # noqa: E402
ENGINE_FILES = ('engine/env.py', 'engine/utils.py', 'engine/pokemon.py', 'session/game.py', 'ai/players.py',
                'session/match.py') + tuple(rule_names.layer_files(ROOT))
DRAW = ('choice', 'choices', 'randint', 'uniform', 'random', 'sample', 'shuffle', 'randrange')


def _turn(g, move_a, move_b):
    """One round of a game with both sides using the move of that name, played by the flow
    (``round_of``); the engine's reports are not swallowed."""
    round_of(g, [_move_action(player, name) for player, name in zip(g.players, (move_a, move_b))])


def _picture(g):
    """What four turns did: the HP and status of the two leads, the texts, and where the generator is."""
    leads = tuple((_pivot(g, pid).HP, _pivot(g, pid).status, dict(_pivot(g, pid).vstatus)) for pid in (0, 1))
    return leads, tuple(g.log.log_text), g.env.rng.getstate()


def _function_of(source, funcs, line):
    """The innermost function of a module that holds ``line`` (``None`` at the module level).

    A function holds the line when it starts before it, is indented less than it, and (where the
    interpreter knows ``end_lineno``, 3.8 and later) has not ended yet; of those that do, the one
    that starts last and is indented most is the innermost.
    """
    text = source[line - 1]
    indent = len(text) - len(text.lstrip())
    holders = [node for node in funcs if node.lineno <= line and node.col_offset < indent
               and getattr(node, 'end_lineno', line) >= line]
    return max(holders, key=lambda node: (node.lineno, node.col_offset)).name if holders else None


class OutletTests(unittest.TestCase):

    def test_a_battle_without_them_has_the_module_s_random_and_the_builtin_print(self):
        env = Env()
        self.assertIs(env.rng, MODULE_RANDOM)
        self.assertIs(env.outlet, print)

    def test_they_are_set_on_one_battle_and_survive_its_reset(self):
        mine, silent = random.Random(1), lambda *args: None
        env, other = Env(), Env()
        env.rng, env.outlet = mine, silent
        env.reset()
        self.assertIs(env.rng, mine)
        self.assertIs(env.outlet, silent)
        self.assertIs(other.rng, MODULE_RANDOM)
        self.assertIs(other.outlet, print)

    @quiet
    def test_the_engine_reports_through_the_outlet_of_its_battle(self):
        g = _battle(STEELIX, BLASTOISE)
        reports = []

        def report(*args):                                   # the engine's print takes several arguments
            reports.append(args[0] if len(args) == 1 else args)
        g.env.outlet = report
        _turn(g, *TURNS[0])                                   # the engine reports through it ('end turn')
        self.assertIn('end turn', reports)
        self.assertIs(_battle(STEELIX, BLASTOISE).env.outlet, print)    # another battle is not affected


class DrawTests(unittest.TestCase):

    @quiet
    def test_the_engine_draws_from_the_generator_of_its_battle_and_from_nothing_else(self):
        g = _battle(STEELIX, BLASTOISE)
        g.env.rng = random.Random(4)
        world, mine = MODULE_RANDOM.getstate(), g.env.rng.getstate()
        _turn(g, *TURNS[0])
        self.assertEqual(MODULE_RANDOM.getstate(), world)         # not one draw of it
        self.assertNotEqual(g.env.rng.getstate(), mine)           # and the battle went on

    @quiet
    def test_a_battle_without_a_generator_draws_from_the_module_s_random(self):
        g = _battle(STEELIX, BLASTOISE)
        world = MODULE_RANDOM.getstate()
        _turn(g, *TURNS[0])
        self.assertNotEqual(MODULE_RANDOM.getstate(), world)      # as every battle did before

    @quiet
    def test_two_battles_played_side_by_side_are_the_battles_played_alone(self):
        # the same teams and the same seed: ``side`` takes its turns between those of another
        # battle, ``alone`` plays by itself; ``other`` is the other battle, with another seed
        side, other, alone = (_battle(STEELIX, BLASTOISE) for _ in range(3))
        for g in (side, alone):
            g.env.rng = random.Random(9)
        other.env.rng = random.Random(10)
        for moves in TURNS:
            _turn(side, *moves)
            _turn(other, *moves)
            _turn(alone, *moves)
        self.assertEqual(_picture(side), _picture(alone))
        self.assertNotEqual(_picture(other)[2], _picture(alone)[2])

    @quiet
    def test_the_module_s_random_plays_no_part_in_a_battle_with_its_own_generator(self):
        # a battle that owns its generator is the same whatever the module's generator does meanwhile
        side, alone = _battle(STEELIX, BLASTOISE), _battle(STEELIX, BLASTOISE)
        for g in (side, alone):
            g.env.rng = random.Random(12)
        for moves in TURNS:
            MODULE_RANDOM.random()                              # somebody else in the process draws
            _turn(side, *moves)
            MODULE_RANDOM.random()
            _turn(alone, *moves)
        self.assertEqual(_picture(side), _picture(alone))


class SourceTests(unittest.TestCase):
    """What is left of the module level in the engine's files: nothing but the places named above."""

    def test_nothing_in_the_engine_draws_or_prints_on_the_module_level(self):
        found = []
        for rel in ENGINE_FILES:
            with open(os.path.join(ROOT, rel), encoding='utf-8') as handle:
                source = handle.read()
            lines = source.split('\n')
            tree = ast.parse(source)
            funcs = [node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)]
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                func = node.func
                drawing = (isinstance(func, ast.Attribute) and func.attr in DRAW
                           and isinstance(func.value, ast.Name) and func.value.id == 'random')
                printing = isinstance(func, ast.Name) and func.id == 'print'
                if not (drawing or printing):
                    continue
                owner = _function_of(lines, funcs, node.lineno)
                if not (drawing and owner in MODULE_DRAWS.get(rel, ())):
                    found.append('%s:%d %s()' % (rel, node.lineno, func.attr if drawing else 'print'))
        self.assertEqual(found, [])


if __name__ == '__main__':
    unittest.main()
