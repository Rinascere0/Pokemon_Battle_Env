"""The registries of the rule layer: where a rule is written from stage 5 of the refactor on (docs/plans/STAGE5_RULES.md,
section 3.2).

A rule of an ability, an item, a field state or a volatile status is a handler registered for its NAME at one of the
HOOK POINTS: the places where the code compared names before.  A rule of one move is a handler registered for the
move's name.  The batches of stage 5 move the rules in one class at a time: the first is the field states (batch 5b:
``engine/rules/field_query.py`` on the query side and ``engine/rules/field_settle.py`` on the settle side), which
``engine/queries.py``, ``engine/queries.py``, ``engine/mon.py``, ``engine/env.py`` and ``engine/utils.py`` ask for; the
other registries stay empty until their batch comes.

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

The keys of the field states are those of ``engine/rules/field.py`` (batch 5b): ``field`` refuses a key that is not
a state of the field, as the others refuse an id that is not in the tables of names.  The table of the volatile
statuses is that of ``engine/rules/volatiles.py`` (batch 5c): ``volatile`` refuses a key that is not there, as
the others refuse an id that is not in the tables of names.

The field is not one name but states that may be on together, so it is asked otherwise::

    ask_field('power_and_damage', env, move_type=sk_type, category=ctg)      # the terrain, the weather, the pseudo-weathers
    ask_field('stats', env, ('weather',), ability, values)                   # the weather only, what the point gives positionally
    ask_side('power_and_damage', env, target.pid, category=ctg)              # the side conditions of one side

Each answers a list: in the order the handlers were registered within a kind and the kinds in the order named, what
the handlers of the states that are ON answer that is not ``None`` (``[]`` when nothing is).  A state is on as the
code read it before: the terrain and the weather that are in force, and for the others the value the field keeps
being truthy.  What the point gives is handed to every handler after ``env``, by keyword or positionally; the
questions the engine asks most (``stat_values`` and ``item_in_force``: close to a hundred thousand times in sixty
games) pass it positionally, which costs a third less.  The handler modules are imported at the bottom of this file,
so that a process that asks a registry has the handlers; nobody else imports them.
"""
import data.dex as dex
import engine.rules.field as field_states
import engine.rules.statuses as status_states
import engine.rules.volatiles as volatile_statuses


class UnknownName(ValueError):
    """An id was registered that is not in the tables of names."""


class RegisteredTwice(ValueError):
    """Two handlers were registered for one name at one hook point."""


