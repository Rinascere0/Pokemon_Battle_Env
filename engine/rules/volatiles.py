"""The volatile statuses, declared (stage 5 of the refactor, batch 5c: docs/plans/STAGE5_RULES.md, sections 3.6 and 5c).

A Pokemon keeps its volatile statuses in ``Pokemon.vstatus`` (engine/pokemon.py): a number for each of the 59 keys, in
the order of the table here -- a count of rounds, a flag (1), the blood of a substitute, or 10000 for what stays
until the Pokemon leaves.  Every key is one row here, and the row says what the engine makes of it today: which moves
name it, how long it lasts and where it is counted down, what ``add_vstate`` stores for it, whether a substitute
keeps it off and Mental Herb takes it off, whether it is one of the protections, and which functions read it.  A row
whose ``read_by`` is empty is ANNOUNCED AND READ BY NO RULE: the move tells its name and nothing comes of it (the
pending entries that name them are cited on their rows).

The lists and numbers the engine held as literals are read from this table (``Pokemon.__init__``, ``add_vstate``,
``end_turn``, ``finish_turn``, ``reset`` in their files).  The rules that read a volatile status are written where
they were: each one's own (``Utils.resolve_move``, ``engine/legality.py``) or another rule's; they become handlers
registered for the key with the second pull request of 5c.  Nothing here changes what the engine does:
tests/test_rules_volatiles.py holds the five places as they were on ``46912f3`` against it, and
tests/test_rules_status_tables.py holds the table against the data and the code.

How long each lasts today
-------------------------
**Counted down at the end of a round** (``lasts == 'round'``, 17 keys: ``COUNTED``): in ``end_turn``, after the
residual damage, one less each round while the Pokemon is on the field at the end of the round; Taunt tells ``-taunt``
when it ends, the binding tells ``-partiallytrapped`` and forgets the move.  The number counted down from is what the
move's row says -- ``condition.duration``: Taunt 3, Encore 3, Disable 5, Embargo 5, Heal Block 5, and 1 for the
one-round ones -- or what the row here says when the move's row says nothing (Confusion 1 to 4 drawn, the binding 4 to
5 drawn, the rest 1).  ``engine.ids.vstatus_turn`` is the same list, read by ``engine/project.py`` too; a test holds the
two equal.

**Of their own** (``lasts == 'own'``, 2 keys): an uproar lasts three rounds, the one it started in included, and
releases its lock at 0 (``end_turn``); a substitute keeps the blood it was made of (a quarter of the HP) and loses it
as it is hit (``damage``).

**Until the Pokemon leaves** (``lasts == 'switch'``, 40 keys): never counted down; ``reset`` sets them all to 0 when
the Pokemon leaves the field.  Fourteen of them have a move row that says how long they should last (Magnet Rise five, Bide
three, Telekinesis three, Laser Focus, Yawn and Charge two, and one round for the other eight) and the engine stores
that number and never counts it: which of today's classes is wrong is a rule fix (pending entries 6, 28-32, 35, 86,
88), not this stage's.

**What ``add_vstate`` stores** (``turns``): the number; ``UNTIL_SWITCH`` (10000) for what stays until the Pokemon
leaves; ``('random', low, high)`` for a count that is drawn -- the row declares the range, ``add_vstate`` draws:
a file of the rule layer does not draw; ``'pool'`` for a substitute; ``None`` for an uproar, of which ``add_vstate``
keeps nothing (its own branch comes before everything else; the lock code of ``effect_move`` keeps its counter).
Rage is handled before everything else too and stays until the Pokemon leaves (its branch writes the 10000 itself).
``needs`` says what must hold for the status to be set at all (Attract: the genders differ; Nightmare: the Pokemon
sleeps -- which crashes today, pending issue 1).

What a row says
---------------
``key``                      the key of ``Pokemon.vstatus``
``names``                    the moves whose row names it (``volatileStatus``), as the move table spells them; ``()``
                             for the eight the engine sets itself (a flinch by a move's secondary effect, the lock of
                             a two-turn move, Lock-On and Mind Reader, Rage, Roost, the recharge)
``lasts``                    ``'round'``, ``'own'`` or ``'switch'``: above
``turns``                    what ``add_vstate`` stores when the move's row gives no duration
``counted``                  counted down at the end of a round (the key is in ``COUNTED``)
``end_told``                 the event told when the count reaches 0
``untraps``                  the trapping move is forgotten when it ends
``kept_off_by_substitute``   a substitute on the Pokemon keeps it off (``add_vstate``)
``taken_off_by_herb``        Mental Herb is used and takes it off as soon as it is set
``protects``                 one of the protections: the consecutive-use check of ``add_vstate`` on
                             ``Pokemon.protect_turn``, and ``Pokemon.protect_move`` is set to the key (what blocks
                             the move is read from ``protect_move`` in ``Utils.check_useful``)
``needs``                    what must hold for it to be set
``read_by``                  ``file:function`` of every function that reads it by its key (a method as
                             ``Class.function``), from the inventory of ``tools/rule_names.py`` -- plus
                             ``Utils.check_useful`` for the protections, which it reads off ``protect_move`` and the
                             inventory cannot see

One name is in the lists of ``add_vstate`` and is no key of ``Pokemon.vstatus``: ``drowsy`` (the list of what a
substitute keeps off).  No move names it; the engine would raise on it before reading its list
(``tests/test_rules_volatiles.py`` says so).  It is kept in ``NOT_KEYS`` so that the day it is cleaned up is a
declared difference.
"""
UNTIL_SWITCH = 10000
BY_ROUND = 'round'             # counted down at the end of a round
ITS_OWN = 'own'                # a counter of its own
UNTIL_IT_LEAVES = 'switch'     # never counted; cleared when the Pokemon leaves the field

