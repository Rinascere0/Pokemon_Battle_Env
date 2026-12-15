"""The states of the field, declared (stage 5 of the refactor, batch 5b: docs/plans/STAGE5_RULES.md, sections 3.6 and 5b).

``Env`` (engine/env.py) keeps what is on the field in five places.  Every state a battle can have is one row here, and
the row says what the engine makes of it today: the key it is stored under, the name of the move that sets it, how
long it lasts and what makes it last longer, how many may be laid, where it is counted down, and which functions
read it.  ``Env`` reads the tables when it sets a state, when it counts the round down and when it
clears a side.  The rules that READ a state are handlers of the field registered with ``engine.hooks`` -- on the query side
(``engine/rules/field_query.py``, second pull request of 5b) and on the settle side (``engine/rules/field_settle.py``,
third pull request of 5b); the few reads that stay in ``engine/mon.py`` and ``engine/utils.py`` belong to another rule
(Harvest, Weather Ball, Solar Beam, the weather healing moves, Brick Break / Psychic Fangs) or the unused test helper
``Utils.step_turn_pkm``.  Nothing here changes what the
engine does: tests/test_rules_field.py holds the field as it was on master ``52cf2af`` against it.

=====================  ==============================================  ===============================================
table                 what ``Env`` keeps for it                      set, counted down and cleared by
=====================  ==============================================  ===============================================
``WEATHER``           ``weather`` (the one in force),                ``Env.set_weather``; ``Env.step``
                      ``real_weather``, ``weather_turn``
``TERRAIN``           ``terrain``, ``terrain_turn``                  ``Env.set_terrain``; ``Env.step``
``PSEUDO_WEATHER``    ``pseudo_weather``                             ``Env.set_pseudo_weather``; ``Env.step_pseudo_weather``
``SIDE_CONDITIONS``   ``side_condition[side]``                      ``Env.add_sidecond``, ``Env.clear_field``; ``Env.step``
``SLOT_CONDITIONS``   ``slot_condition[side]``                      ``Env.add_slotcond``; ``Env.step`` (Wish)
=====================  ==============================================  ===============================================

How long each lasts today
-------------------------
**The weather and the terrain.**  One of each is in force at a time.  Setting the one that is in force again
changes nothing -- it is not made to last longer --; another one replaces it without a word for the old one.  Five
rounds, eight with the item of the row (the four rocks, a Terrain Extender); the move rows' ``condition.duration`` are
not read.  A weather is kept even under Air Lock and Cloud Nine, which only keep it from being in force (``weather``
against ``real_weather``).  ``Env.step`` tells every round that the weather goes on (``=``) and the round it ends.

**A pseudo-weather.**  Several are in force at once.  Setting one again while it is on switches a room off (Magic
Room, Trick Room, Wonder Room: its end is told) and fails for every other.  Fairy Lock and Ion Deluge last one round,
the others five: the move rows' ``condition.duration`` are not read here either (Fairy Lock's says two).  Fairy Lock
and Ion Deluge are announced and read by no rule.

**A side condition** belongs to the side of the Pokemon the move was used by.  It lasts what its move row says
(``condition.duration``: Tailwind four rounds, the protections that last the round one, the rest five); a layer is
laid without a row and counts one.  Light Clay makes Light Screen, Reflect and Aurora Veil last eight rounds.  Spikes
may be laid three layers and Toxic Spikes two, every other one once: one more fails without a word.  Aurora Veil is
laid only in hail that is in force.  What lasts is counted down at the end of each round and its end is told; the
four hazards are never counted down: Rapid Spin clears them from its own side and Defog from both (``CLEARED``).
Six are announced and read by no rule: Safeguard, Mist, Lucky Chant, Mat Block, Wide Guard and Tailwind (pending
issue 42 names four of them).

**A slot condition** belongs to a side and is for the Pokemon that comes in next.  Wish keeps two rounds and half of
what its user has, and heals whoever is in when the two rounds are over (``Env.step``).  Healing Wish and Lunar Dance
wait, one of a kind, for the Pokemon that comes in (``engine/mon.py`` ``switch``).  ``heal`` is no move's: the Z
effect of a status move writes it (``Utils.resolve_move``) and the Pokemon that comes in is healed without a word.

What a row says
---------------
``key``          the key the state is stored under (the key of its table)
``name``         the move that sets it, as the move table spells it; None when no move does
``turns``        the rounds it lasts: the weather, the terrain and a pseudo-weather as they are set; a side condition
                 laid without a move row (a layer)
``longer``       ``{the item the Pokemon that sets it holds: the rounds it lasts then}``
``layers``       how many may be laid on a side (side conditions)
``needs``        the weather that must be in force for it to be set
``again``        what setting it again while it is on does: ``'off'`` (it ends, and that is told) or ``'fail'``
``counted``      the method of ``Env`` that counts it down at the end of a round; None when nothing does
``initial``      what the field holds when the state is not set
``keeps``        ``'wish'`` for Wish -- what it keeps is its rounds and half of what its user has; every other slot
                 condition is a mark (1) that waits for the next Pokemon of the side
``read_by``      ``file:function`` of every function that reads the state (a method as ``Class.function``)

In ``read_by`` a function of ``engine/rules/`` is a handler of the field registered for the key (``field_query.py``
on the query side, ``field_settle.py`` on the settle side); every other one is another rule's own read of the state
still written in ``engine/mon.py`` or ``engine/utils.py`` until that rule's batch moves it.  The list is both the
accounting of every reader and a guard: a
reader a row names is there and reads its key, and every handler registered for a state is named by its row
(tests/test_rules_field.py).
"""
STEP = 'Env.step'                              # counted down at the end of a round, with the conditions of the sides
PSEUDO_STEP = 'Env.step_pseudo_weather'        # counted down at the end of a round, after the weather and the terrain