# the hook points of the plan's section 3.3: (name, side, where the code compared names on 2026-12-11)
HOOK_POINTS = (
    ('before_entry_hazards', 'settle', 'engine/mon.py switch: before settling entry hazards'),
    ('suppress_abilities', 'query', 'Utils.switch_on: ability activates first to suppress other abilities (Neutralizing Gas)'),
    ('switch_in', 'settle', 'Utils.switch_on: entry abilities, the seeds, the Air Balloon announcement'),
    ('before_switch_out', 'settle', 'engine/mon.py switch: before resetting the outgoing Pokemon'),
    ('switch_out', 'settle', 'reset, switch: what happens to the one that leaves'),
    ('entry_hazards', 'settle', 'switch: the spikes a Pokemon is sent into'),
    ('before_turn', 'settle', 'Utils.open_turn: start-of-turn move declaration before priority moves (Focus Punch)'),
    ('ignore_target_ability', 'query', 'Utils.resolve_move: whether a move suppresses the target ability'),
    ('ignore_stat_stages', 'query', 'Utils.resolve_move: whether the opposing stat stages are ignored'),
    ('sleep_countdown', 'query', 'Utils.resolve_move: sleep turn decrement step (Early Bird)'),
    ('prevent_flinch', 'settle', 'Utils.resolve_move: ability prevents flinch'),
    ('after_flinch', 'settle', 'Utils.resolve_move: reacting to flinch after its announcement'),
    ('pp_cost', 'query', 'Utils.resolve_move: extra PP charged by the target'),
    ('move_type', 'query', 'Utils.resolve_move: type and power changes before copying the move'),
    ('before_move_use', 'settle', 'Utils.resolve_move: move fails right after use announcement'),
    ('block_self_destruct', 'settle', 'Utils.resolve_move: ability prevents explosive moves'),
    ('prepare_move', 'settle', 'Utils.resolve_move: the user changes its type or forme'),
    ('reflect_move', 'settle', 'Utils.resolve_move: ability reflects a reflectable move'),
    ('before_move', 'settle', 'Utils.resolve_move, its first half: before a move is used'),
    ('protect_contact', 'settle', 'Utils.check_useful: the effect of making contact with a protection'),
    ('break_protect', 'settle', 'Utils.check_useful: move breaks through Protect'),
    ('before_priority', 'settle', 'Utils.resolve_move: Psychic Terrain and Quick Guard stop a move of priority'),
    ('before_move_gate', 'settle', 'Utils.resolve_move: pre-hit move gate before move_hits'),
    ('before_charge', 'settle', 'engine/effects/attack.py apply_charge_and_off_field: skip charge turn (Power Herb)'),
    ('targets_self', 'query', 'Utils.resolve_move: whether a move dynamically targets its user (non-Ghost Curse)'),
    ('before_hit_effect', 'settle', 'Utils.move_hits: move side effect on Hit before effect_move'),
    ('on_miss', 'settle', 'Utils.move_hits: move crash penalty when useful != Hit'),
    ('block_held_item', 'query', 'engine/queries.py item_in_force: the holder cannot use its item'),
    ('block_berry_use', 'query', 'engine/queries.py item_in_force: one side prevents berries'),
    ('keep_item', 'query', 'engine/queries.py keeps_item / Pokemon.can_lose_item: the holder keeps its item'),
    ('weight', 'query', 'engine/queries.py weight_of'),
    ('paralysis_speed', 'query', 'engine/queries.py stat_values: skip the speed penalty from paralysis'),
    ('poison_immunity', 'query', 'engine/queries.py imm_poison'),
    ('can_choose', 'query', 'engine/legality.py can_choose: whether a move may be selected'),
    ('trap_opponent', 'query', 'engine/legality.py switch_limit: an opposing ability prevents switching'),
    ('bypass_trap', 'query', 'engine/legality.py switch_limit: held item lets the holder escape traps'),
    ('always_hits', 'query', 'engine/queries.py always_hits: bypass the accuracy check'),
    ('critical_stage', 'query', 'engine/queries.py crit_chance: additional critical stages'),
    ('fixed_damage', 'query', 'engine/queries.py fixed_damage: move-specific fixed damage'),
    ('power', 'query', 'engine/queries.py power: move-specific base power calculation'),
    ('attack_defense', 'query', 'engine/queries.py attack_defense: move-specific offensive/defensive stat choice'),
    ('damage_modifier', 'query', 'engine/queries.py damage: move-specific damage multiplier'),
    ('type_effectiveness', 'query', 'engine/queries.py calc_type_buff: move-specific type effectiveness rule'),
    ('stab', 'query', 'engine/queries.py damage: an ability changes the same-type multiplier'),
    ('ignore_burn_damage_penalty', 'query', 'engine/queries.py damage: bypass physical damage penalty'),
    ('offensive_damage_early', 'query', 'engine/queries.py damage: attacker ability before aura'),
    ('damage_aura', 'query', 'engine/queries.py damage: aura present on either side'),
    ('reverse_aura', 'query', 'engine/queries.py damage: reverses Dark Aura / Fairy Aura (Aura Break)'),
    ('offensive_damage_late', 'query', 'engine/queries.py damage: attacker ability after aura'),
    ('offensive_damage_item', 'query', 'engine/queries.py damage: attacker held item multiplier and spend'),
    ('defensive_damage_item', 'query', 'engine/queries.py damage: defender held resist berry multiplier and spend'),
    ('defensive_damage', 'query', 'engine/queries.py damage: defender modifiers after the field'),
    ('reaches_off_field', 'query', 'engine/queries.py turned_away: whether a move reaches an off-field target'),
    ('turned_away_status', 'query', 'engine/queries.py turned_away: move-specific status immunity'),
    ('bypass_status_immunity', 'query', 'engine/queries.py turned_away and engine/mon.py add_status: bypass type immunity to status (Corrosion)'),
    ('absorb_move', 'query', 'engine/queries.py turned_away: type absorption before groundedness'),
    ('block_by_move_flag', 'query', 'engine/queries.py turned_away: immunity based on a move flag'),
    ('block_ohko', 'query', 'engine/queries.py turned_away: ability blocks OHKO moves (Sturdy)'),
    ('bypass_type_immunity', 'query', 'engine/queries.py turned_away: bypass a type immunity'),
    ('block_by_effectiveness', 'query', 'engine/queries.py turned_away: immunity based on effectiveness'),
    ('accuracy_target', 'query', 'engine/queries.py accuracy: defender multiplier'),
    ('accuracy_late', 'query', 'engine/queries.py accuracy: attacker multiplier after defender'),
    ('stats', 'query', 'engine/queries.py stat_values'),
    ('power_and_damage', 'query', 'engine/queries.py power and damage'),
    ('critical_hit', 'query', 'engine/queries.py crit_chance, Utils.calc_dmg'),
    ('accuracy', 'query', 'engine/queries.py accuracy'),
    ('priority', 'query', 'engine/queries.py priority'),
    ('turned_away', 'query', 'engine/queries.py turned_away, engine/queries.py imm_poison, Utils.check_useful'),
    ('grounded', 'query', 'engine/queries.py imm_ground: whether a state of the field keeps every Pokemon off the ground'),
    ('item_in_force', 'query', 'engine/queries.py item_in_force'),
    ('before_damage', 'settle', 'engine/mon.py damage: whether incoming damage is blocked'),
    ('damage', 'settle', 'engine/mon.py damage: modify the damage amount'),
    ('bypass_substitute', 'query', 'engine/mon.py damage: whether the attacker bypasses a substitute'),
    ('block_hit', 'settle', 'engine/mon.py damage: interception after a substitute is checked'),
    ('after_damage', 'settle', 'engine/mon.py damage: a Pokemon was hurt'),
    ('after_dealing_damage', 'settle', 'engine/mon.py damage: the attacker knocked out a Pokemon'),
    ('after_opponent_faints', 'settle', 'engine/mon.py damage: the opposing Pokemon fainted'),
    ('berry_threshold', 'query', 'engine/mon.py damage: whether a berry can be used at half health'),
    ('recovery_berry', 'settle', 'engine/mon.py damage: HP recovery berries before Emergency Exit'),
    ('after_recovery_berries', 'settle', 'engine/mon.py damage: after recovery berries and before stat berries'),
    ('stat_berry', 'settle', 'engine/mon.py damage: stat-raising pinch berries after Emergency Exit'),
    ('before_faint', 'settle', 'engine/mon.py to_faint: item survival before Endure'),
    ('before_forced_switch', 'settle', 'engine/mon.py can_force_switch: what prevents a forced switch'),
    ('before_field_status', 'settle', 'engine/mon.py add_status: ability protection after terrain'),
    ('before_status', 'settle', 'engine/mon.py add_status'),
    ('after_status_type', 'settle', 'engine/mon.py add_status: protection after type immunity'),
    ('after_status', 'settle', 'engine/mon.py add_status: a newly applied status'),
    ('before_volatile_guard', 'settle', 'engine/mon.py add_vstate: protection before choosing the duration'),
    ('before_volatile', 'settle', 'engine/mon.py add_vstate'),
    ('before_volatile_duration', 'settle', 'engine/mon.py add_vstate: protection before a duration is drawn'),
    ('after_volatile', 'settle', 'engine/mon.py add_vstate: item response after a volatile status is set'),
    ('before_heal', 'settle', 'engine/mon.py heal: volatile prevents HP recovery (Heal Block)'),
    ('heal', 'settle', 'engine/mon.py heal'),
    ('boost', 'settle', 'engine/mon.py boost: change the attempted stat delta'),
    ('before_stat_drop', 'settle', 'engine/mon.py boost: protection against a negative stat change'),
    ('after_stat_drop', 'settle', 'engine/mon.py boost: response after a stat fell'),
    ('hit_count', 'query', 'Utils.effect_move: fixed multi-hit count from an ability or move'),
    ('hit_powers', 'settle', 'Utils.effect_move: per-hit base powers for party-based multi-hit moves (Beat Up)'),
    ('extra_hit', 'query', 'Utils.effect_move: second-hit scale for single-hit damaging moves (Parental Bond)'),
    ('before_hits', 'settle', 'Utils.effect_move: attacking move setup before the damage loop'),
    ('on_hit', 'settle', 'Utils.effect_move: attacking move effect on each landed hit'),
    ('contact_before_item', 'settle', 'Utils.effect_move: contact reactions before Rocky Helmet'),
    ('contact_item', 'settle', 'Utils.effect_move: defending item contact reaction'),
    ('contact_after_item', 'settle', 'Utils.effect_move: contact reactions after Rocky Helmet'),
    ('item_after_hit', 'settle', 'Utils.effect_move: ability may take the target item after a hit'),
    ('after_hit_by_move', 'settle', 'Utils.effect_move: defender reaction to a damaging hit even on KO (Cursed Body)'),
    ('after_hit_switch', 'settle', 'Utils.move_after_hit: held item or move switch after a hit'),
    ('after_move_damage', 'settle', 'Utils.effect_move: attacker item damage after an attacking move'),
    ('after_attack', 'settle', 'Utils.effect_move: attacking move lock/cleanup before Shell Bell'),
    ('after_move_heal', 'settle', 'Utils.effect_move: attacker item heal after an attacking move'),
    ('after_attack_item', 'settle', 'Utils.effect_move: attacking move effects after Shell Bell'),
    ('remove_secondary_effects', 'query', 'Utils.effect_move: ability drops secondary effects'),
    ('prevent_secondary_effect', 'settle', 'Utils.effect_move: ability blocks an effect on the target'),
    ('secondary_chance', 'query', 'Utils.effect_move: modify chance of a secondary effect'),
    ('secondary_effect', 'settle', 'Utils.effect_move: custom secondary effect when secondary procs'),
    ('after_secondary_effect', 'settle', 'Utils.effect_move: additional ability effect after a secondary proc'),
    ('prevent_recoil', 'settle', 'Utils.effect_move: ability prevents recoil'),
    ('block_critical_hit', 'query', 'Utils.calc_dmg: the rolled critical hit is suppressed'),
    ('move_effect', 'settle', 'Utils.effect_move: inside what a move does'),
    ('before_residual', 'settle', 'engine/mon.py end_turn_regen: the order-5 heals (Poison Heal, then Leftovers)'),
    ('after_terrain_end_of_turn', 'settle', 'engine/mon.py end_turn_regen: Black Sludge, with the order-5 heals'),
    ('poison_damage', 'query', 'engine/mon.py end_turn_status_damage: whether poison damage is skipped'),
    ('weather_at_end_of_turn', 'settle', 'engine/mon.py end_turn_weather: before weather damage'),
    ('boost_at_end_of_turn', 'settle', 'engine/mon.py end_turn_abilities: with the free end-of-turn abilities'),
    ('end_of_turn', 'settle', 'engine/mon.py end_turn_abilities: the free end-of-turn abilities (Harvest, Bad Dreams, Shed Skin)'),
    ('future_attack', 'settle', 'Utils.step_future: delayed Future Sight / Doom Desire strike at end of turn'),
    ('may_switch_or_act', 'query', 'engine/legality.py, engine/mon.py can_force_switch'),
    ('item_used_or_lost', 'settle', 'engine/mon.py use_item and lose_item'),
    ('ally_item_used', 'settle', 'engine/mon.py use_item: ally passes held item when an ally consumes its item (Symbiosis)'),
    ('before_ability_replaced', 'query', 'engine/mon.py set_ability: whether a move can replace an ability'),
    ('ability_replaced', 'settle', 'engine/mon.py set_ability'),
)
POINTS = tuple(point for point, _, _ in HOOK_POINTS)
QUERY_POINTS = tuple(point for point, side, _ in HOOK_POINTS if side == 'query')
KINDS = dex.KINDS                                      # what has a table of names: an ability, an item, a move

