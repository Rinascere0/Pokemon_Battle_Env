"""What the engine makes of a STATUS and of a VOLATILE STATUS (stage 5 of the refactor, batch 5c, its first pull
request).

Run from the repository root::

    python -m unittest tests.test_rules_volatiles -v

The engine keeps six statuses on a Pokemon (``Pokemon.status``, ``status_turn``) and 59 volatile statuses
(``Pokemon.vstatus``).  Before they are declared in ``engine/rules/statuses.py`` and ``engine/rules/volatiles.py``
and the lists and numbers the code holds as literals are read from those tables, these are the characteristic tests
the plan asks for (docs/plans/STAGE5_RULES.md, section 5c): what ``engine/mon.py`` does today when a status is given
(``add_status``), when a volatile status is given (``add_vstate``), at the end of a round (``end_turn``: which are
counted down), when the limits of the next turn are decided (``finish_turn``) and when the Pokemon leaves
(``reset``).

A SCENARIO is a battle at rest with its two Pokemon prepared as said, and what the engine does on one call (return
value where any, what is told to the log, what the engine reports through its outlet, the random numbers it drew, the
state left).  ``ANSWERS`` is what the engine did for every scenario before the tables existed: a Python literal
written by ``tools/probe_volatiles_5c.py`` of the round between the two marks (copied by the tool, never by hand);
nothing else writes in that block.  What it says is what the engine does today, right or wrong: a Pokemon behind a
substitute is kept off nine volatile statuses, Spiky Shield is set like any other volatile status (pending issue
125), Oblivious is told and Attract and Taunt are set all the same (pending issue 59), an Electric type is
paralysed and an Ice type frozen (pending issue 62).  Nightmare was not among the scenarios: it used to crash the
game (pending issue 1, fixed 2026-12-13 in the R0 batch); ``NightmareToday`` now says what it does.
"""
import contextlib
import io
import os
import random
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from data.moves import Moves                                               # noqa: E402
from engine import mon                                                     # noqa: E402
from tests.test_engine_mold_breaker import _battle, _block, _pivot, _team  # noqa: E402
from tests.test_smart_ai import quiet                                      # noqa: E402

MOVES = ['Splash', 'Tackle', 'Flail', 'Bubble']          # the first is a status move, the others attack
PLAIN = ('Magikarp', 'Leftovers', 'Swift Swim')          # a Water Pokemon: nothing of its own at the end of a round
HERB = ('Magikarp', 'Mental Herb', 'Swift Swim')
THE_59 = ('aquaring', 'attract', 'banefulbunker', 'bide', 'partiallytrapped', 'charge', 'confusion', 'curse',
          'defensecurl', 'destinybond', 'protect', 'cantescape', 'disable', 'electrify', 'embargo', 'encore',
          'endure', 'flinch', 'focusenergy', 'followme', 'foresight', 'gastroacid', 'grudge', 'healblock',
          'helpinghand', 'imprison', 'ingrain', 'kingsshield', 'laserfocus', 'leechseed', 'lockedmove', 'magiccoat',
          'lockon', 'rage', 'magnetrise', 'maxguard', 'minimize', 'miracleeye', 'nightmare', 'noretreat', 'obstruct',
          'octolock', 'powder', 'powertrick', 'ragepowder', 'smackdown', 'snatch', 'spikyshield', 'spotlight',
          'stockpile', 'substitute', 'tarshot', 'taunt', 'telekinesis', 'torment', 'uproar', 'yawn', 'roost',
          'mustrecharge')          # the keys of Pokemon.vstatus on 46912f3, in the order of its dict
COUNTED = ('taunt', 'encore', 'flinch', 'followme', 'roost', 'protect', 'disable', 'magiccoat', 'confusion',
           'partiallytrapped', 'lockon', 'embargo', 'healblock', 'spikyshield', 'kingsshield', 'banefulbunker',
           'endure')               # lib.const.vstatus_turn on 46912f3: seventeen keys, all of them real
KEPT_OFF_BY_A_SUBSTITUTE = ('confusion', 'flinch', 'leechseed', 'drowsy', 'nightmare', 'lockon', 'healblock',
                            'embargo', 'telekinesis', 'cantescape')      # ``drowsy`` is no key either
THE_PROTECT_FAMILY = ('protect', 'spikeshield', 'kingsshield', 'banefulbunker', 'endure')
TAKEN_OFF_BY_MENTAL_HERB = ('attract', 'disable', 'encore', 'healblock', 'taunt', 'torment')
ROWS = {row['name']: row for row in Moves.values()}      # the move table is keyed by lower-case names: this by name
# the moves whose row names a volatile status: {the key: (the first such move in the order of the table, its condition)}
NAMED_BY = {}
for _key, _row in Moves.items():
    if isinstance(_row.get('volatileStatus'), str) and _row['volatileStatus'] not in NAMED_BY:
        NAMED_BY[_row['volatileStatus']] = (_row['name'], _row.get('condition'))
# the bodies of the status scenarios: what a type keeps off
TYPES = (
    ('a Water Pokemon', PLAIN),
    ('a Fire Pokemon', ('Charizard', 'Leftovers', 'Blaze')),
    ('a Poison Pokemon', ('Gengar', 'Leftovers', 'Levitate')),
    ('a Steel and Electric Pokemon', ('Magnemite', 'Leftovers', 'Sturdy')),
    ('an Electric Pokemon', ('Pikachu', 'Leftovers', 'Static')),
    ('an Ice Pokemon', ('Lapras', 'Leftovers', 'Water Absorb')),
)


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


def _name(what):
    return what['name'] if isinstance(what, dict) else what


def _kept(pkm):
    """What is not zero or empty of the volatile statuses, in the order of the dict."""
    return tuple((key, value) for key, value in pkm.vstatus.items() if value)


def _state(pkm):
    return (_kept(pkm), pkm.protect_turn, pkm.protect_move, _name(pkm.disable_move), _name(pkm.lock_move),
            pkm.lock_round, pkm.trap_move, pkm.trap_user is not None, pkm.HP, pkm.status, pkm.status_turn,
            pkm.item, pkm.used_item)