MON = 'engine/mon.py:'
QUERIES = 'engine/queries.py:'
SETTLE = 'engine/rules/status_settle.py:'
STATUS_QUERY = 'engine/rules/status_query.py:'
RESOLVE_MOVE = 'engine/utils.py:Utils.resolve_move'
CHECK_USEFUL = 'engine/utils.py:Utils.check_useful'
END_TURN = MON + 'end_turn_countdown'   # the counted keys are counted in the countdown pass (R8)


class Volatile(object):
    """One volatile status."""

    __slots__ = ('key', 'names', 'lasts', 'turns', 'counted', 'end_told', 'untraps', 'kept_off_by_substitute',
                 'taken_off_by_herb', 'protects', 'needs', 'read_by')

    def __init__(self, key, names=(), lasts=UNTIL_IT_LEAVES, turns=1, counted=False, end_told=None, untraps=False,
                 kept_off_by_substitute=False, taken_off_by_herb=False, protects=False, needs=None, read_by=()):
        self.key = key
        self.names = tuple(names)
        self.lasts = lasts
        self.turns = turns
        self.counted = counted
        self.end_told = end_told
        self.untraps = untraps
        self.kept_off_by_substitute = kept_off_by_substitute
        self.taken_off_by_herb = taken_off_by_herb
        self.protects = protects
        self.needs = needs
        self.read_by = tuple(read_by)

    def drawn_from(self):
        """``(low, high)`` when the count is drawn by the code that settles (the layer does not draw), ``None``
        when it is the number ``turns``."""
        return self.turns[1:] if isinstance(self.turns, tuple) else None

    def __repr__(self):
        return 'Volatile(%r, names=%r, lasts=%r, turns=%r, counted=%r)' % (
            self.key, self.names, self.lasts, self.turns, self.counted)


def _table(*rows):
    """``{key: row}`` in the order the rows are written: the order of ``Pokemon.vstatus``."""
    return {row.key: row for row in rows}