class FieldState(object):
    """One state of the field.  A field that does not apply to its kind is left at the default and is not read."""

    __slots__ = ('key', 'name', 'turns', 'longer', 'layers', 'needs', 'again', 'counted', 'initial', 'keeps',
                 'read_by')

    def __init__(self, key, name=None, turns=1, longer=None, layers=1, needs=None, again='fail', counted=None,
                 initial=0, keeps=None, read_by=()):
        self.key = key
        self.name = name
        self.turns = turns
        self.longer = dict(longer or {})
        self.layers = layers
        self.needs = needs
        self.again = again
        self.counted = counted
        self.initial = initial
        self.keeps = keeps
        self.read_by = tuple(read_by)

    def turns_with(self, item):
        """The rounds it lasts when the Pokemon that sets it holds ``item`` (the weather, the terrain)."""
        return self.longer.get(item, self.turns)

    def rounds_of(self, cond, item):
        """The rounds one layer of it lasts (a side condition): what its move row ``cond`` says, or ``turns`` when it
        is laid without one; what the item makes of it comes first."""
        if not cond:
            return self.turns
        return self.longer.get(item, cond['duration'])

    def kept(self, pkm):
        """What the field holds for a slot condition once it is set, of the Pokemon that set it: a Wish -- its
        rounds and half of what its user has --, or the mark 1."""
        if self.keeps == 'wish':
            return {'turn': self.turns, 'val': pkm.maxHP / 2}
        return 1

    def __repr__(self):
        return 'FieldState(%r, name=%r, turns=%r, longer=%r, layers=%r, needs=%r, again=%r, counted=%r)' % (
            self.key, self.name, self.turns, self.longer, self.layers, self.needs, self.again, self.counted)


def _table(*rows):
    """``{key: row}`` in the order the rows are written: the order ``Env`` keeps and tells them in."""
    return {row.key: row for row in rows}