ABILITY_HOOKS = {point: {} for point in POINTS}        # {hook point: {the ability's name: its handler}}
ITEM_HOOKS = {point: {} for point in POINTS}           # {hook point: {the item's name: its handler}}
FIELD_HOOKS = {point: {} for point in POINTS}          # {hook point: {the field state's key: its handler}}
STATUS_HOOKS = {point: {} for point in POINTS}         # {hook point: {the status key: its handler}}
VOLATILE_HOOKS = {point: {} for point in POINTS}       # {hook point: {the volatile status's key: its handler}}
MOVE_HOOKS = {}                                        # {the move's name: its handler} (5f status moves)
MOVE_POINT_HOOKS = {point: {} for point in POINTS}     # {hook point: {the move's name: its handler}} (5g moves)
# the handlers of the field states by kind, as they register: {hook point: {the kind of the state: its handlers}}.
# The weather and the terrain have one state in force: {the key: its handler}, looked up by it.  The pseudo-weathers,
# the side conditions and the slot conditions may be on together: a tuple of (the key, its handler) in the order the
# handlers registered (the order of the module of the handlers: where the rules multiplied factors, it is the order
# they multiplied them in).
ONE_AT_A_TIME = ('weather', 'terrain')
TOGETHER = ('pseudo', 'side', 'slot')
FIELD_AT = {point: {kind: ({} if kind in ONE_AT_A_TIME else ()) for kind in field_states.TABLES} for point in POINTS}
FIELD_KINDS = tuple(field_states.TABLES)              # weather, terrain, pseudo, side, slot