def _scenarios():
    """``[(name, answer_callable)]``: every scenario has a unique name starting with ``<place>: ``."""
    out, seen = [], set()

    def add(name, answer):
        assert name not in seen, 'duplicate scenario name: %s' % name
        seen.add(name)
        out.append((name, answer))

    # ---- 1. add_vstate ----
    def volatile_case(key, body=PLAIN, on=None, cond=False, no_user=False, protect_turn=None, hp=None,
                      last_move=None, ability=None, dead=False):
        """``on``: what is set before; ``cond``: False for None, a dict, or the name of a move whose row's condition is
        passed; the Pokemon across is the user (its gender F, its next move Tackle) unless ``no_user``."""
        def answer():
            env, players, pkm, foe, log, outlet = _world(body)
            if ability is not None:
                pkm.ability = pkm.current_ability = ability
            for k, v in (on or {}).items():
                pkm.vstatus[k] = v
            if protect_turn is not None:
                pkm.protect_turn = protect_turn
            if hp is not None:
                pkm.HP = hp
            if last_move is not None:
                pkm.last_move = last_move
            if dead:
                pkm.alive = False
            given = None if cond is False else ROWS[cond].get('condition') if isinstance(cond, str) else cond
            got = mon.add_vstate(log, pkm, env, players, key, given, None if no_user else foe)
            return (got,) + _state(pkm) + (tuple(log.events), tuple(outlet), tuple(env.rng.draws))
        return answer

    def burned_case(key):
        def answer():
            env, players, pkm, foe, log, outlet = _world()
            pkm.status, pkm.status_turn = 'brn', 1
            got = mon.add_vstate(log, pkm, env, players, key, None, foe)
            return (got,) + _state(pkm) + (tuple(log.events), tuple(outlet), tuple(env.rng.draws))
        return answer

    add('add_vstate: the three handled first, sparklingaria cures the burn and keeps nothing', burned_case('sparklingaria'))
    add('add_vstate: the three handled first, uproar keeps nothing here', volatile_case('uproar'))
    add('add_vstate: the three handled first, rage is kept until it leaves', volatile_case('rage'))
    add('add_vstate: a dead Pokemon, taunt', volatile_case('taunt', dead=True))
    for key in ('taunt', 'confusion', 'protect', 'disable', 'encore', 'attract', 'leechseed'):
        add('add_vstate: already on, %s' % key, volatile_case(key, on={key: 2}))
    for key in KEPT_OFF_BY_A_SUBSTITUTE:
        if key == 'drowsy':
            continue              # no key: the check "already on" crashes before the list is read (said below)
        # nightmare is among them: a substitute answers before the branch that crashes today (pending 1)
        add('add_vstate: a substitute keeps it off, %s' % key, volatile_case(key, on={'substitute': 12}))
    for key in ('confusion', 'flinch', 'leechseed', 'lockon', 'healblock', 'embargo', 'telekinesis', 'cantescape'):
        add('add_vstate: no substitute, %s' % key, volatile_case(key))
    add('add_vstate: Oblivious is told and taunt is set all the same (pending 59)', volatile_case('taunt', ability='Oblivious'))
    add('add_vstate: Oblivious is told and attract is set all the same (pending 59)', volatile_case('attract', ability='Oblivious'))
    # what is stored: what the move's row says, and what is stored when nothing says
    for key in THE_59:
        if key not in NAMED_BY or key == 'nightmare':
            continue
        move, condition = NAMED_BY[key]
        add('add_vstate: %s as %s names it' % (key, move), volatile_case(key, cond=move))
        if condition and 'duration' in condition:
            add('add_vstate: %s with no condition' % key, volatile_case(key))
    for key in ('flinch', 'lockon', 'roost', 'mustrecharge', 'cantescape', 'lockedmove'):
        add('add_vstate: %s with no condition, no move names it' % key, volatile_case(key))
    # confusion and the binding moves draw their count
    add('add_vstate: confusion draws from 1 to 4', volatile_case('confusion'))
    add('add_vstate: Bind names partiallytrapped and its count is drawn', volatile_case('partiallytrapped', cond='Bind'))
    add('add_vstate: Fire Spin names partiallytrapped and the move is kept', volatile_case('partiallytrapped', cond='Fire Spin'))
    # attract by gender
    def attract_case(gender, other):
        def answer():
            env, players, pkm, foe, log, outlet = _world()
            pkm.gender, foe.gender = gender, other
            got = mon.add_vstate(log, pkm, env, players, 'attract', None, foe)
            return (got,) + _state(pkm) + (tuple(log.events), tuple(outlet), tuple(env.rng.draws))
        return answer
    for said, gender, other in (('a male by a female', 'M', 'F'), ('a female by a male', 'F', 'M'),
                                ('a male by a male', 'M', 'M'), ('a female by a female', 'F', 'F'),
                                ('a genderless Pokemon by a male', '', 'M'), ('a male by a genderless one', 'M', '')):
        add('add_vstate: attract, %s' % said, attract_case(gender, other))
    # the protect family
    for key in ('protect', 'kingsshield', 'banefulbunker', 'endure'):
        for turns in (None, 1, 2, 4):
            add('add_vstate: %s, protect_turn %s' % (key, 0 if turns is None else turns),
                volatile_case(key, cond=next(m for k, (m, c) in NAMED_BY.items() if k == key), protect_turn=turns))
    add('add_vstate: Spiky Shield is set like any other volatile status (pending 125)',
        volatile_case('spikyshield', cond='Spiky Shield', protect_turn=1))
    # substitute
    for said, hp in (('with all its HP', None), ('with a quarter of its HP left', 'quarter'), ('with less than a quarter', 1)):
        def substitute_case(hp=hp):
            def answer():
                env, players, pkm, foe, log, outlet = _world()
                if hp == 'quarter':
                    pkm.HP = pkm.maxHP / 4
                elif hp is not None:
                    pkm.HP = hp
                got = mon.add_vstate(log, pkm, env, players, 'substitute', None, foe)
                return (got,) + _state(pkm) + (tuple(log.events), tuple(outlet), tuple(env.rng.draws))
            return answer
        add('add_vstate: substitute, %s' % said, substitute_case())
    # disable and encore keep the last move
    add('add_vstate: disable keeps the last move', volatile_case('disable', last_move='Tackle'))
    add('add_vstate: disable with no last move', volatile_case('disable'))
    add('add_vstate: encore keeps the last move', volatile_case('encore', last_move='Flail'))
    add('add_vstate: encore with no last move', volatile_case('encore'))
    # Mental Herb
    for key in TAKEN_OFF_BY_MENTAL_HERB + ('confusion',):
        add('add_vstate: Mental Herb, %s' % key, volatile_case(key, body=HERB))
    # nobody used it
    add('add_vstate: taunt with no user', volatile_case('taunt', no_user=True))

    # ---- 2. end_turn ----
    def end_case(on=None, last_move=None, protect_turn=None, trap=False, dead=False, status=None, lock=None,
                 lock_round=0):
        def answer():
            env, players, pkm, foe, log, outlet = _world()
            for k, v in (on or {}).items():
                pkm.vstatus[k] = v
            if lock is not None:
                pkm.lock_move, pkm.lock_round = lock, lock_round
            if last_move is not None:
                pkm.last_move = last_move
            if protect_turn is not None:
                pkm.protect_turn = protect_turn
            if trap:
                pkm.trap_user, pkm.trap_move = foe, 'Fire Spin'
            if dead:
                pkm.alive = False
            if status is not None:
                pkm.status, pkm.status_turn = status
            mon.end_turn(log, pkm, env, players, foe)
            return _state(pkm)[:9] + (tuple(log.events), tuple(outlet), tuple(env.rng.draws))
        return answer

    for key in COUNTED:
        for value in (1, 2, 3):
            add('end_turn: %s at %d' % (key, value), end_case({key: value}))
    add('end_turn: a dead Pokemon with taunt at 2', end_case({'taunt': 2}, dead=True))
    add('end_turn: partiallytrapped at 1, its user across', end_case({'partiallytrapped': 1}, trap=True))
    add('end_turn: partiallytrapped at 3, its user across', end_case({'partiallytrapped': 3}, trap=True))
    add('end_turn: partiallytrapped at 2, the one across is not its user', end_case({'partiallytrapped': 2}))
    for value in (1, 2, 3, 4):
        add('end_turn: uproar at %d' % value, end_case({'uproar': value}))
    # the end of an uproar releases the lock: seen only while a move is locked
    for value in (1, 3):
        add('end_turn: uproar at %d, locked into Uproar for two rounds' % value,
            end_case({'uproar': value}, lock='Uproar', lock_round=2))
    add('end_turn: a key spelled as the protect list spells it (spikeshield) is in no list and stays',
        end_case({'spikeshield': 2}))
    for said, last in (('its last move was Protect', 'Protect'), ('its last move was Detect', 'Detect'),
                       ('its last move was Spiky Shield', 'Spiky Shield'), ('its last move was Tackle', 'Tackle')):
        add('end_turn: protect_turn 2 and %s' % said, end_case({'protect': 1}, last_move=last, protect_turn=2))
    add('end_turn: nothing on it', end_case())

    # ---- 3. finish_turn ----
    def finish_case(on=None, lock=None, lock_round=0):
        def answer():
            env, players, pkm, foe, log, outlet = _world()
            for k, v in (on or {}).items():
                pkm.vstatus[k] = v
            if lock is not None:
                pkm.lock_move, pkm.lock_round = lock, lock_round
            mon.finish_turn(log, pkm, env, players, foe)
            return (tuple(pkm.move_mask), pkm.can_gen_action, pkm.can_gen_move, pkm.can_switch) + _state(pkm)[:3]
        return answer

    add('finish_turn: nothing on it', finish_case())
    add('finish_turn: Roost on', finish_case({'roost': True}))
    add('finish_turn: Taunt at 2', finish_case({'taunt': 2}))
    add('finish_turn: Encore at 2, locked into Tackle', finish_case({'encore': 2}, lock='Tackle'))
    add('finish_turn: Encore at 2, no move kept', finish_case({'encore': 2}))
    add('finish_turn: it has to recharge', finish_case({'mustrecharge': 1}))
    add('finish_turn: bound', finish_case({'partiallytrapped': 2}))
    add('finish_turn: flinched', finish_case({'flinch': 1}))
    add('finish_turn: Taunt at 2 and bound', finish_case({'taunt': 2, 'partiallytrapped': 2}))

    # ---- 4. reset ----
    def reset_case(status=None, extra=True):
        def answer():
            env, players, pkm, foe, log, outlet = _world()
            for key in THE_59:
                pkm.vstatus[key] = 7
            if extra:
                pkm.vstatus['spikeshield'] = 7
            pkm.protect_turn, pkm.protect_move, pkm.disable_move, pkm.lock_move, pkm.lock_round = 2, 'protect', 'Tackle', 'Tackle', 1
            pkm.trap_move, pkm.trap_user = 'Fire Spin', foe
            if status is not None:
                pkm.status, pkm.status_turn = status
            mon.reset(log, pkm, env, players)
            return _state(pkm) + (len(pkm.vstatus), tuple(log.events))       # the status and its counter included
        return answer

    add('reset: everything on it', reset_case())
    add('reset: everything on it, badly poisoned', reset_case(('tox', 3)))
    add('reset: everything on it, burned', reset_case(('brn', 1)))
    add('reset: everything on it, asleep at 3', reset_case(('slp', 3)))       # only Toxic's counter is put back
    add('reset: everything on it but the name that is no key', reset_case(extra=False))

    # ---- 5. add_status ----
    def status_case(status, body=PLAIN, has=None, on=None, no_user=False):
        def answer():
            env, players, pkm, foe, log, outlet = _world(body)
            if has is not None:
                pkm.status, pkm.status_turn = has
            for k, v in (on or {}).items():
                pkm.vstatus[k] = v
            got = mon.add_status(log, pkm, env, players, status, None if no_user else foe)
            return (got, pkm.status, pkm.status_turn, pkm.item, pkm.used_item, tuple(log.events), tuple(env.rng.draws))
        return answer

    for said, body in TYPES:
        for status in ('brn', 'slp', 'tox', 'psn', 'par', 'frz'):
            add('add_status: %s, %s' % (said, status), status_case(status, body))
    add('add_status: already burned, psn', status_case('psn', has=('brn', 1)))
    add('add_status: already asleep, slp', status_case('slp', has=('slp', 2)))
    def dead_case(status):
        def answer():
            env, players, pkm, foe, log, outlet = _world()
            pkm.alive = False
            got = mon.add_status(log, pkm, env, players, status, foe)
            return (got, pkm.status, pkm.status_turn, pkm.item, pkm.used_item, tuple(log.events), tuple(env.rng.draws))
        return answer
    add('add_status: a dead Pokemon, brn', dead_case('brn'))
    add('add_status: behind a substitute, brn', status_case('brn', on={'substitute': 12}))
    add('add_status: behind a substitute, brn, no user', status_case('brn', on={'substitute': 12}, no_user=True))
    for status in ('brn', 'psn', 'tox', 'par', 'slp', 'frz'):
        add('add_status: Lum Berry, %s' % status, status_case(status, ('Magikarp', 'Lum Berry', 'Swift Swim')))
    for status in ('brn', 'psn', 'tox', 'par', 'slp', 'frz'):
        add('add_status: Synchronize passes %s back' % status,
            status_case(status, ('Magikarp', 'Leftovers', 'Synchronize')))
    return out