WEATHER = _table(
    # read by: the stats (Solar Power, Chlorophyll), the damage of Fire moves, Thunder and Hurricane, Weather Ball,
    # the healing moves, Solar Beam, Leaf Guard, the end of the turn (Solar Power, Dry Skin, Harvest)
    FieldState('sunnyday', 'Sunny Day', turns=5, longer={'Heat Rock': 8}, counted=STEP, read_by=(
        'engine/rules/field_query.py:the_sun_in_the_stats', 'engine/rules/field_query.py:the_sun_in_the_damage', 'engine/rules/field_query.py:the_sun_in_the_accuracy',
        'engine/rules/ability_status.py:leaf_guard', 'engine/rules/abilities.py:solar_power',
        'engine/rules/abilities.py:dry_skin', 'engine/rules/abilities.py:harvest',
        'engine/rules/moves_status.py:weather_heal', 'engine/rules/moves_settle.py:weather_ball',
        'engine/effects/attack.py:apply_charge_and_off_field')),
    # read by: the stats (Swift Swim), the damage of Water moves, Thunder and Hurricane, Weather Ball, the end of
    # the turn (Dry Skin, Rain Dish, Hydration), the weather healing moves
    FieldState('RainDance', 'Rain Dance', turns=5, longer={'Damp Rock': 8}, counted=STEP, read_by=(
        'engine/rules/field_query.py:the_rain_in_the_stats', 'engine/rules/field_query.py:the_rain_in_the_damage', 'engine/rules/field_query.py:the_rain_in_the_accuracy',
        'engine/rules/abilities.py:dry_skin', 'engine/rules/abilities.py:rain_dish',
        'engine/rules/abilities.py:hydration', 'engine/rules/moves_status.py:weather_heal',
        'engine/rules/moves_settle.py:weather_ball')),
    # read by: the stats (Sand Rush, Sand Veil), Sand Force (damage and weather immunity), Weather Ball, Shore Up,
    # the weather healing moves, the damage of the end of the turn
    FieldState('Sandstorm', 'Sandstorm', turns=5, longer={'Smooth Rock': 8}, counted=STEP, read_by=(
        'engine/rules/field_query.py:a_sandstorm_in_the_stats', 'engine/rules/field_settle.py:a_sandstorm_at_end_of_turn',
        'engine/rules/abilities.py:overcoat', 'engine/rules/abilities.py:sand_force_immunity',
        'engine/rules/ability_query.py:sand_force', 'engine/rules/moves_status.py:weather_heal',
        'engine/rules/moves_status.py:shore_up', 'engine/rules/moves_settle.py:weather_ball')),
    # read by: the stats (Slush Rush, Snow Cloak), Blizzard, Weather Ball, the weather healing moves, the end of
    # the turn (Ice Body, the damage); Aurora Veil is laid only in it (``needs`` below)
    FieldState('hail', 'Hail', turns=5, longer={'Icy Rock': 8}, counted=STEP, read_by=(
        'engine/rules/field_query.py:hail_in_the_stats', 'engine/rules/field_query.py:hail_in_the_accuracy',
        'engine/rules/field_settle.py:hail_at_end_of_turn', 'engine/rules/abilities.py:ice_body',
        'engine/rules/abilities.py:overcoat', 'engine/rules/moves_status.py:weather_heal',
        'engine/rules/moves_settle.py:weather_ball')),
    # primal weathers (pending issue 126): permanent while a holder stays active; block standard weather changes
    FieldState('desolateland', None, turns=0, counted=None, read_by=(
        'engine/rules/field_query.py:the_sun_in_the_stats', 'engine/rules/field_query.py:the_sun_in_the_damage',
        'engine/rules/field_query.py:the_sun_in_the_accuracy', 'engine/rules/field_query.py:desolate_land_blocks_water',
        'engine/rules/ability_status.py:leaf_guard', 'engine/rules/abilities.py:solar_power',
        'engine/rules/abilities.py:dry_skin', 'engine/rules/abilities.py:harvest',
        'engine/rules/moves_status.py:weather_heal', 'engine/rules/moves_settle.py:weather_ball',
        'engine/effects/attack.py:apply_charge_and_off_field')),
    FieldState('primordialsea', None, turns=0, counted=None, read_by=(
        'engine/rules/field_query.py:the_rain_in_the_stats', 'engine/rules/field_query.py:the_rain_in_the_damage',
        'engine/rules/field_query.py:the_rain_in_the_accuracy', 'engine/rules/field_query.py:primordial_sea_blocks_fire',
        'engine/rules/abilities.py:dry_skin', 'engine/rules/abilities.py:rain_dish',
        'engine/rules/abilities.py:hydration', 'engine/rules/moves_status.py:weather_heal',
        'engine/rules/moves_settle.py:weather_ball')),
    FieldState('deltastream', None, turns=0, counted=None, read_by=(
        'engine/rules/field_query.py:delta_stream_in_effectiveness',)),
)