def _put(table, point, name, handler):
    if point is not None and point not in table:
        raise ValueError('there is no hook point named %r (the points are %s)' % (point, ', '.join(POINTS)))
    where = table if point is None else table[point]
    if name in where:
        raise RegisteredTwice('%s has two handlers at %s: %r and %r' % (name, point or 'its move', where[name].__name__,
                                                                       handler.__name__))
    where[name] = handler
    if table is FIELD_HOOKS:
        kind = field_states.kind_of(name)
        if kind in ONE_AT_A_TIME:
            FIELD_AT[point][kind][name] = handler
        else:
            FIELD_AT[point][kind] += ((name, handler),)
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
    """Register a handler for a field state at a hook point: ``key`` is the key the state is stored under in
    ``engine/rules/field.py``; anything else is refused when it is registered."""
    try:
        field_states.kind_of(key)
    except KeyError:
        raise UnknownName('%r is not a state of the field: a handler can only be registered for a key of the tables '
                          'of engine/rules/field.py' % (key,))
    return lambda handler: _put(FIELD_HOOKS, point, key, handler)


def status(point, key):
    """Register a handler for a major status by its stored key."""
    if key not in status_states.STATUSES:
        raise UnknownName('%r is not a status of the table in engine/rules/statuses.py' % (key,))
    return lambda handler: _put(STATUS_HOOKS, point, key, handler)


