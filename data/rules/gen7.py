"""The numbers of the rules of the seventh generation (stage 5 of the refactor, docs/plans/STAGE5_RULES.md, section 3.5).

Each line has the number the seventh generation plays by, where it comes from (the simulator of Pokémon Showdown or
Bulbapedia), and what the engine uses today and where: on 2026-12-11 the engine works four of them out with another
value (pending entries 47-50).  The engine does not read this file yet.  Each number becomes a rule fix of its own:
the engine reads it here, the differences of the games it changes are declared, a new baseline is recorded.

To review "is this the seventh generation's rule?" these numbers are read on this page only.
"""

# How often a move strikes a critical hit, by the stages of the chance (0 to 3 and more).  Showdown: Gen 7 has 1/24
# at stage 0; the sixth generation had 1/16.  Today: ``lib/functions.py`` ``get_ct`` gives 1/16 at stage 0 (pending
# entry 48); ``engine/queries.py`` ``crit_chance`` asks it.
CRIT_RATE = (1 / 24, 1 / 8, 1 / 2, 1)


def STAGE_MULT(stage):                                     # noqa: N802 (the name is the proposal's)
    """The multiplier of a stat at a stage from -6 to 6.  Showdown and Bulbapedia agree.  Today: the same numbers, in
    ``lib/functions.py`` ``calc_stat_lv``."""
    return (2 + stage) / 2 if stage >= 0 else 2 / (2 - stage)


def ACC_STAGE_MULT(stage):                                 # noqa: N802 (the name is the proposal's)
    """The multiplier of accuracy and of evasion at a stage: thirds, not halves (+1 is 4/3, +2 is 5/3, -1 is 3/4).
    Showdown.  Today: ``engine/queries.py`` ``accuracy`` and ``stat_values`` take ``calc_stat_lv`` for them, the
    halves (pending entry 49)."""
    return (3 + stage) / 3 if stage >= 0 else 3 / (3 - stage)


# The damage of a hit is multiplied by one of sixteen equal shares, 85 to 100 percent.  Showdown.  Today:
# ``main/utils.py`` ``calc_dmg`` multiplies by what ``env.rng.uniform(0.85, 1)`` gives: any number in between
# (pending entry 50).
DAMAGE_ROLLS = tuple(range(85, 101))

# The multiplier of a move of the field's type under the three terrains (Electric, Grassy, Psychic).  Showdown:
# 1.5 in the seventh generation, 1.3 from the eighth.  Today: 1.3 in ``engine/queries.py`` ``damage`` ("the field",
# pending entry 47).
TERRAIN_POWER = 1.5

# How often a confused Pokemon hurts itself instead of using its move.  Showdown: one third.  Today: 0.3 in
# ``main/utils.py`` ``resolve_move`` (pending entry 48).
CONFUSION_SELF_HIT = 1 / 3

# Every move's PP is multiplied by this.  The project's own choice, not a rule of the game: ``main/pokemon.py``
# ``Pokemon.__init__``, ``int(move['pp'] * 1.6)``.
PP_MULTIPLIER = 1.6