PLACES = ('add_vstate', 'end_turn', 'finish_turn', 'reset', 'add_status')

# ---- printed by tools/probe_volatiles_5c.py: the tool's block, nothing else writes in it ----
ANSWERS = {
    'add_vstate: the three handled first, sparklingaria cures the burn and keeps nothing':
        (True, (), 0, None, None, None, 0, None, False, 244, None, 1, 'Leftovers', None, ((0, '-status', 'brn', 0),), (), ()),
    'add_vstate: the three handled first, uproar keeps nothing here':
        (True, (), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, (), (), ()),
    'add_vstate: the three handled first, rage is kept until it leaves':
        (True, (('rage', 10000),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, (), (), ()),
    'add_vstate: a dead Pokemon, taunt':
        (False, (), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, (), (), ()),
    'add_vstate: already on, taunt':
        (True, (('taunt', 2),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, '++taunt', 0, 0),), (), ()),
    'add_vstate: already on, confusion':
        (True, (('confusion', 2),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, '++confusion', 0, 0),), (), ()),
    'add_vstate: already on, protect':
        (True, (('protect', 2),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, '++protect', 0, 0),), (), ()),
    'add_vstate: already on, disable':
        (True, (('disable', 2),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, '++disable', 0, 0),), (), ()),
    'add_vstate: already on, encore':
        (True, (('encore', 2),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, '++encore', 0, 0),), (), ()),
    'add_vstate: already on, attract':
        (True, (('attract', 2),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, '++attract', 0, 0),), (), ()),
    'add_vstate: already on, leechseed':
        (True, (('leechseed', 2),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, '++leechseed', 0, 0),), (), ()),
    'add_vstate: a substitute keeps it off, confusion':
        (False, (('substitute', 12),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, (), (), ()),
    'add_vstate: a substitute keeps it off, flinch':
        (False, (('substitute', 12),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, (), (), ()),
    'add_vstate: a substitute keeps it off, leechseed':
        (False, (('substitute', 12),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, (), (), ()),
    'add_vstate: a substitute keeps it off, nightmare':
        (False, (('substitute', 12),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, (), (), ()),
    'add_vstate: a substitute keeps it off, lockon':
        (False, (('substitute', 12),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, (), (), ()),
    'add_vstate: a substitute keeps it off, healblock':
        (False, (('substitute', 12),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, (), (), ()),
    'add_vstate: a substitute keeps it off, embargo':
        (False, (('substitute', 12),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, (), (), ()),
    'add_vstate: a substitute keeps it off, telekinesis':
        (False, (('substitute', 12),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, (), (), ()),
    'add_vstate: a substitute keeps it off, cantescape':
        (False, (('substitute', 12),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, (), (), ()),
    'add_vstate: no substitute, confusion':
        (True, (('confusion', 2),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'confusion', '', 0),), ((('confusion', 2), ()),), (('randint', 1, 4, 2),)),
    'add_vstate: no substitute, flinch':
        (True, (('flinch', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'flinch', '', 0),), ((('flinch', 1), ()),), ()),
    'add_vstate: no substitute, leechseed':
        (True, (('leechseed', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'leechseed', '', 0),), ((('leechseed', 1), ()),), ()),
    'add_vstate: no substitute, lockon':
        (True, (('lockon', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'lockon', '', 0),), ((('lockon', 1), ()),), ()),
    'add_vstate: no substitute, healblock':
        (True, (('healblock', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'healblock', '', 0),), ((('healblock', 1), ()),), ()),
    'add_vstate: no substitute, embargo':
        (True, (('embargo', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'embargo', '', 0),), ((('embargo', 1), ()),), ()),
    'add_vstate: no substitute, telekinesis':
        (True, (('telekinesis', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'telekinesis', '', 0),), ((('telekinesis', 1), ()),), ()),
    'add_vstate: no substitute, cantescape':
        (True, (('cantescape', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'cantescape', '', 0),), ((('cantescape', 1), ()),), ()),
    'add_vstate: Oblivious is told and taunt is set all the same (pending 59)':
        (True, (('taunt', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'Oblivious', 0, 2), (0, 'taunt', '', 0)), ((('taunt', 1), ()),), ()),
    'add_vstate: Oblivious is told and attract is set all the same (pending 59)':
        (True, (('attract', 10000),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'Oblivious', 0, 2), (0, 'attract', '', 0)), ((('attract', 10000), ()),), ()),
    'add_vstate: aquaring as Aqua Ring names it':
        (True, (('aquaring', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'aquaring', '', 0),), ((('aquaring', 1), ()),), ()),
    'add_vstate: attract as Attract names it':
        (True, (('attract', 10000),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'attract', '', 0),), ((('attract', 10000), ()),), ()),
    'add_vstate: banefulbunker as Baneful Bunker names it':
        (True, (('banefulbunker', 1),), 1, 'banefulbunker', None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'banefulbunker', '', 0),), ((('banefulbunker', 1), ()),), (('uniform', 0, 1, 0.134364),)),
    'add_vstate: banefulbunker with no condition':
        (True, (('banefulbunker', 1),), 1, 'banefulbunker', None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'banefulbunker', '', 0),), ((('banefulbunker', 1), ()),), (('uniform', 0, 1, 0.134364),)),
    'add_vstate: bide as Bide names it':
        (True, (('bide', 3),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'bide', '', 0),), ((('bide', 3), ()),), ()),
    'add_vstate: bide with no condition':
        (True, (('bide', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'bide', '', 0),), ((('bide', 1), ()),), ()),
    'add_vstate: partiallytrapped as Bind names it':
        (True, (('partiallytrapped', 4),), 0, None, None, None, 0, 'Tackle', True, 244, None, 0, 'Leftovers', None, ((0, 'partiallytrapped', 'Tackle', 0),), ((('partiallytrapped', 4), ()),), (('randint', 4, 5, 4),)),
    'add_vstate: charge as Charge names it':
        (True, (('charge', 2),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'charge', '', 0),), ((('charge', 2), ()),), ()),
    'add_vstate: charge with no condition':
        (True, (('charge', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'charge', '', 0),), ((('charge', 1), ()),), ()),
    'add_vstate: confusion as Confuse Ray names it':
        (True, (('confusion', 2),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'confusion', '', 0),), ((('confusion', 2), ()),), (('randint', 1, 4, 2),)),
    'add_vstate: curse as Curse names it':
        (True, (('curse', 10000),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'curse', '', 0),), ((('curse', 10000), ()),), ()),
    'add_vstate: defensecurl as Defense Curl names it':
        (True, (('defensecurl', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'defensecurl', '', 0),), ((('defensecurl', 1), ()),), ()),
    'add_vstate: destinybond as Destiny Bond names it':
        (True, (('destinybond', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'destinybond', '', 0),), ((('destinybond', 1), ()),), ()),
    'add_vstate: protect as Detect names it':
        (True, (('protect', 1),), 1, 'protect', None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'protect', '', 0),), ((('protect', 1), ()),), (('uniform', 0, 1, 0.134364),)),
    'add_vstate: disable as Disable names it':
        (True, (('disable', 5),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'disable', '', 0),), ((('disable', 5), ()),), ()),
    'add_vstate: disable with no condition':
        (True, (('disable', 5),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'disable', '', 0),), ((('disable', 5), ()),), ()),
    'add_vstate: electrify as Electrify names it':
        (True, (('electrify', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'electrify', '', 0),), ((('electrify', 1), ()),), ()),
    'add_vstate: electrify with no condition':
        (True, (('electrify', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'electrify', '', 0),), ((('electrify', 1), ()),), ()),
    'add_vstate: embargo as Embargo names it':
        (True, (('embargo', 5),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'embargo', '', 0),), ((('embargo', 5), ()),), ()),
    'add_vstate: embargo with no condition':
        (True, (('embargo', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'embargo', '', 0),), ((('embargo', 1), ()),), ()),
    'add_vstate: encore as Encore names it':
        (True, (('encore', 3),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'encore', '', 0),), ((('encore', 3), ()),), ()),
    'add_vstate: encore with no condition':
        (True, (('encore', 3),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'encore', '', 0),), ((('encore', 3), ()),), ()),
    'add_vstate: endure as Endure names it':
        (True, (('endure', 1),), 1, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'endure', '', 0),), ((('endure', 1), ()),), (('uniform', 0, 1, 0.134364),)),
    'add_vstate: endure with no condition':
        (True, (('endure', 1),), 1, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'endure', '', 0),), ((('endure', 1), ()),), (('uniform', 0, 1, 0.134364),)),
    'add_vstate: focusenergy as Focus Energy names it':
        (True, (('focusenergy', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'focusenergy', '', 0),), ((('focusenergy', 1), ()),), ()),
    'add_vstate: followme as Follow Me names it':
        (True, (('followme', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'followme', '', 0),), ((('followme', 1), ()),), ()),
    'add_vstate: followme with no condition':
        (True, (('followme', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'followme', '', 0),), ((('followme', 1), ()),), ()),
    'add_vstate: foresight as Foresight names it':
        (True, (('foresight', 10000),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'foresight', '', 0),), ((('foresight', 10000), ()),), ()),
    'add_vstate: gastroacid as Gastro Acid names it':
        (True, (('gastroacid', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'gastroacid', '', 0),), ((('gastroacid', 1), ()),), ()),
    'add_vstate: grudge as Grudge names it':
        (True, (('grudge', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'grudge', '', 0),), ((('grudge', 1), ()),), ()),
    'add_vstate: healblock as Heal Block names it':
        (True, (('healblock', 5),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'healblock', '', 0),), ((('healblock', 5), ()),), ()),
    'add_vstate: healblock with no condition':
        (True, (('healblock', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'healblock', '', 0),), ((('healblock', 1), ()),), ()),
    'add_vstate: helpinghand as Helping Hand names it':
        (True, (('helpinghand', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'helpinghand', '', 0),), ((('helpinghand', 1), ()),), ()),
    'add_vstate: helpinghand with no condition':
        (True, (('helpinghand', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'helpinghand', '', 0),), ((('helpinghand', 1), ()),), ()),
    'add_vstate: imprison as Imprison names it':
        (True, (('imprison', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'imprison', '', 0),), ((('imprison', 1), ()),), ()),
    'add_vstate: ingrain as Ingrain names it':
        (True, (('ingrain', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'ingrain', '', 0),), ((('ingrain', 1), ()),), ()),
    "add_vstate: kingsshield as King's Shield names it":
        (True, (('kingsshield', 1),), 1, 'kingsshield', None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'kingsshield', '', 0),), ((('kingsshield', 1), ()),), (('uniform', 0, 1, 0.134364),)),
    'add_vstate: kingsshield with no condition':
        (True, (('kingsshield', 1),), 1, 'kingsshield', None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'kingsshield', '', 0),), ((('kingsshield', 1), ()),), (('uniform', 0, 1, 0.134364),)),
    'add_vstate: laserfocus as Laser Focus names it':
        (True, (('laserfocus', 2),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'laserfocus', '', 0),), ((('laserfocus', 2), ()),), ()),
    'add_vstate: laserfocus with no condition':
        (True, (('laserfocus', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'laserfocus', '', 0),), ((('laserfocus', 1), ()),), ()),
    'add_vstate: leechseed as Leech Seed names it':
        (True, (('leechseed', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'leechseed', '', 0),), ((('leechseed', 1), ()),), ()),
    'add_vstate: magiccoat as Magic Coat names it':
        (True, (('magiccoat', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'magiccoat', '', 0),), ((('magiccoat', 1), ()),), ()),
    'add_vstate: magiccoat with no condition':
        (True, (('magiccoat', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'magiccoat', '', 0),), ((('magiccoat', 1), ()),), ()),
    'add_vstate: magnetrise as Magnet Rise names it':
        (True, (('magnetrise', 5),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'magnetrise', '', 0),), ((('magnetrise', 5), ()),), ()),
    'add_vstate: magnetrise with no condition':
        (True, (('magnetrise', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'magnetrise', '', 0),), ((('magnetrise', 1), ()),), ()),
    'add_vstate: maxguard as Max Guard names it':
        (True, (('maxguard', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'maxguard', '', 0),), ((('maxguard', 1), ()),), ()),
    'add_vstate: maxguard with no condition':
        (True, (('maxguard', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'maxguard', '', 0),), ((('maxguard', 1), ()),), ()),
    'add_vstate: minimize as Minimize names it':
        (True, (('minimize', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'minimize', '', 0),), ((('minimize', 1), ()),), ()),
    'add_vstate: miracleeye as Miracle Eye names it':
        (True, (('miracleeye', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'miracleeye', '', 0),), ((('miracleeye', 1), ()),), ()),
    'add_vstate: noretreat as No Retreat names it':
        (True, (('noretreat', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'noretreat', '', 0),), ((('noretreat', 1), ()),), ()),
    'add_vstate: obstruct as Obstruct names it':
        (True, (('obstruct', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'obstruct', '', 0),), ((('obstruct', 1), ()),), ()),
    'add_vstate: obstruct with no condition':
        (True, (('obstruct', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'obstruct', '', 0),), ((('obstruct', 1), ()),), ()),
    'add_vstate: octolock as Octolock names it':
        (True, (('octolock', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'octolock', '', 0),), ((('octolock', 1), ()),), ()),
    'add_vstate: powder as Powder names it':
        (True, (('powder', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'powder', '', 0),), ((('powder', 1), ()),), ()),
    'add_vstate: powder with no condition':
        (True, (('powder', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'powder', '', 0),), ((('powder', 1), ()),), ()),
    'add_vstate: powertrick as Power Trick names it':
        (True, (('powertrick', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'powertrick', '', 0),), ((('powertrick', 1), ()),), ()),
    'add_vstate: ragepowder as Rage Powder names it':
        (True, (('ragepowder', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'ragepowder', '', 0),), ((('ragepowder', 1), ()),), ()),
    'add_vstate: ragepowder with no condition':
        (True, (('ragepowder', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'ragepowder', '', 0),), ((('ragepowder', 1), ()),), ()),
    'add_vstate: smackdown as Smack Down names it':
        (True, (('smackdown', 10000),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'smackdown', '', 0),), ((('smackdown', 10000), ()),), ()),
    'add_vstate: snatch as Snatch names it':
        (True, (('snatch', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'snatch', '', 0),), ((('snatch', 1), ()),), ()),
    'add_vstate: snatch with no condition':
        (True, (('snatch', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'snatch', '', 0),), ((('snatch', 1), ()),), ()),
    'add_vstate: spikyshield as Spiky Shield names it':
        (True, (('spikyshield', 1),), 1, 'spikyshield', None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'spikyshield', '', 0),), ((('spikyshield', 1), ()),), (('uniform', 0, 1, 0.134364),)),
    'add_vstate: spikyshield with no condition':
        (True, (('spikyshield', 1),), 1, 'spikyshield', None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'spikyshield', '', 0),), ((('spikyshield', 1), ()),), (('uniform', 0, 1, 0.134364),)),
    'add_vstate: spotlight as Spotlight names it':
        (True, (('spotlight', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'spotlight', '', 0),), ((('spotlight', 1), ()),), ()),
    'add_vstate: spotlight with no condition':
        (True, (('spotlight', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'spotlight', '', 0),), ((('spotlight', 1), ()),), ()),
    'add_vstate: stockpile as Stockpile names it':
        (True, (('stockpile', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'stockpile', '', 0),), ((('stockpile', 1), ()),), ()),
    'add_vstate: substitute as Substitute names it':
        (True, (('substitute', 61.0),), 0, None, None, None, 0, None, False, 183, None, 0, 'Leftovers', None, ((0, 'lost', 25.0, 0), (0, 'substitute', '', 0)), ((('substitute', 61.0), ()),), ()),
    'add_vstate: tarshot as Tar Shot names it':
        (True, (('tarshot', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'tarshot', '', 0),), ((('tarshot', 1), ()),), ()),
    'add_vstate: taunt as Taunt names it':
        (True, (('taunt', 3),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'taunt', '', 0),), ((('taunt', 3), ()),), ()),
    'add_vstate: taunt with no condition':
        (True, (('taunt', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'taunt', '', 0),), ((('taunt', 1), ()),), ()),
    'add_vstate: telekinesis as Telekinesis names it':
        (True, (('telekinesis', 3),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'telekinesis', '', 0),), ((('telekinesis', 3), ()),), ()),
    'add_vstate: telekinesis with no condition':
        (True, (('telekinesis', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'telekinesis', '', 0),), ((('telekinesis', 1), ()),), ()),
    'add_vstate: torment as Torment names it':
        (True, (('torment', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'torment', '', 0),), ((('torment', 1), ()),), ()),
    'add_vstate: yawn as Yawn names it':
        (True, (('yawn', 2),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'yawn', '', 0),), ((('yawn', 2), ()),), ()),
    'add_vstate: yawn with no condition':
        (True, (('yawn', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'yawn', '', 0),), ((('yawn', 1), ()),), ()),
    'add_vstate: flinch with no condition, no move names it':
        (True, (('flinch', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'flinch', '', 0),), ((('flinch', 1), ()),), ()),
    'add_vstate: lockon with no condition, no move names it':
        (True, (('lockon', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'lockon', '', 0),), ((('lockon', 1), ()),), ()),
    'add_vstate: roost with no condition, no move names it':
        (True, (('roost', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'roost', '', 0),), ((('roost', 1), ()),), ()),
    'add_vstate: mustrecharge with no condition, no move names it':
        (True, (('mustrecharge', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'mustrecharge', '', 0),), ((('mustrecharge', 1), ()),), ()),
    'add_vstate: cantescape with no condition, no move names it':
        (True, (('cantescape', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'cantescape', '', 0),), ((('cantescape', 1), ()),), ()),
    'add_vstate: lockedmove with no condition, no move names it':
        (True, (('lockedmove', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'lockedmove', '', 0),), ((('lockedmove', 1), ()),), ()),
    'add_vstate: confusion draws from 1 to 4':
        (True, (('confusion', 2),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'confusion', '', 0),), ((('confusion', 2), ()),), (('randint', 1, 4, 2),)),
    'add_vstate: Bind names partiallytrapped and its count is drawn':
        (True, (('partiallytrapped', 4),), 0, None, None, None, 0, 'Tackle', True, 244, None, 0, 'Leftovers', None, ((0, 'partiallytrapped', 'Tackle', 0),), ((('partiallytrapped', 4), ()),), (('randint', 4, 5, 4),)),
    'add_vstate: Fire Spin names partiallytrapped and the move is kept':
        (True, (('partiallytrapped', 4),), 0, None, None, None, 0, 'Tackle', True, 244, None, 0, 'Leftovers', None, ((0, 'partiallytrapped', 'Tackle', 0),), ((('partiallytrapped', 4), ()),), (('randint', 4, 5, 4),)),
    'add_vstate: attract, a male by a female':
        (True, (('attract', 10000),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'attract', '', 0),), ((('attract', 10000), ()),), ()),
    'add_vstate: attract, a female by a male':
        (True, (('attract', 10000),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'attract', '', 0),), ((('attract', 10000), ()),), ()),
    'add_vstate: attract, a male by a male':
        (False, (), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, (), (), ()),
    'add_vstate: attract, a female by a female':
        (False, (), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, (), (), ()),
    'add_vstate: attract, a genderless Pokemon by a male':
        (False, (), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, (), (), ()),
    'add_vstate: attract, a male by a genderless one':
        (False, (), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, (), (), ()),
    'add_vstate: protect, protect_turn 0':
        (True, (('protect', 1),), 1, 'protect', None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'protect', '', 0),), ((('protect', 1), ()),), (('uniform', 0, 1, 0.134364),)),
    'add_vstate: protect, protect_turn 1':
        (True, (('protect', 1),), 2, 'protect', None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'protect', '', 0),), ((('protect', 1), ()),), (('uniform', 0, 1, 0.134364),)),
    'add_vstate: protect, protect_turn 2':
        (False, (), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, (), ((('fail',), ()),), (('uniform', 0, 1, 0.134364),)),
    'add_vstate: protect, protect_turn 4':
        (False, (), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, (), ((('fail',), ()),), (('uniform', 0, 1, 0.134364),)),
    'add_vstate: kingsshield, protect_turn 0':
        (True, (('kingsshield', 1),), 1, 'kingsshield', None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'kingsshield', '', 0),), ((('kingsshield', 1), ()),), (('uniform', 0, 1, 0.134364),)),
    'add_vstate: kingsshield, protect_turn 1':
        (True, (('kingsshield', 1),), 2, 'kingsshield', None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'kingsshield', '', 0),), ((('kingsshield', 1), ()),), (('uniform', 0, 1, 0.134364),)),
    'add_vstate: kingsshield, protect_turn 2':
        (False, (), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, (), ((('fail',), ()),), (('uniform', 0, 1, 0.134364),)),
    'add_vstate: kingsshield, protect_turn 4':
        (False, (), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, (), ((('fail',), ()),), (('uniform', 0, 1, 0.134364),)),
    'add_vstate: banefulbunker, protect_turn 0':
        (True, (('banefulbunker', 1),), 1, 'banefulbunker', None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'banefulbunker', '', 0),), ((('banefulbunker', 1), ()),), (('uniform', 0, 1, 0.134364),)),
    'add_vstate: banefulbunker, protect_turn 1':
        (True, (('banefulbunker', 1),), 2, 'banefulbunker', None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'banefulbunker', '', 0),), ((('banefulbunker', 1), ()),), (('uniform', 0, 1, 0.134364),)),
    'add_vstate: banefulbunker, protect_turn 2':
        (False, (), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, (), ((('fail',), ()),), (('uniform', 0, 1, 0.134364),)),
    'add_vstate: banefulbunker, protect_turn 4':
        (False, (), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, (), ((('fail',), ()),), (('uniform', 0, 1, 0.134364),)),
    'add_vstate: endure, protect_turn 0':
        (True, (('endure', 1),), 1, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'endure', '', 0),), ((('endure', 1), ()),), (('uniform', 0, 1, 0.134364),)),
    'add_vstate: endure, protect_turn 1':
        (True, (('endure', 1),), 2, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'endure', '', 0),), ((('endure', 1), ()),), (('uniform', 0, 1, 0.134364),)),
    'add_vstate: endure, protect_turn 2':
        (False, (), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, (), ((('fail',), ()),), (('uniform', 0, 1, 0.134364),)),
    'add_vstate: endure, protect_turn 4':
        (False, (), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, (), ((('fail',), ()),), (('uniform', 0, 1, 0.134364),)),
    'add_vstate: Spiky Shield is set like any other volatile status (pending 125)':
        (True, (('spikyshield', 1),), 2, 'spikyshield', None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'spikyshield', '', 0),), ((('spikyshield', 1), ()),), (('uniform', 0, 1, 0.134364),)),
    'add_vstate: substitute, with all its HP':
        (True, (('substitute', 61.0),), 0, None, None, None, 0, None, False, 183, None, 0, 'Leftovers', None, ((0, 'lost', 25.0, 0), (0, 'substitute', '', 0)), ((('substitute', 61.0), ()),), ()),
    'add_vstate: substitute, with a quarter of its HP left':
        (True, (), 0, None, None, None, 0, None, False, 61.0, None, 0, 'Leftovers', None, ((0, '--substitute', 0, 0),), (), ()),
    'add_vstate: substitute, with less than a quarter':
        (True, (), 0, None, None, None, 0, None, False, 1, None, 0, 'Leftovers', None, ((0, '--substitute', 0, 0),), (), ()),
    'add_vstate: disable keeps the last move':
        (True, (('disable', 5),), 0, None, 'Tackle', None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'disable', '', 0),), ((('disable', 5), ()),), ()),
    'add_vstate: disable with no last move':
        (True, (('disable', 5),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'disable', '', 0),), ((('disable', 5), ()),), ()),
    'add_vstate: encore keeps the last move':
        (True, (('encore', 3),), 0, None, None, 'Flail', 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'encore', '', 0),), ((('encore', 3), ()),), ()),
    'add_vstate: encore with no last move':
        (True, (('encore', 3),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'encore', '', 0),), ((('encore', 3), ()),), ()),
    'add_vstate: Mental Herb, attract':
        (True, (), 0, None, None, None, 0, None, False, 244, None, 0, None, 'Mental Herb', ((0, 'attract', '', 0), (0, 'use_item', 'Mental Herb', 0), (0, '-vstatus', 'attract', 0)), ((('attract', 10000), ()),), ()),
    'add_vstate: Mental Herb, disable':
        (True, (), 0, None, None, None, 0, None, False, 244, None, 0, None, 'Mental Herb', ((0, 'disable', '', 0), (0, 'use_item', 'Mental Herb', 0), (0, '-vstatus', 'disable', 0)), ((('disable', 5), ()),), ()),
    'add_vstate: Mental Herb, encore':
        (True, (), 0, None, None, None, 0, None, False, 244, None, 0, None, 'Mental Herb', ((0, 'encore', '', 0), (0, 'use_item', 'Mental Herb', 0), (0, '-vstatus', 'encore', 0)), ((('encore', 3), ()),), ()),
    'add_vstate: Mental Herb, healblock':
        (True, (), 0, None, None, None, 0, None, False, 244, None, 0, None, 'Mental Herb', ((0, 'healblock', '', 0), (0, 'use_item', 'Mental Herb', 0), (0, '-vstatus', 'healblock', 0)), ((('healblock', 1), ()),), ()),
    'add_vstate: Mental Herb, taunt':
        (True, (), 0, None, None, None, 0, None, False, 244, None, 0, None, 'Mental Herb', ((0, 'taunt', '', 0), (0, 'use_item', 'Mental Herb', 0), (0, '-vstatus', 'taunt', 0)), ((('taunt', 1), ()),), ()),
    'add_vstate: Mental Herb, torment':
        (True, (), 0, None, None, None, 0, None, False, 244, None, 0, None, 'Mental Herb', ((0, 'torment', '', 0), (0, 'use_item', 'Mental Herb', 0), (0, '-vstatus', 'torment', 0)), ((('torment', 1), ()),), ()),
    'add_vstate: Mental Herb, confusion':
        (True, (('confusion', 2),), 0, None, None, None, 0, None, False, 244, None, 0, 'Mental Herb', None, ((0, 'confusion', '', 0),), ((('confusion', 2), ()),), (('randint', 1, 4, 2),)),
    'add_vstate: taunt with no user':
        (True, (('taunt', 1),), 0, None, None, None, 0, None, False, 244, None, 0, 'Leftovers', None, ((0, 'taunt', '', 0),), ((('taunt', 1), ()),), ()),
    'end_turn: taunt at 1':
        ((), 0, None, None, None, 0, None, False, 244, ((0, '-taunt', 0, 0),), (), ()),
    'end_turn: taunt at 2':
        ((('taunt', 1),), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: taunt at 3':
        ((('taunt', 2),), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: encore at 1':
        ((), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: encore at 2':
        ((('encore', 1),), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: encore at 3':
        ((('encore', 2),), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: flinch at 1':
        ((), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: flinch at 2':
        ((('flinch', 1),), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: flinch at 3':
        ((('flinch', 2),), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: followme at 1':
        ((), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: followme at 2':
        ((('followme', 1),), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: followme at 3':
        ((('followme', 2),), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: roost at 1':
        ((), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: roost at 2':
        ((('roost', 1),), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: roost at 3':
        ((('roost', 2),), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: protect at 1':
        ((), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: protect at 2':
        ((('protect', 1),), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: protect at 3':
        ((('protect', 2),), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: disable at 1':
        ((), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: disable at 2':
        ((('disable', 1),), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: disable at 3':
        ((('disable', 2),), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: magiccoat at 1':
        ((), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: magiccoat at 2':
        ((('magiccoat', 1),), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: magiccoat at 3':
        ((('magiccoat', 2),), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: confusion at 1':
        ((), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: confusion at 2':
        ((('confusion', 1),), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: confusion at 3':
        ((('confusion', 2),), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: partiallytrapped at 1':
        ((), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: partiallytrapped at 2':
        ((), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: partiallytrapped at 3':
        ((), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: lockon at 1':
        ((), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: lockon at 2':
        ((('lockon', 1),), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: lockon at 3':
        ((('lockon', 2),), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: embargo at 1':
        ((), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: embargo at 2':
        ((('embargo', 1),), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: embargo at 3':
        ((('embargo', 2),), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: healblock at 1':
        ((), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: healblock at 2':
        ((('healblock', 1),), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: healblock at 3':
        ((('healblock', 2),), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: spikyshield at 1':
        ((), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: spikyshield at 2':
        ((('spikyshield', 1),), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: spikyshield at 3':
        ((('spikyshield', 2),), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: kingsshield at 1':
        ((), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: kingsshield at 2':
        ((('kingsshield', 1),), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: kingsshield at 3':
        ((('kingsshield', 2),), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: banefulbunker at 1':
        ((), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: banefulbunker at 2':
        ((('banefulbunker', 1),), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: banefulbunker at 3':
        ((('banefulbunker', 2),), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: endure at 1':
        ((), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: endure at 2':
        ((('endure', 1),), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: endure at 3':
        ((('endure', 2),), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: a dead Pokemon with taunt at 2':
        ((('taunt', 2),), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: partiallytrapped at 1, its user across':
        ((), 0, None, None, None, 0, None, True, 214, ((0, '+partiallytrapped', 'Fire Spin', 0), (0, 'lost', 12.3, 0), (0, '-partiallytrapped', 0, 0)), (), ()),
    'end_turn: partiallytrapped at 3, its user across':
        ((('partiallytrapped', 2),), 0, None, None, None, 0, 'Fire Spin', True, 214, ((0, '+partiallytrapped', 'Fire Spin', 0), (0, 'lost', 12.3, 0)), (), ()),
    'end_turn: partiallytrapped at 2, the one across is not its user':
        ((), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: uproar at 1':
        ((), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: uproar at 2':
        ((('uproar', 1),), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: uproar at 3':
        ((('uproar', 2),), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: uproar at 4':
        ((('uproar', 3),), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: uproar at 1, locked into Uproar for two rounds':
        ((), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: uproar at 3, locked into Uproar for two rounds':
        ((('uproar', 2),), 0, None, None, 'Uproar', 2, None, False, 244, (), (), ()),
    'end_turn: a key spelled as the protect list spells it (spikeshield) is in no list and stays':
        ((('spikeshield', 2),), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: protect_turn 2 and its last move was Protect':
        ((), 2, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: protect_turn 2 and its last move was Detect':
        ((), 2, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: protect_turn 2 and its last move was Spiky Shield':
        ((), 2, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: protect_turn 2 and its last move was Tackle':
        ((), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'end_turn: nothing on it':
        ((), 0, None, None, None, 0, None, False, 244, (), (), ()),
    'finish_turn: nothing on it':
        ((True, True, True, True), True, True, True, (), 0, None),
    'finish_turn: Roost on':
        ((True, True, True, True), True, True, True, (), 0, None),
    'finish_turn: Taunt at 2':
        ((False, True, True, True), True, True, True, (('taunt', 2),), 0, None),
    'finish_turn: Encore at 2, locked into Tackle':
        ((False, True, False, False), True, True, False, (('encore', 2),), 0, None),
    'finish_turn: Encore at 2, no move kept':
        ((False, False, False, False), True, True, True, (('encore', 2),), 0, None),
    'finish_turn: it has to recharge':
        ((True, True, True, True), False, True, False, (('mustrecharge', 1),), 0, None),
    'finish_turn: bound':
        ((True, True, True, True), True, True, False, (('partiallytrapped', 2),), 0, None),
    'finish_turn: flinched':
        ((True, True, True, True), True, True, True, (('flinch', 1),), 0, None),
    'finish_turn: Taunt at 2 and bound':
        ((False, True, True, True), True, True, False, (('partiallytrapped', 2), ('taunt', 2)), 0, None),
    'reset: everything on it':
        ((), 0, 0, None, None, 0, 'Fire Spin', True, 244, None, 0, 'Leftovers', None, 60, ()),
    'reset: everything on it, badly poisoned':
        ((), 0, 0, None, None, 0, 'Fire Spin', True, 244, 'tox', 1, 'Leftovers', None, 60, ()),
    'reset: everything on it, burned':
        ((), 0, 0, None, None, 0, 'Fire Spin', True, 244, 'brn', 1, 'Leftovers', None, 60, ()),
    'reset: everything on it, asleep at 3':
        ((), 0, 0, None, None, 0, 'Fire Spin', True, 244, 'slp', 3, 'Leftovers', None, 60, ()),
    'reset: everything on it but the name that is no key':
        ((), 0, 0, None, None, 0, 'Fire Spin', True, 244, None, 0, 'Leftovers', None, 59, ()),
    'add_status: a Water Pokemon, brn':
        (True, 'brn', 1, 'Leftovers', None, ((0, 'status', 'burned', 0),), ()),
    'add_status: a Water Pokemon, slp':
        (True, 'slp', 1, 'Leftovers', None, ((0, 'status', 'asleep', 0),), (('randint', 1, 3, 1),)),
    'add_status: a Water Pokemon, tox':
        (True, 'tox', 1, 'Leftovers', None, ((0, 'status', 'badly poisoned', 0),), ()),
    'add_status: a Water Pokemon, psn':
        (True, 'psn', 1, 'Leftovers', None, ((0, 'status', 'poisoned', 0),), ()),
    'add_status: a Water Pokemon, par':
        (True, 'par', 1, 'Leftovers', None, ((0, 'status', 'paralysed', 0),), ()),
    'add_status: a Water Pokemon, frz':
        (True, 'frz', 1, 'Leftovers', None, ((0, 'status', 'frozen', 0),), ()),
    'add_status: a Fire Pokemon, brn':
        (False, None, 0, 'Leftovers', None, (), ()),
    'add_status: a Fire Pokemon, slp':
        (True, 'slp', 1, 'Leftovers', None, ((0, 'status', 'asleep', 0),), (('randint', 1, 3, 1),)),
    'add_status: a Fire Pokemon, tox':
        (True, 'tox', 1, 'Leftovers', None, ((0, 'status', 'badly poisoned', 0),), ()),
    'add_status: a Fire Pokemon, psn':
        (True, 'psn', 1, 'Leftovers', None, ((0, 'status', 'poisoned', 0),), ()),
    'add_status: a Fire Pokemon, par':
        (True, 'par', 1, 'Leftovers', None, ((0, 'status', 'paralysed', 0),), ()),
    'add_status: a Fire Pokemon, frz':
        (True, 'frz', 1, 'Leftovers', None, ((0, 'status', 'frozen', 0),), ()),
    'add_status: a Poison Pokemon, brn':
        (True, 'brn', 1, 'Leftovers', None, ((0, 'status', 'burned', 0),), ()),
    'add_status: a Poison Pokemon, slp':
        (True, 'slp', 1, 'Leftovers', None, ((0, 'status', 'asleep', 0),), (('randint', 1, 3, 1),)),
    'add_status: a Poison Pokemon, tox':
        (False, None, 0, 'Leftovers', None, (), ()),
    'add_status: a Poison Pokemon, psn':
        (False, None, 0, 'Leftovers', None, (), ()),
    'add_status: a Poison Pokemon, par':
        (True, 'par', 1, 'Leftovers', None, ((0, 'status', 'paralysed', 0),), ()),
    'add_status: a Poison Pokemon, frz':
        (True, 'frz', 1, 'Leftovers', None, ((0, 'status', 'frozen', 0),), ()),
    'add_status: a Steel and Electric Pokemon, brn':
        (True, 'brn', 1, 'Leftovers', None, ((0, 'status', 'burned', 0),), ()),
    'add_status: a Steel and Electric Pokemon, slp':
        (True, 'slp', 1, 'Leftovers', None, ((0, 'status', 'asleep', 0),), (('randint', 1, 3, 1),)),
    'add_status: a Steel and Electric Pokemon, tox':
        (False, None, 0, 'Leftovers', None, (), ()),
    'add_status: a Steel and Electric Pokemon, psn':
        (False, None, 0, 'Leftovers', None, (), ()),
    'add_status: a Steel and Electric Pokemon, par':
        (True, 'par', 1, 'Leftovers', None, ((0, 'status', 'paralysed', 0),), ()),
    'add_status: a Steel and Electric Pokemon, frz':
        (True, 'frz', 1, 'Leftovers', None, ((0, 'status', 'frozen', 0),), ()),
    'add_status: an Electric Pokemon, brn':
        (True, 'brn', 1, 'Leftovers', None, ((0, 'status', 'burned', 0),), ()),
    'add_status: an Electric Pokemon, slp':
        (True, 'slp', 1, 'Leftovers', None, ((0, 'status', 'asleep', 0),), (('randint', 1, 3, 1),)),
    'add_status: an Electric Pokemon, tox':
        (True, 'tox', 1, 'Leftovers', None, ((0, 'status', 'badly poisoned', 0),), ()),
    'add_status: an Electric Pokemon, psn':
        (True, 'psn', 1, 'Leftovers', None, ((0, 'status', 'poisoned', 0),), ()),
    'add_status: an Electric Pokemon, par':
        (True, 'par', 1, 'Leftovers', None, ((0, 'status', 'paralysed', 0),), ()),
    'add_status: an Electric Pokemon, frz':
        (True, 'frz', 1, 'Leftovers', None, ((0, 'status', 'frozen', 0),), ()),
    'add_status: an Ice Pokemon, brn':
        (True, 'brn', 1, 'Leftovers', None, ((0, 'status', 'burned', 0),), ()),
    'add_status: an Ice Pokemon, slp':
        (True, 'slp', 1, 'Leftovers', None, ((0, 'status', 'asleep', 0),), (('randint', 1, 3, 1),)),
    'add_status: an Ice Pokemon, tox':
        (True, 'tox', 1, 'Leftovers', None, ((0, 'status', 'badly poisoned', 0),), ()),
    'add_status: an Ice Pokemon, psn':
        (True, 'psn', 1, 'Leftovers', None, ((0, 'status', 'poisoned', 0),), ()),
    'add_status: an Ice Pokemon, par':
        (True, 'par', 1, 'Leftovers', None, ((0, 'status', 'paralysed', 0),), ()),
    'add_status: an Ice Pokemon, frz':
        (True, 'frz', 1, 'Leftovers', None, ((0, 'status', 'frozen', 0),), ()),
    'add_status: already burned, psn':
        (True, 'brn', 1, 'Leftovers', None, ((0, '++status', 'burned', 0),), ()),
    'add_status: already asleep, slp':
        (True, 'slp', 2, 'Leftovers', None, ((0, '++status', 'asleep', 0),), ()),
    'add_status: a dead Pokemon, brn':
        (False, None, 0, 'Leftovers', None, (), ()),
    'add_status: behind a substitute, brn':
        (False, None, 0, 'Leftovers', None, (), ()),
    'add_status: behind a substitute, brn, no user':
        (True, 'brn', 1, 'Leftovers', None, ((0, 'status', 'burned', 0),), ()),
    'add_status: Lum Berry, brn':
        (True, None, 1, None, 'Lum Berry', ((0, 'status', 'burned', 0), (0, 'use_item', 'Lum Berry', 0), (0, '-status', 'brn', 0)), ()),
    'add_status: Lum Berry, psn':
        (True, None, 1, None, 'Lum Berry', ((0, 'status', 'poisoned', 0), (0, 'use_item', 'Lum Berry', 0), (0, '-status', 'psn', 0)), ()),
    'add_status: Lum Berry, tox':
        (True, None, 1, None, 'Lum Berry', ((0, 'status', 'badly poisoned', 0), (0, 'use_item', 'Lum Berry', 0), (0, '-status', 'tox', 0)), ()),
    'add_status: Lum Berry, par':
        (True, None, 1, None, 'Lum Berry', ((0, 'status', 'paralysed', 0), (0, 'use_item', 'Lum Berry', 0), (0, '-status', 'par', 0)), ()),
    'add_status: Lum Berry, slp':
        (True, None, 1, None, 'Lum Berry', ((0, 'status', 'asleep', 0), (0, 'use_item', 'Lum Berry', 0), (0, '-status', 'slp', 0)), (('randint', 1, 3, 1),)),
    'add_status: Lum Berry, frz':
        (True, None, 1, None, 'Lum Berry', ((0, 'status', 'frozen', 0), (0, 'use_item', 'Lum Berry', 0), (0, '-status', 'frz', 0)), ()),
    'add_status: Synchronize passes brn back':
        (True, 'brn', 1, 'Leftovers', None, ((0, 'status', 'burned', 0), (0, 'Synchronize', 0, 2), (1, 'status', 'burned', 0)), ()),
    'add_status: Synchronize passes psn back':
        (True, 'psn', 1, 'Leftovers', None, ((0, 'status', 'poisoned', 0), (0, 'Synchronize', 0, 2), (1, 'status', 'poisoned', 0)), ()),
    'add_status: Synchronize passes tox back':
        (True, 'tox', 1, 'Leftovers', None, ((0, 'status', 'badly poisoned', 0), (0, 'Synchronize', 0, 2), (1, 'status', 'badly poisoned', 0)), ()),
    'add_status: Synchronize passes par back':
        (True, 'par', 1, 'Leftovers', None, ((0, 'status', 'paralysed', 0), (0, 'Synchronize', 0, 2), (1, 'status', 'paralysed', 0)), ()),
    'add_status: Synchronize passes slp back':
        (True, 'slp', 1, 'Leftovers', None, ((0, 'status', 'asleep', 0),), (('randint', 1, 3, 1),)),
    'add_status: Synchronize passes frz back':
        (True, 'frz', 1, 'Leftovers', None, ((0, 'status', 'frozen', 0),), ()),
}
# ---- the end of the block the tool prints ----

SCENARIOS = _scenarios()

_MISSING = object()


def mismatches(place=None):
    """``(name, now, recorded)`` for every scenario of ``place`` whose answer is not the recorded one."""
    for name, answer in SCENARIOS:
        if place is not None and not name.startswith(place + ':'):
            continue
        got = answer()
        if got != ANSWERS.get(name, _MISSING):
            yield name, got, ANSWERS.get(name)


class WhatTheEngineMakesOfThem(unittest.TestCase):
    """Every scenario's outcome is the one recorded before the tables existed."""

    @quiet
    def check(self, place):
        self.assertEqual(['%s: now %r, recorded %r' % wrong for wrong in mismatches(place)], [])

    def test_add_vstate(self):
        self.check('add_vstate')

    def test_end_turn(self):
        self.check('end_turn')

    def test_finish_turn(self):
        self.check('finish_turn')

    def test_reset(self):
        self.check('reset')

    def test_add_status(self):
        self.check('add_status')

    def test_every_scenario_is_recorded_under_one_of_the_places(self):
        names = [name for name, _ in SCENARIOS]
        self.assertEqual(set(names), set(ANSWERS))
        self.assertEqual({name.partition(':')[0] for name in names}, set(PLACES))


class NightmareToday(unittest.TestCase):
    """Nightmare used to crash the game (pending issue 1: ``pkm.status['slp']`` of a string or of None).
    Fixed 2026-12-13 (declared difference): it is now set only on a sleeping bearer, refused on an
    awake one, and its end-of-turn rule lives in ``engine/rules/status_settle.py``."""

    @quiet
    def test_it_applies_to_a_sleeper_and_is_refused_on_an_awake_one(self):
        for sleeping in (False, True):
            env, players, pkm, foe, log, outlet = _world()
            if sleeping:
                pkm.status, pkm.status_turn = 'slp', 2
            self.assertEqual(mon.add_vstate(log, pkm, env, players, 'nightmare', None, foe), sleeping)
            self.assertEqual(bool(pkm.vstatus['nightmare']), sleeping)


class NamesThatAreNoKeyToday(unittest.TestCase):
    """``drowsy`` (in the list of what a substitute keeps off) and ``spikeshield`` (in the protect list of ``add_vstate``:
    pending issue 125; the move table and ``lib.const.vstatus_turn`` spell it ``spikyshield``) are no key of
    ``Pokemon.vstatus``: the engine would crash on either before it reads its list, and no move names either.  Said
    here so that the day the lists are made right is a declared difference."""

    @quiet
    def test_the_engine_crashes_on_them_before_it_reads_its_lists(self):
        for name in KEPT_OFF_BY_A_SUBSTITUTE + THE_PROTECT_FAMILY + COUNTED:
            if name in THE_59:
                continue
            env, players, pkm, foe, log, outlet = _world()
            with self.assertRaises(KeyError):
                mon.add_vstate(log, pkm, env, players, name, None, foe)
        self.assertEqual(sorted(set(KEPT_OFF_BY_A_SUBSTITUTE + THE_PROTECT_FAMILY + COUNTED) - set(THE_59)),
                         ['drowsy', 'spikeshield'])


if __name__ == '__main__':
    unittest.main()