def volatile(point, key):
    """Register a handler for a volatile status at a hook point: ``key`` is a key of ``engine/rules/volatiles.py``
    (batch 5c); anything else is refused when it is registered."""
    if key not in volatile_statuses.VOLATILES:
        raise UnknownName('%r is not a volatile status: a handler can only be registered for a key of the table of '
                          'engine/rules/volatiles.py' % (key,))
    return lambda handler: _put(VOLATILE_HOOKS, point, key, handler)


def move(name_or_point, name_id=None):
    """Register a move handler: ``@move(name_id)`` for ``MOVE_HOOKS``, or ``@move(point, name_id)`` for a hook point."""
    if name_id is None:
        name = _named('move', name_or_point)
        return lambda handler: _put(MOVE_HOOKS, None, name, handler)
    name = _named('move', name_id)
    return lambda handler: _put(MOVE_POINT_HOOKS, name_or_point, name, handler)


def ask(registry, point, name, *args, **given):
    """At ``point``, what the handler registered for ``name`` answers with what the point gives; ``None`` when no
    handler is registered for it (also when the name is ``None``: the ability or the item is not in force)."""
    handler = registry[point].get(name)
    return None if handler is None else handler(*args, **given)


def ask_move(name, **given):
    """What the handler of the move ``name`` answers; ``None`` when the move has none."""
    handler = MOVE_HOOKS.get(name)
    return None if handler is None else handler(**given)


THE_FIELD = ('terrain', 'weather', 'pseudo')          # the states of the whole field, in the order the rules asked