# ---- the keys of Pokemon.vstatus, in the order of its dict ----
# "announced only": no rule reads it.  The pending entry that names it is cited where there is one.
VOLATILES = _table(
    Volatile('aquaring', ('Aqua Ring',),
             read_by=(SETTLE + 'aqua_ring_at_end_of_turn', MON + 'end_turn_aqua_ring')),
    Volatile('attract', ('Attract',), turns=UNTIL_SWITCH, taken_off_by_herb=True, needs='the genders differ',
             read_by=(SETTLE + 'apply_attract', SETTLE + 'attract_stops_move', 'engine/rules/ability_status.py:oblivious',
                      RESOLVE_MOVE, MON + 'cure_vstatus', MON + 'faint', MON + 'switch')),
    Volatile('banefulbunker', ('Baneful Bunker',), BY_ROUND, counted=True, protects=True,
             read_by=(SETTLE + 'bunker_contact',)),
    Volatile('bide', ('Bide',), BY_ROUND, 3, counted=True,
             read_by=('engine/rules/moves_settle.py:bide_gate', MON + 'damage', 'engine/utils.py:Utils._abort_move')),
    Volatile('partiallytrapped', ('Bind', 'Clamp', 'Fire Spin', 'Infestation', 'Magma Storm', 'Sand Tomb',
                                  'Snap Trap', 'Thunder Cage', 'Whirlpool', 'Wrap'), BY_ROUND, ('random', 4, 5),
             counted=True, end_told='-partiallytrapped', untraps=True,
             read_by=(SETTLE + 'apply_binding', MON + 'end_turn_trapped', SETTLE + 'binding_at_end_of_turn', STATUS_QUERY + 'is_trapped')),
    Volatile('charge', ('Charge',), BY_ROUND, 2, counted=True,
             read_by=(STATUS_QUERY + 'charge_power', QUERIES + 'power')),
    Volatile('confusion', ('Confuse Ray', 'Flatter', 'Supersonic', 'Swagger', 'Sweet Kiss', 'Teeter Dance'),
             ITS_OWN, ('random', 2, 5), counted=False, end_told='-confusion', kept_off_by_substitute=True,
             read_by=(SETTLE + 'apply_confusion', 'engine/rules/ability_status.py:own_tempo',
                      'engine/rules/ability_query.py:tangled_feet', RESOLVE_MOVE, SETTLE + 'confusion_stops_move',
                      MON + 'add_vstate')),
    Volatile('curse', ('Curse',), turns=UNTIL_SWITCH,
             read_by=('engine/rules/moves_status.py:curse', SETTLE + 'curse_at_end_of_turn', MON + 'end_turn_curse')),
    Volatile('defensecurl', ('Defense Curl',)),                                           # announced only
    Volatile('destinybond', ('Destiny Bond',),
             read_by=(MON + 'damage', 'engine/utils.py:Utils._clear_destiny_bond',
                      'engine/rules/moves_settle.py:destiny_bond_gate')),
    Volatile('protect', ('Detect', 'Protect'), BY_ROUND, counted=True, protects=True,
             read_by=(QUERIES + 'damage', CHECK_USEFUL)),
    Volatile('cantescape', (), kept_off_by_substitute=True),                               # announced only
    Volatile('disable', ('Disable',), BY_ROUND, 5, counted=True, taken_off_by_herb=True,
             read_by=(SETTLE + 'apply_disable', STATUS_QUERY + 'disable_limits_move',
                      'engine/rules/ability_hit.py:cursed_body')),
    Volatile('electrify', ('Electrify',), BY_ROUND, 1, counted=True,
             read_by=(STATUS_QUERY + 'electrify_move_type', 'engine/utils.py:Utils._execute_move')),
    Volatile('embargo', ('Embargo',), BY_ROUND, counted=True, kept_off_by_substitute=True,
             read_by=(QUERIES + 'item_in_force',)),
    Volatile('encore', ('Encore',), BY_ROUND, 3, counted=True, end_told='-encore', taken_off_by_herb=True,
             read_by=(SETTLE + 'apply_encore', SETTLE + 'encore_overrides_move', STATUS_QUERY + 'encore_limits_move',
                      END_TURN, RESOLVE_MOVE, MON + 'cure_vstatus')),
    Volatile('endure', ('Endure',), BY_ROUND, counted=True, protects=True,
             read_by=(MON + 'to_faint', SETTLE + 'apply_protection',)),
    Volatile('flinch', (), BY_ROUND, counted=True, kept_off_by_substitute=True, read_by=(RESOLVE_MOVE,)),
    Volatile('focusenergy', ('Focus Energy',), read_by=(QUERIES + 'crit_chance',)),
    Volatile('followme', ('Follow Me',), BY_ROUND, counted=True),                         # announced only
    Volatile('foresight', ('Foresight', 'Odor Sleuth'), turns=UNTIL_SWITCH),              # announced only
    Volatile('gastroacid', ('Gastro Acid',)),                                             # announced only
    Volatile('grudge', ('Grudge',)),                                                      # announced only
    Volatile('healblock', ('Heal Block',), BY_ROUND, 5, counted=True, kept_off_by_substitute=True,
             taken_off_by_herb=True,
             read_by=(STATUS_QUERY + 'heal_block_limits_move', SETTLE + 'heal_block_stops_move',
                      SETTLE + 'heal_block_prevents_heal', RESOLVE_MOVE, MON + 'heal')),
    Volatile('helpinghand', ('Helping Hand',), BY_ROUND, 1, counted=True),                # doubles-only (fails in Singles)
    Volatile('imprison', ('Imprison',)),                                                  # announced only
    Volatile('ingrain', ('Ingrain',),
             read_by=(SETTLE + 'ingrain_at_end_of_turn', SETTLE + 'ingrain_blocks_phaze',
                      STATUS_QUERY + 'ingrain_traps', 'engine/queries.py:imm_ground', MON + 'end_turn_ingrain',
                      MON + 'can_force_switch')),
    Volatile('kingsshield', ("King's Shield",), BY_ROUND, counted=True, protects=True,
             read_by=(SETTLE + 'shield_contact',)),
    Volatile('laserfocus', ('Laser Focus',), BY_ROUND, 2, counted=True,
             read_by=(STATUS_QUERY + 'laser_focus_crit', QUERIES + 'crit_chance')),
    Volatile('leechseed', ('Leech Seed',), kept_off_by_substitute=True, read_by=(MON + 'end_turn_leech_seed',)),
    Volatile('lockedmove', ()),                                                           # announced only: the lock keeps its own
    Volatile('magiccoat', ('Magic Coat',), BY_ROUND, counted=True, read_by=('engine/utils.py:Utils._execute_move',)),
    Volatile('lockon', (), BY_ROUND, 2, counted=True, kept_off_by_substitute=True,
             read_by=(QUERIES + 'always_hits', 'engine/rules/moves_status.py:lock_on', MON + 'switch')),
    Volatile('rage', (), turns=UNTIL_SWITCH, read_by=(MON + 'add_vstate', MON + 'damage')),   # handled before anything else
    Volatile('magnetrise', ('Magnet Rise',), BY_ROUND, 5, counted=True, end_told='-magnetrise',
             read_by=('engine/queries.py:imm_ground',)),
    Volatile('maxguard', ('Max Guard',)),                                                 # announced only; its row says one round
    Volatile('minimize', ('Minimize',)),                                                  # announced only
    Volatile('miracleeye', ('Miracle Eye',)),                                             # announced only
    Volatile('nightmare', ('Nightmare',), turns=UNTIL_SWITCH, kept_off_by_substitute=True, needs='it is asleep',
             read_by=(SETTLE + 'apply_nightmare', SETTLE + 'nightmare_at_end_of_turn', MON + 'end_turn_nightmare',
                      'engine/rules/moves_settle.py:uproar_after_attack',
                      SETTLE + 'before_sleep_move')),   # set on a sleeping bearer only; awake it ends (issue 1)
    Volatile('noretreat', ('No Retreat',)),                                               # announced only
    Volatile('obstruct', ('Obstruct',)),                                                  # announced only; its row says one round
    Volatile('octolock', ('Octolock',)),                                                  # announced only
    Volatile('powder', ('Powder',), BY_ROUND, 1, counted=True,
             read_by=(SETTLE + 'powder_blocks_fire', 'engine/utils.py:Utils._execute_move')),
    Volatile('powertrick', ('Power Trick',)),                                             # announced only
    Volatile('ragepowder', ('Rage Powder',), BY_ROUND, 1, counted=True),                  # doubles-only redirection
    Volatile('smackdown', ('Smack Down', 'Thousand Arrows'), turns=UNTIL_SWITCH,
             read_by=('engine/queries.py:imm_ground',)),
    Volatile('snatch', ('Snatch',), BY_ROUND, 1, counted=True,
             read_by=(SETTLE + 'snatch_steals_move', 'engine/utils.py:Utils._execute_move')),
    Volatile('spikyshield', ('Spiky Shield',), BY_ROUND, counted=True, protects=True,
             read_by=(SETTLE + 'spikes_contact',)),
    Volatile('spotlight', ('Spotlight',), BY_ROUND, 1, counted=True),                     # doubles-only redirection
    Volatile('stockpile', ('Stockpile',)),                                                # announced only
    Volatile('substitute', ('Substitute',), ITS_OWN, 'pool',
             read_by=(SETTLE + 'substitute_blocks_status', SETTLE + 'substitute_blocks_volatile', MON + 'boost', MON + 'damage',
                      'engine/rules/moves_query.py:knock_off_power', 'engine/rules/moves_status.py:entrainment')),
    Volatile('tarshot', ('Tar Shot',)),                                                   # announced only
    Volatile('taunt', ('Taunt',), BY_ROUND, 3, counted=True, end_told='-taunt', taken_off_by_herb=True,
             read_by=(SETTLE + 'apply_taunt', 'engine/rules/ability_status.py:oblivious', STATUS_QUERY + 'taunt_limits_move', RESOLVE_MOVE)),
    Volatile('telekinesis', ('Telekinesis',), BY_ROUND, 3, counted=True, end_told='-telekinesis', kept_off_by_substitute=True,
             read_by=('engine/queries.py:imm_ground',)),
    Volatile('torment', ('Torment',), turns=UNTIL_SWITCH, taken_off_by_herb=True,
             read_by=(STATUS_QUERY + 'torment_limits_move',)),
    Volatile('uproar', (), ITS_OWN, turns=None,
             read_by=(SETTLE + 'uproar_blocks_sleep', MON + 'add_vstate', MON + '_sleep_blocked', END_TURN,
                      'engine/pokemon.py:Pokemon.set_lock',
                      'engine/rules/moves_settle.py:uproar_after_attack')),             # handled before anything else
    Volatile('yawn', ('Yawn',), BY_ROUND, 2, counted=True,
             read_by=(SETTLE + 'apply_yawn', SETTLE + 'yawn_at_end_of_turn', END_TURN, MON + 'end_turn_countdown', MON + 'add_vstate')),
    Volatile('roost', (), BY_ROUND, counted=True,
             read_by=('engine/queries.py:calc_type_buff', 'engine/queries.py:imm_ground')),
    Volatile('mustrecharge', (), read_by=(STATUS_QUERY + 'must_recharge', SETTLE + 'recharge_stops_move', RESOLVE_MOVE)),
)

