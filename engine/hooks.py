"""The registries of the rule layer: where a rule is written from stage 5 of the refactor on (docs/plans/STAGE5_RULES.md,
section 3.2).

A rule of an ability, an item, a field state or a volatile status is a handler registered for its NAME at one of the
HOOK POINTS: the places where the code compared names before.  A rule of one move is a handler registered for the
move's name.  Until the batches after 5a move the rules in, the registries are empty and nothing in the engine asks
them: no file of the engine imports this module yet.

How a handler is registered (the names are the data's ids; the registries are indexed by the names the engine
compares by)::

    @ability('end_of_turn', 'speedboost')
    def speed_boost_end_of_turn(pkm, env, players, **given):
        ...

    @move('sleeptalk')
    def sleep_talk(user, target, move, **given):
        ...

At import time the decorator looks the id up in the tables of names (``data/dex.py``): an id that is not there is a
name the engine could never compare by, so it is an error there and then.  That is the first of the three
self-checks of the plan (``tests/test_rules_registry.py`` makes sure it really raises).

At a hook point the code asks::

    ask(ABILITY_HOOKS, 'end_of_turn', pkm.ability, pkm=pkm, env=env, players=players)

A Pokemon has one ability and one item, so one lookup answers: the handler registered for that name at that
point, or ``None``.  A handler gets only what is at hand at its point (the log, the Pokemon, the field, the two
seats, and what the point itself gives), never asks a registry itself, and a handler at a query-side point (the
ones marked ``query`` in ``HOOK_POINTS``) neither tells the log, nor draws a random number, nor changes anything.

The tables of the volatile statuses and of the field states are made in the batches 5c and 5b; until then
``volatile`` and ``field`` check the hook point only.
"""
import data.dex as dex


class UnknownName(ValueError):
    """An id was registered that is not in the tables of names."""


class RegisteredTwice(ValueError):
    """Two handlers were registered for one name at one hook point."""


# the hook points of the plan's section 3.3: (name, side, where the code compared names on 2026-12-11)
HOOK_POINTS = (
    ('switch_in', 'settle', 'Utils.switch_on: entry abilities, the seeds, the Air Balloon announcement'),
    ('switch_out', 'settle', 'reset, switch: what happens to the one that leaves'),
    ('entry_hazards', 'settle', 'switch: the spikes a Pokemon is sent into'),
    ('before_move', 'settle', 'Utils.resolve_move, its first half: before a move is used'),
    ('stats', 'query', 'engine/queries.py stat_values'),
    ('power_and_damage', 'query', 'engine/queries.py power and damage'),
    ('critical_hit', 'query', 'engine/queries.py crit_chance, Utils.calc_dmg'),
    ('accuracy', 'query', 'engine/queries.py accuracy'),
    ('priority', 'query', 'engine/queries.py priority'),
    ('turned_away', 'query', 'engine/queries.py turned_away, lib/functions.py imm_ground and imm_poison, Utils.check_useful'),
    ('item_in_force', 'query', 'engine/queries.py item_in_force'),
    ('damage', 'settle', 'engine/mon.py damage and to_faint: a Pokemon is hurt, is about to faint'),
    ('after_damage', 'settle', 'engine/mon.py damage: a Pokemon was hurt'),
    ('after_dealing_damage', 'settle', 'engine/mon.py damage: the other Pokemon fainted'),
    ('before_status', 'settle', 'engine/mon.py add_status'),
    ('before_volatile', 'settle', 'engine/mon.py add_vstate'),
    ('heal', 'settle', 'engine/mon.py heal'),
    ('boost', 'settle', 'engine/mon.py boost: before a stat falls, after it changed'),
    ('move_effect', 'settle', 'Utils.effect_move: inside what a move does'),
    ('end_of_turn', 'settle', 'engine/mon.py end_turn'),
    ('may_switch_or_act', 'query', 'engine/legality.py, engine/mon.py can_force_switch'),
    ('item_used_or_lost', 'settle', 'engine/mon.py use_item and lose_item'),
    ('ability_replaced', 'settle', 'engine/mon.py set_ability'),
)
POINTS = tuple(point for point, _, _ in HOOK_POINTS)
QUERY_POINTS = tuple(point for point, side, _ in HOOK_POINTS if side == 'query')
KINDS = dex.KINDS                                      # what has a table of names: an ability, an item, a move

ABILITY_HOOKS = {point: {} for point in POINTS}        # {hook point: {the ability's name: its handler}}
ITEM_HOOKS = {point: {} for point in POINTS}           # {hook point: {the item's name: its handler}}
FIELD_HOOKS = {point: {} for point in POINTS}          # {hook point: {the field state's key: its handler}}
VOLATILE_HOOKS = {point: {} for point in POINTS}       # {hook point: {the volatile status's key: its handler}}
MOVE_HOOKS = {}                                        # {the move's name: its handler}


def _put(table, point, name, handler):
    if point is not None and point not in table:
        raise ValueError('there is no hook point named %r (the points are %s)' % (point, ', '.join(POINTS)))
    where = table if point is None else table[point]
    if name in where:
        raise RegisteredTwice('%s has two handlers at %s: %r and %r' % (name, point or 'its move', where[name].__name__,
                                                                       handler.__name__))
    where[name] = handler
    return handler


TABLES = {'ability': 'data/abilities.py', 'item': 'data/items.py', 'move': 'data/moves.py'}


def _named(kind, name_id):
    try:
        return dex.name_of(kind, name_id)
    except KeyError:
        raise UnknownName('%r is not the id of an %s in the data tables: a rule can only be registered for a name the '
                          'engine can meet (the ids are in %s)' % (name_id, kind, TABLES[kind]))


def ability(point, name_id):
    """Register a handler for an ability at a hook point."""
    name = _named('ability', name_id)
    return lambda handler: _put(ABILITY_HOOKS, point, name, handler)


def item(point, name_id):
    """Register a handler for an item at a hook point."""
    name = _named('item', name_id)
    return lambda handler: _put(ITEM_HOOKS, point, name, handler)


def field(point, key):
    """Register a handler for a field state at a hook point (the table of the keys comes with batch 5b)."""
    return lambda handler: _put(FIELD_HOOKS, point, key, handler)


def volatile(point, key):
    """Register a handler for a volatile status at a hook point (the table of the keys comes with batch 5c)."""
    return lambda handler: _put(VOLATILE_HOOKS, point, key, handler)


def move(name_id):
    """Register the handler of one move."""
    name = _named('move', name_id)
    return lambda handler: _put(MOVE_HOOKS, None, name, handler)


def ask(registry, point, name, **given):
    """At ``point``, what the handler registered for ``name`` answers with what the point gives; ``None`` when no
    handler is registered for it (also when the name is ``None``: the ability or the item is not in force)."""
    handler = registry[point].get(name)
    return None if handler is None else handler(**given)


def ask_move(name, **given):
    """What the handler of the move ``name`` answers; ``None`` when the move has none."""
    handler = MOVE_HOOKS.get(name)
    return None if handler is None else handler(**given)


def registered():
    """``{kind: {hook point or 'move': [the names registered there]}}``: what the coverage report counts as implemented."""
    out = {'move': {'move': sorted(MOVE_HOOKS)}}
    for kind, table in (('ability', ABILITY_HOOKS), ('item', ITEM_HOOKS), ('field', FIELD_HOOKS), ('volatile', VOLATILE_HOOKS)):
        out[kind] = {point: sorted(names) for point, names in table.items() if names}
    return out
