"""The generic effects of moves (stage 5 of the refactor, docs/plans/STAGE5_RULES.md, section 3.4): what the fields of
the move data say, written once for every move that has the field -- a status given, a volatile status, a change of
stats, fixed damage, several hits, recoil, draining, healing, protection, leaving the field, a field state, a Z
effect.  Each takes its parameters, calls the primitives of ``engine/mon.py`` (``damage``, ``heal``, ``boost``,
``add_status``, ``add_vstate``, ...), and tells the log and draws random numbers in the order of today's code.

The package is made here by batch 5a; the effects come in with the batches 5f and 5g.  The handlers of abilities
and items (5d, 5e) call the primitives of ``engine/mon.py`` directly.
"""
