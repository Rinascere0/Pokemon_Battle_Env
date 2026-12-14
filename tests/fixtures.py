"""Shared test fixtures the test modules import instead of importing each other.

Every ``tests/test_*.py`` that only wanted a helper of another test module now takes it from here,
so one module's own tests no longer reach the others through an import.  The battle-scripting
toolkit that is tied to its own module (``tests/test_engine_turn.py``'s ``Plan``, ``Steady``, the
twelve battles and their sheets) deliberately stays there: it moves with that module.

The names are the ones the importing modules already use.  A few of them exist in two shapes on
purpose, and only one of each lives here: ``_sheet``/``SWEEPER`` build the six-alike-Pokemon team
sheets of the strategy-AI tests, while ``_block``/``FODDER`` build the single-Pokemon blocks of the
engine tests; ``tests/test_engine_turn.py`` keeps its own variants of both.
"""
import contextlib
import io
import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import engine.utils as utils_mod                                             # noqa: E402
from ai.arena import SyncGame                                              # noqa: E402
from data.moves import Moves                                               # noqa: E402
from lib.const import ActionType                                           # noqa: E402
from lib.read_team import parse_team_sheet                                 # noqa: E402
from engine.env import Env                                                   # noqa: E402
from main.player import RandomPlayer                                       # noqa: E402
from tests.battle_steps import round_of                                    # noqa: E402

# --- the strategy-AI fixtures (were tests/test_smart_ai.py) ---

REAL_RANDOM = utils_mod.random
PRESETS = (20, 19, 1, 2)           # preset team ids the engine can load


def quiet(fn):
    """The engine prints a lot; keep it out of the test output."""

    def wrapped(*args, **kwargs):
        with contextlib.redirect_stdout(io.StringIO()):
            return fn(*args, **kwargs)
    wrapped.__name__ = fn.__name__
    wrapped.__doc__ = fn.__doc__
    return wrapped


def _send_leads(game):
    """Open round 1 with the first slot of both teams.  The teams are already in place (loaded by
    hand, or by ``set_team``), so a seat that would deal its own is told not to."""
    for player in game.g.players:
        if 'set_team' not in vars(player):
            player.set_team = lambda: None
    game.start([{'type': ActionType.Switch, 'item': 0}] * 2)


def _freeze(x):
    """Hashable picture of nested dict / list state (other objects: by identity)."""
    if isinstance(x, dict):
        return tuple(sorted((k, _freeze(v)) for k, v in x.items()))
    if isinstance(x, (list, tuple)):
        return tuple(_freeze(v) for v in x)
    if isinstance(x, (set, frozenset)):
        return tuple(sorted(repr(v) for v in x))
    if x is None or isinstance(x, (str, bytes, int, float, bool)):
        return x
    return ('object', id(x))


def _live_state(game):
    """Everything of the real battle the AI may only read: field, players, teams, round."""
    g = game.g
    out = [_freeze(g.env.__dict__), g.Round]
    for player in g.players:
        out.append((player.pivot, tuple(player.alive), tuple(player.mega),
                    tuple(id(p) for p in player.pkms), _freeze(tuple(p.__dict__ for p in player.pkms))))
    return out


def _sheet(species, item, ability, evs, nature, moves, times=6):
    """A team of six alike Pokemon in the engine's team sheet format."""
    block = '%s @ %s\nAbility: %s\nEVs: %s\n%s Nature\n%s' % (
        species, item, ability, evs, nature, '\n'.join('- ' + m for m in moves))
    return '\n\n'.join(block for _ in range(times))


SWEEPER = _sheet('Mamoswine', 'Life Orb', 'Thick Fat', '252 HP / 252 Atk', 'Adamant',
                 ['Earthquake', 'Ice Shard', 'Stealth Rock', 'Superpower'])


def _action_of(smart):
    """One (validated) decision of ``smart``: ('move', name) or ('switch', index)."""
    action = smart.gen_valid_action()
    if action['type'] == ActionType.Switch:
        return 'switch', action['item']
    return 'move', action['item']['name']


def _two_teams(sheet_a, sheet_b):
    """A battle of two scripted RandomPlayers with hand written teams, leads on the field."""
    players = [RandomPlayer(), RandomPlayer()]
    game = SyncGame(players)
    for player, text in zip(players, (sheet_a, sheet_b)):
        player.load_team(parse_team_sheet(text))
        for pkm in player.pkms:
            pkm.calc_stat(game.g.env)
    _send_leads(game)
    return game


def _one_turn(game, move_ids):
    """Both sides use move number ``move_ids[pid]``: one round of the engine's loop, played by the flow
    (``round_of``).  True when the battle is over."""
    g = game.g
    actions = [{'type': ActionType.Common, 'item': g.players[pid].get_pivot().move_infos[move_ids[pid]]} for pid in (0, 1)]
    return round_of(g, actions).done