def ask_field(point, env, kinds=THE_FIELD, /, *given, **named):
    """At ``point``, what the handlers registered for the states of the whole field that are ON answer with what the
    point gives and ``env``: a list, a kind at a time in the order of ``kinds`` (the terrain and the weather: the one
    that is in force, if a handler is registered for it; the pseudo-weathers: those that are on, in the order their
    handlers were registered), an answer that is ``None`` left out.  What the point gives is handed to every handler
    after ``env``, as it was given: positionally (``given``) or by keyword (``named``)."""
    at = FIELD_AT[point]
    if len(kinds) == 1:
        kind = kinds[0]
        if kind == 'weather':
            state = env.weather
            if state is None:
                return []
            handler = at['weather'].get(state)
            if handler is None:
                return []
            answer = handler(env, *given, **named)
            return [] if answer is None else [answer]
        if kind == 'pseudo':
            pw = env.pseudo_weather
            answers = None
            for key, handler in at['pseudo']:
                if pw[key]:
                    answer = handler(env, *given, **named)
                    if answer is not None:
                        if answers is None:
                            answers = [answer]
                        else:
                            answers.append(answer)
            return [] if answers is None else answers
        state = env.terrain
        if state is None:
            return []
        handler = at['terrain'].get(state)
        if handler is None:
            return []
        answer = handler(env, *given, **named)
        return [] if answer is None else [answer]
    answers = None
    for kind in kinds:
        if kind == 'pseudo':
            pw = env.pseudo_weather
            for key, handler in at[kind]:
                if pw[key]:
                    answer = handler(env, *given, **named)
                    if answer is not None:
                        if answers is None:
                            answers = [answer]
                        else:
                            answers.append(answer)
        else:
            state = env.weather if kind == 'weather' else env.terrain
            if state is not None:
                handler = at[kind].get(state)
                if handler is not None:
                    answer = handler(env, *given, **named)
                    if answer is not None:
                        if answers is None:
                            answers = [answer]
                        else:
                            answers.append(answer)
    return [] if answers is None else answers


def ask_side(point, env, pkm, /, *given, **named):
    """The same for the side conditions that are on on the side ``pkm`` sits at, in the order their handlers were
    registered (where the rules multiplied factors, it is the order they multiplied them in).  The conditions of that
    side are had from the field as the rule had them before it moved here: ``env.get_sidecond(pkm)``."""
    answers = None
    conditions = env.get_sidecond(pkm)
    for key, handler in FIELD_AT[point]['side']:
        if conditions[key]:
            answer = handler(env, *given, **named)
            if answer is not None:
                if answers is None:
                    answers = [answer]
                else:
                    answers.append(answer)
    return [] if answers is None else answers


def ask_slot(point, env, pkm, /, *given, first=False, **named):
    """The same for the slot conditions of the Pokemon ``pkm`` that are on (``env.get_slotcond(pkm)``).  With
    ``first=True``, stops after the first handler that answers something other than ``None``."""
    answers = None
    conditions = env.get_slotcond(pkm)
    for key, handler in FIELD_AT[point]['slot']:
        if conditions[key]:
            answer = handler(env, *given, **named)
            if answer is not None:
                if first:
                    return [answer]
                if answers is None:
                    answers = [answer]
                else:
                    answers.append(answer)
    return [] if answers is None else answers


def registered():
    """``{kind: {hook point or 'move': [the names registered there]}}``: what the coverage report counts as implemented."""
    move_reg = {'move': sorted(MOVE_HOOKS)}
    for point, names in MOVE_POINT_HOOKS.items():
        if names:
            move_reg[point] = sorted(names)
    out = {'move': move_reg}
    for kind, table in (('ability', ABILITY_HOOKS), ('item', ITEM_HOOKS), ('field', FIELD_HOOKS),
                       ('status', STATUS_HOOKS), ('volatile', VOLATILE_HOOKS)):
        out[kind] = {point: sorted(names) for point, names in table.items() if names}
    return out


# The handlers of the rule layer, imported here and nowhere else: a process that asks a registry has them.  At the
# end of the file because the handler modules take their decorators from it (batch 5b: the field states on the query
# side and on the settle side; the other kinds come with their batches).
import engine.rules.field_query  # noqa: E402,F401
import engine.rules.field_settle  # noqa: E402,F401
import engine.rules.status_query  # noqa: E402,F401
import engine.rules.status_settle  # noqa: E402,F401
import engine.rules.abilities  # noqa: E402,F401
import engine.rules.ability_status  # noqa: E402,F401
import engine.rules.ability_entry  # noqa: E402,F401
import engine.rules.ability_move  # noqa: E402,F401
import engine.rules.ability_hit  # noqa: E402,F401
import engine.rules.ability_query  # noqa: E402,F401
import engine.rules.item_settle  # noqa: E402,F401
import engine.rules.item_query  # noqa: E402,F401
import engine.rules.moves_status  # noqa: E402,F401
import engine.rules.moves_settle  # noqa: E402,F401
import engine.rules.moves_query  # noqa: E402,F401