PRIMAL_WEATHERS = frozenset(('desolateland', 'primordialsea', 'deltastream'))
PRIMAL_WEATHER_ABILITY = {
    'desolateland': 'Desolate Land',
    'primordialsea': 'Primordial Sea',
    'deltastream': 'Delta Stream',
}

TERRAIN = _table(
    # read by: sleep is turned away, Surge Surfer speed, the damage of Electric moves, the Electric Seed
    FieldState('electricterrain', 'Electric Terrain', turns=5, longer={'Terrain Extender': 8}, counted=STEP, read_by=(
        'engine/rules/field_query.py:the_electric_terrain_in_the_stats',
        'engine/rules/field_settle.py:the_electric_terrain_before_status', 'engine/rules/field_query.py:the_electric_terrain_in_the_damage', 'engine/rules/field_settle.py:the_electric_terrain_on_switch')),
    # read by: the end of the turn (a sixteenth healed), the damage of Grass and of Ground moves, the Grassy Seed
    FieldState('grassyterrain', 'Grassy Terrain', turns=5, longer={'Terrain Extender': 8}, counted=STEP, read_by=(
        'engine/rules/field_settle.py:the_grassy_terrain_at_end_of_turn', 'engine/rules/field_query.py:the_grassy_terrain_in_the_damage', 'engine/rules/field_settle.py:the_grassy_terrain_on_switch')),
    # read by: statuses are turned away, the damage of Dragon moves, the Misty Seed
    FieldState('mistyterrain', 'Misty Terrain', turns=5, longer={'Terrain Extender': 8}, counted=STEP, read_by=(
        'engine/rules/field_settle.py:the_misty_terrain_before_status', 'engine/rules/field_query.py:the_misty_terrain_in_the_damage', 'engine/rules/field_settle.py:the_misty_terrain_on_switch')),
    # read by: the damage of Psychic moves, moves of priority are stopped, the Psychic Seed
    FieldState('psychicterrain', 'Psychic Terrain', turns=5, longer={'Terrain Extender': 8}, counted=STEP, read_by=(
        'engine/rules/field_query.py:the_psychic_terrain_in_the_damage', 'engine/rules/field_settle.py:the_psychic_terrain_before_priority', 'engine/rules/field_settle.py:the_psychic_terrain_on_switch')),
)

PSEUDO_WEATHER = _table(
    FieldState('fairylock', 'Fairy Lock', turns=2, counted=PSEUDO_STEP,
               read_by=('engine/rules/field_query.py:fairy_lock_in_the_traps',)),
    FieldState('gravity', 'Gravity', turns=5, counted=PSEUDO_STEP, read_by=(
        'engine/rules/field_query.py:gravity_on_the_ground',
        'engine/rules/item_settle.py:air_balloon_switch_in')),
    FieldState('iondeluge', 'Ion Deluge', turns=1, counted=PSEUDO_STEP,
               read_by=('engine/rules/field_query.py:ion_deluge_move_type',)),
    FieldState('magicroom', 'Magic Room', turns=5, again='off', counted=PSEUDO_STEP,
               read_by=('engine/rules/field_query.py:a_magic_room_in_the_items',)),
    FieldState('mudsport', 'Mud Sport', turns=5, counted=PSEUDO_STEP, read_by=('engine/rules/field_query.py:mud_sport_in_the_damage',)),
    FieldState('trickroom', 'Trick Room', turns=5, again='off', counted=PSEUDO_STEP, read_by=(
        'engine/rules/field_query.py:a_trick_room_in_the_order', 'engine/utils.py:Utils.step_turn_pkm')),
    FieldState('watersport', 'Water Sport', turns=5, counted=PSEUDO_STEP, read_by=('engine/rules/field_query.py:water_sport_in_the_damage',)),
    FieldState('wonderroom', 'Wonder Room', turns=5, again='off', counted=PSEUDO_STEP,
               read_by=('engine/rules/field_query.py:a_wonder_room_in_the_stats',)),
)