# the keys ``end_turn`` counts down at the end of a round, in its order: ``engine.ids.vstatus_turn`` as it stands
# (a test holds the two equal)
COUNTED = ('taunt', 'encore', 'flinch', 'followme', 'roost', 'protect', 'disable', 'magiccoat',
           'partiallytrapped', 'lockon', 'embargo', 'healblock', 'spikyshield', 'kingsshield', 'banefulbunker',
           'endure', 'magnetrise', 'telekinesis', 'yawn',
           'laserfocus', 'bide', 'charge', 'electrify', 'helpinghand', 'powder', 'ragepowder', 'snatch', 'spotlight')
# what ``finish_turn`` ends once the limits of the next turn are decided
ENDED_AT_FINISH = ('roost',)
# volatile statuses transferred by Baton Pass (Gen 7 copyvolatile)
BATON_PASS = (
    'aquaring', 'cantescape', 'confusion', 'curse', 'embargo', 'focusenergy',
    'gastroacid', 'healblock', 'ingrain', 'leechseed', 'lockon', 'magnetrise',
    'powertrick', 'substitute', 'telekinesis',
)
# the names that are in the lists of ``add_vstate`` and are no key of ``Pokemon.vstatus`` (above)
NOT_KEYS = ('drowsy',)
# the functions that read the table instead of a list or a number of their own
READ_BY_TABLE = ('engine/pokemon.py:Pokemon.__init__', MON + 'add_vstate', END_TURN, MON + 'finish_turn', MON + 'reset',
                 MON + 'switch')


def kept_off_by_a_substitute():
    """The keys a substitute on the Pokemon keeps off, in the order of the table, and the name that is no key."""
    return tuple(key for key, row in VOLATILES.items() if row.kept_off_by_substitute) + ('drowsy',)


def taken_off_by_mental_herb():
    """The keys Mental Herb takes off, in the order of the table."""
    return tuple(key for key, row in VOLATILES.items() if row.taken_off_by_herb)


def protections():
    """The keys of the protections, in the order of the table."""
    return tuple(key for key, row in VOLATILES.items() if row.protects)


def announced_only():
    """``{key: (the pending entry that names it, or None)}`` of the keys no rule reads."""
    return {key: None for key, row in VOLATILES.items() if not row.read_by}
