"""The six statuses, declared (stage 5 of the refactor, batch 5c: docs/plans/STAGE5_RULES.md, sections 3.6 and 5c).

A Pokemon's status is kept in ``Pokemon.status`` (engine/pokemon.py): the key of its row, or None; its counter in
``Pokemon.status_turn``.  Every status is one row here, and the row says what the engine makes of it today: what the
log is told when it is given, what its counter is set to then and where it is counted, which types ``add_status``
keeps it off, what it takes at the end of a round, what it changes elsewhere, and which functions read it.
``engine/mon.py`` reads the table when a status is given (``add_status``) and when the Pokemon leaves (``reset``).
The rules that read a status are its own (``Utils.resolve_move``: sleep, freeze, paralysis -- handlers with the
second pull request of 5c) or another rule's (abilities, items, moves: their batches).  Nothing here changes what the
engine does: tests/test_rules_volatiles.py holds ``add_status`` as it was on ``46912f3`` against it, and
tests/test_rules_status_tables.py holds the table against the data and the code.

========  ==========  =====================================  ==================  =============================
key       told as     its counter                             kept off             at the end of a round
========  ==========  =====================================  ==================  =============================
``brn``   burned      1, never counted                        the Fire type        a sixteenth (halved for Fire)
``slp``   asleep      1 to 3, drawn; counted in resolve_move   --                   an eighth with Nightmare
``tox``   badly       1; one more a round; back to 1 on       Poison and Steel    (n - 1) sixteenths
          poisoned    leaving the field
``psn``   poisoned    1, never counted                        Poison and Steel    an eighth
``par``   paralysed   1, never counted                        --                   --
``frz``   frozen      1, never counted                        --                   --
========  ==========  =====================================  ==================  =============================

What a row says
---------------
``key``             the key the status is stored under (the key of the table)
``name``            what the log is told (``engine.ids.full_status``; a test holds the two equal)
``turns``           what ``status_turn`` is set to when the status is given: a number, or ``('random', low, high)``
                    -- the row declares the range; ``add_status`` draws (a file of the rule layer does not draw)
``counted``         the function that counts it down: ``None`` when nothing does
``back_on_switch``  the counter is put back to 1 when the Pokemon leaves the field (``reset``)
``immune_types``    the types ``add_status`` keeps the status off; ``()`` when there is none.  Electric is not kept
                    off paralysis and Ice is not kept off freeze here, only in ``engine/queries.py`` ``turned_away``
                    (pending issue 62): the row says what ``add_status`` does.
``takes``           what it takes at the end of a round (``end_turn``): said here, read by nobody -- the lines that
                    do it are still written by status in ``end_turn``
``does``            what it changes elsewhere: said here, read by nobody
``read_by``         ``file:function`` of every function that reads the status by its key (a method as
                    ``Class.function``), from the inventory of ``tools/rule_names.py``

The abilities that keep a status off (Flower Veil, Insomnia, Water Bubble, Immunity, Magma Armor, Limber) and the
items that cure one (Lum Berry) are other rules': they stay in ``add_status`` until their batches (5d, 5e).
"""
RESOLVE_MOVE = 'engine/utils.py:Utils.resolve_move'
END_TURN = 'engine/mon.py:end_turn_status_damage'   # the status tolls stand in the status pass of the stream (R8)


class Status(object):
    """One status."""

    __slots__ = ('key', 'name', 'turns', 'counted', 'back_on_switch', 'immune_types', 'takes', 'does', 'read_by')

    def __init__(self, key, name, turns=1, counted=None, back_on_switch=False, immune_types=(), takes='', does='',
                 read_by=()):
        self.key = key
        self.name = name
        self.turns = turns
        self.counted = counted
        self.back_on_switch = back_on_switch
        self.immune_types = tuple(immune_types)
        self.takes = takes
        self.does = does
        self.read_by = tuple(read_by)

    def drawn_from(self):
        """``(low, high)`` when the count is drawn by the code that settles (the layer does not draw), ``None``
        when it is the number ``turns``."""
        return self.turns[1:] if isinstance(self.turns, tuple) else None

    def __repr__(self):
        return 'Status(%r, name=%r, turns=%r, counted=%r, back_on_switch=%r, immune_types=%r)' % (
            self.key, self.name, self.turns, self.counted, self.back_on_switch, self.immune_types)


def _table(*rows):
    """``{key: row}`` in the order the rows are written."""
    return {row.key: row for row in rows}