SIDE_CONDITIONS = _table(
    FieldState('auroraveil', 'Aurora Veil', longer={'Light Clay': 8}, needs='hail', counted=STEP, read_by=(
        'engine/rules/field_query.py:an_aurora_veil_in_the_damage', 'engine/rules/moves_settle.py:break_walls')),
    FieldState('craftyshield', 'Crafty Shield', counted=STEP, read_by=('engine/rules/field_settle.py:crafty_shield_before_move',)),
    FieldState('lightscreen', 'Light Screen', longer={'Light Clay': 8}, counted=STEP, read_by=(
        'engine/rules/field_query.py:a_light_screen_in_the_damage', 'engine/rules/moves_settle.py:break_walls')),
    FieldState('luckychant', 'Lucky Chant', counted=STEP, read_by=('engine/rules/field_query.py:lucky_chant_blocks_crit',)),
    FieldState('matblock', 'Mat Block', counted=STEP, read_by=('engine/rules/field_settle.py:mat_block_before_move',)),
    FieldState('mist', 'Mist', counted=STEP, read_by=('engine/rules/field_settle.py:mist_before_stat_drop',)),
    FieldState('quickguard', 'Quick Guard', counted=STEP, read_by=('engine/rules/field_settle.py:quick_guard_before_priority',)),
    FieldState('reflect', 'Reflect', longer={'Light Clay': 8}, counted=STEP, read_by=(
        'engine/rules/field_query.py:a_reflect_in_the_damage', 'engine/rules/moves_settle.py:break_walls')),
    FieldState('safeguard', 'Safeguard', counted=STEP, read_by=('engine/rules/field_settle.py:safeguard_before_status',)),
    FieldState('spikes', 'Spikes', layers=3, read_by=('engine/rules/field_settle.py:spikes_on_entry',)),
    FieldState('stealthrock', 'Stealth Rock', read_by=('engine/rules/field_settle.py:stealth_rock_on_entry',)),
    FieldState('stickyweb', 'Sticky Web', read_by=('engine/rules/field_settle.py:sticky_web_on_entry',)),
    FieldState('tailwind', 'Tailwind', counted=STEP, read_by=('engine/rules/field_query.py:tailwind_in_the_stats',)),
    FieldState('toxicspikes', 'Toxic Spikes', layers=2, read_by=('engine/rules/field_settle.py:toxic_spikes_on_entry',)),
    FieldState('wideguard', 'Wide Guard', counted=STEP, read_by=('engine/rules/field_settle.py:wide_guard_before_move',)),
)

# what a side is cleared of, in the order it is told (``Env.clear_field``): of its hazards by Rapid Spin and Defog,
# of its walls and what guards it by Defog
CLEARED = {
    'spike': ('stealthrock', 'toxicspikes', 'spikes', 'stickyweb'),
    'wall': ('reflect', 'lightscreen', 'auroraveil', 'safeguard', 'mist'),
}

SLOT_CONDITIONS = _table(
    FieldState('healingwish', 'Healing Wish', read_by=('engine/rules/field_settle.py:healing_wish_on_switch',)),
    FieldState('Wish', 'Wish', turns=2, counted=STEP, initial=None, keeps='wish', read_by=('engine/rules/field_settle.py:a_wish_at_end_of_turn',)),
    FieldState('lunardance', 'Lunar Dance', read_by=('engine/rules/field_settle.py:lunar_dance_on_switch',)),
    FieldState('heal', None, read_by=('engine/rules/field_settle.py:z_heal_on_switch',)),            # the Z effect of a status move writes it
    FieldState('future', None, turns=3, counted='Utils.step_future', initial=None,
               read_by=('engine/rules/field_settle.py:future_attack_at_end_of_turn', 'engine/mon.py:add_future')),
)

TABLES = {'weather': WEATHER, 'terrain': TERRAIN, 'pseudo': PSEUDO_WEATHER, 'side': SIDE_CONDITIONS,
          'slot': SLOT_CONDITIONS}


def kind_of(key):
    """The table a key is in: ``'weather'``, ``'terrain'``, ``'pseudo'``, ``'side'`` or ``'slot'``; a ``KeyError``
    for a key that is not a state of the field."""
    for kind, table in TABLES.items():
        if key in table:
            return kind
    raise KeyError('%r is not a state of the field' % (key,))