# --- the engine fixtures (were tests/test_engine_mold_breaker.py) ---

class _Pin(object):
    """Stand-in for the engine's generator: every draw returns ``t``."""

    def __init__(self, t):
        self.t = t

    def uniform(self, a, b):
        return a + (b - a) * self.t

    def random(self):
        return self.t

    def randint(self, a, b):
        return min(b, a + int(self.t * (b - a + 1)))

    def choice(self, seq):
        return seq[min(len(seq) - 1, int(self.t * len(seq)))]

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


def _move_action(player, name):
    """The action of the Pokemon on the field using the move with that name."""
    pivot = player.get_pivot()
    return {'type': ActionType.Common, 'item': pivot.move_infos[pivot.moves.index(name)]}


def _turn(g, move_a, move_b, serve=None):
    """Both sides use the move with that name: one round of a game, played by the flow
    (``tests.battle_steps.round_of``).  A switch the engine forces inside the round brings in the
    Pokemon ``serve`` says.

    Returns the text lines of the round.
    """
    n = len(g.log.log_text)
    with contextlib.redirect_stdout(io.StringIO()):
        round_of(g, [_move_action(player, name) for player, name in zip(g.players, (move_a, move_b))], serve=serve)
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

# --- the volatile-status fixtures (were tests/test_rules_volatiles.py) ---

MOVES = ['Splash', 'Tackle', 'Flail', 'Bubble']          # the first is a status move, the others attack
PLAIN = ('Magikarp', 'Leftovers', 'Swift Swim')          # a Water Pokemon: nothing of its own at the end of a round
ROWS = {row['name']: row for row in Moves.values()}      # the move table is keyed by lower-case names: this by name
THE_59 = ('aquaring', 'attract', 'banefulbunker', 'bide', 'partiallytrapped', 'charge', 'confusion', 'curse',
          'defensecurl', 'destinybond', 'protect', 'cantescape', 'disable', 'electrify', 'embargo', 'encore',
          'endure', 'flinch', 'focusenergy', 'followme', 'foresight', 'gastroacid', 'grudge', 'healblock',
          'helpinghand', 'imprison', 'ingrain', 'kingsshield', 'laserfocus', 'leechseed', 'lockedmove', 'magiccoat',
          'lockon', 'rage', 'magnetrise', 'maxguard', 'minimize', 'miracleeye', 'nightmare', 'noretreat', 'obstruct',
          'octolock', 'powder', 'powertrick', 'ragepowder', 'smackdown', 'snatch', 'spikyshield', 'spotlight',
          'stockpile', 'substitute', 'tarshot', 'taunt', 'telekinesis', 'torment', 'uproar', 'yawn', 'roost',
          'mustrecharge')          # the keys of Pokemon.vstatus on 46912f3, in the order of its dict


class _Told(object):
    """A log that keeps what it is told: ``(seat, event, val, type)``."""

    keeps_events = True

    def __init__(self):
        self.events = []

    def add(self, actor=None, event=None, target=None, val=0, type=0):
        seat = None if actor is None else actor.pid if hasattr(actor, 'pid') else actor.player.pid
        self.events.append((seat, event, val, type))


class _Rng(object):
    """The field's generator with a memory: every number it is asked for, in order."""

    def __init__(self, seed=1):
        self._random = random.Random(seed)
        self.draws = []

    def randint(self, a, b):
        value = self._random.randint(a, b)
        self.draws.append(('randint', a, b, value))
        return value

    def uniform(self, a, b):
        value = self._random.uniform(a, b)
        self.draws.append(('uniform', a, b, round(value, 6)))
        return value

    def choice(self, seq):
        value = self._random.choice(seq)
        self.draws.append(('choice', len(seq), value))
        return value

    def sample(self, population, k):
        value = self._random.sample(population, k)
        self.draws.append(('sample', tuple(population), k, tuple(value)))
        return value

    def __getattr__(self, name):
        return getattr(self._random, name)


def _world(user=PLAIN, target=PLAIN):
    """A silent, deterministic battle at rest: ``(env, players, the Pokemon asked about, the one across, log, outlet)``.
    The genders are fixed here: a Pokemon whose species has both draws its own when it is made."""
    with contextlib.redirect_stdout(io.StringIO()):
        g = _battle(_team(_block(user[0], user[1], user[2], MOVES)),
                    _team(_block(target[0], target[1], target[2], MOVES)))
    g.env.rng = _Rng()
    calls = []
    g.env.outlet = lambda *args, **named: calls.append((args, tuple(sorted(named.items()))))
    pkm, foe = _pivot(g, 0), _pivot(g, 1)
    pkm.gender, foe.gender = 'M', 'F'
    foe.next_move = ROWS['Tackle']
    return g.env, list(g.players), pkm, foe, _Told(), calls