# in the order of engine.ids.full_status
STATUSES = _table(
    Status('brn', 'burned', immune_types=('Fire',),
           takes='a sixteenth of its HP, halved for a Fire type (damage is told the type)',
           does='the damage of physical moves halved, not with Guts and not Facade (engine/queries.py damage); '
                'Facade doubled; Flare Boost: special damage x1.5; Sparkling Aria cures it (add_vstate)',
           read_by=('engine/rules/ability_status.py:block_burn', 'engine/rules/ability_status.py:synchronize',
                    'engine/rules/moves_status.py:refresh',
                    END_TURN, 'engine/queries.py:damage', 'engine/rules/ability_query.py:flare_boost',
                    'engine/queries.py:turned_away')),
    Status('slp', 'asleep', turns=('random', 1, 3), counted=RESOLVE_MOVE,
           takes='a quarter of its HP while it has Nightmare',
           does='it cannot act until the counter is out (Sleep Talk goes on); waking clears Nightmare; an uproar on '
                'the field keeps it from falling asleep; its counter is not shown to the other side (engine/project.py)',
           read_by=('engine/mon.py:add_status', 'engine/mon.py:_sleep_blocked',
                    'engine/rules/ability_status.py:block_sleep',
                    'engine/rules/status_settle.py:apply_nightmare', 'engine/project.py:_tell_mon',
                    'engine/project.py:_tell_mine',
                    'engine/rules/field_settle.py:the_electric_terrain_before_status',
                    'engine/rules/moves_settle.py:uproar_after_attack',
                    'engine/rules/moves_settle.py:snore_gate',
                    'engine/rules/moves_settle.py:sleep_talk_gate',
                    'engine/rules/moves_status.py:rest',
                    'engine/rules/status_settle.py:before_sleep_move',
                    'engine/rules/status_settle.py:nightmare_at_end_of_turn',
                    'engine/rules/status_settle.py:yawn_at_end_of_turn',
                    'engine/rules/abilities.py:bad_dreams')),
    Status('tox', 'badly poisoned', counted=END_TURN, back_on_switch=True, immune_types=('Poison', 'Steel'),
           takes='(n - 1) sixteenths of its HP, n one more each round -- not with Poison Heal',
           does='Merciless always crits it (engine/rules/ability_query.py merciless); its counter is not shown to the other side',
           read_by=('engine/views.py:_seen', 'engine/rules/ability_status.py:block_poison', 'engine/rules/ability_status.py:synchronize',
                    'engine/rules/moves_status.py:venom_drench', 'engine/rules/moves_status.py:refresh',
                    END_TURN, 'engine/rules/abilities.py:poison_heal', 'engine/rules/ability_query.py:merciless',
                    'engine/rules/ability_query.py:toxic_boost', 'engine/rules/ability_query.py:corrosion',
                    'engine/queries.py:turned_away')),
    Status('psn', 'poisoned', immune_types=('Poison', 'Steel'),
           takes='an eighth of its HP -- not with Poison Heal',
           does='Merciless always crits it (engine/rules/ability_query.py merciless)',
           read_by=('engine/views.py:_seen', 'engine/rules/ability_status.py:block_poison', 'engine/rules/ability_status.py:synchronize',
                    'engine/rules/moves_status.py:venom_drench', 'engine/rules/moves_status.py:refresh',
                    END_TURN, 'engine/rules/abilities.py:poison_heal', 'engine/rules/ability_query.py:merciless',
                    'engine/rules/ability_query.py:toxic_boost', 'engine/rules/ability_query.py:corrosion',
                    'engine/queries.py:turned_away')),
    Status('par', 'paralysed', immune_types=('Electric',),
           takes='nothing',
           does='its speed halved, not with Quick Feet (engine/queries.py stat_values); a quarter of the time it '
                'cannot act (Utils.resolve_move)',
           read_by=('engine/rules/ability_status.py:block_paralysis', 'engine/rules/ability_status.py:synchronize',
                    'engine/rules/moves_status.py:refresh',
                    'engine/queries.py:stat_values', 'engine/queries.py:turned_away',
                    'engine/rules/status_settle.py:before_paralyzed_move')),
    Status('frz', 'frozen', immune_types=('Ice',),
           takes='nothing',
           does='it cannot act until it thaws: a fifth of the time each time it is to act; seven thawing moves '
                'clear freeze and execute (before_frozen_move)',
           read_by=('engine/rules/ability_status.py:block_freeze', 'engine/rules/status_settle.py:before_frozen_move')),
)
