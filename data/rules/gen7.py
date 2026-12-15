"""The numbers of the rules of the seventh generation (stage 5 of the refactor, docs/plans/STAGE5_RULES.md, section 3.5).

Each line has the number the seventh generation plays by and where it comes from (the simulator of Pokémon Showdown or
Bulbapedia).  Since stage 5 rule fixes R2 (pending entries 47-50), the engine reads these constants directly from here:
``engine/queries.py`` (``CRIT_RATE``, ``STAGE_MULT``, ``ACC_STAGE_MULT``), ``engine/rules/field_query.py``
(``TERRAIN_POWER``, ``GRASSY_TERRAIN_HALVED``), ``engine/rules/status_settle.py`` and ``ai/smart_ai/evaluate.py``
(``CONFUSION_SELF_HIT``), and ``engine/utils.py`` (``DAMAGE_ROLLS``).

To review "is this the seventh generation's rule?" these numbers are read on this page only.
"""

# How often a move strikes a critical hit, by the stages of the chance (0 to 3 and more).  Showdown: Gen 7 has 1/24
# at stage 0 (stages 1, 2, 3+ are 1/8, 1/2, 1).  Read by ``engine/queries.py`` ``get_ct`` (pending entry 48 fixed).
CRIT_RATE = (1 / 24, 1 / 8, 1 / 2, 1)


def STAGE_MULT(stage):                                     # noqa: N802 (the name is the proposal's)
    """The multiplier of a stat at a stage from -6 to 6.  Showdown and Bulbapedia agree.  Read by
    ``engine/queries.py`` ``calc_stat_lv``."""
    return (2 + stage) / 2 if stage >= 0 else 2 / (2 - stage)


def ACC_STAGE_MULT(stage):                                 # noqa: N802 (the name is the proposal's)
    """The multiplier of accuracy and of evasion at a stage: thirds, not halves (+1 is 4/3, +2 is 5/3, -1 is 3/4).
    Showdown.  Read by ``engine/queries.py`` ``calc_acc_lv``, ``engine/queries.py`` ``stat_values``, and
    ``engine/views.py`` ``_own`` (pending entry 49 fixed)."""
    return (3 + stage) / 3 if stage >= 0 else 3 / (3 - stage)


# The damage of a hit is multiplied by one of sixteen equal shares, 85 to 100 percent.  Showdown.  Read by
# ``engine/utils.py`` ``calc_dmg`` via ``env.rng.choice(DAMAGE_ROLLS) / 100`` (pending entry 50 fixed).
DAMAGE_ROLLS = tuple(range(85, 101))

# The multiplier of a move of the field's type under the three terrains (Electric, Grassy, Psychic).  Showdown:
# 1.5 in the seventh generation, 1.3 from the eighth.  Read by ``engine/rules/field_query.py`` (pending entry 47 fixed).
TERRAIN_POWER = 1.5

# The three Ground moves halved by Grassy Terrain when the target is grounded.  Showdown (Gen 7 ``data/mods/gen7/moves``).
# Read by ``engine/rules/field_query.py`` ``the_grassy_terrain_in_the_damage`` (pending entry 47 fixed).
GRASSY_TERRAIN_HALVED = ('Earthquake', 'Bulldoze', 'Magnitude')

# How often a confused Pokemon hurts itself instead of using its move.  Showdown: one third.  Read by
# ``engine/rules/status_settle.py`` ``confusion_stops_move`` and ``ai/smart_ai/evaluate.py`` ``act_prob``
# (pending entry 48 fixed).
CONFUSION_SELF_HIT = 1 / 3

# Every move's PP is multiplied by this.  The project's own choice, not a rule of the game: ``engine/pokemon.py``
# ``Pokemon.__init__``, ``int(move['pp'] * 1.6)``.
PP_MULTIPLIER = 1.6
