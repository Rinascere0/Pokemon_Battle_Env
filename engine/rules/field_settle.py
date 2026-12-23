"""The handlers of the field states on the SETTLE side (stage 5 of the refactor, batch 5b: docs/plans/STAGE5_RULES.md,
section 5b).

Where ``engine/mon.py`` (``add_status``, ``end_turn``, ``switch``), ``engine/env.py`` (``Env.step``) and
``engine/utils.py`` (``switch_on``, ``resolve_move``) compared the weather, the terrain, a side condition or a slot
condition by name, they ask the registry of the field now (``engine.hooks``: ``ask_field``, ``ask_side``,
``ask_slot``).  A handler is one function for one state of the field at one hook point.  It gets only what is at hand
at its point -- the field, the log, the Pokemon/seats and the primitives/helpers the point passes --, tells the log
through ``engine.events.emit`` (guarded by ``tests/test_engine_report.py``), never draws a random number, and imports
nothing of ``engine.mon``, ``main.*`` or ``engine.queries``.

What a handler does at each point:

====================  ======================================================  =========================================
hook point            given besides ``env``                                   effect / answer
====================  ======================================================  =========================================
``before_status``     ``log``, ``pkm``, ``players``; terrain: ``status``,     emits and returns ``True`` when the
                      ``imm_ground``                                          status is turned away
``end_of_turn``       terrain: ``log``, ``pkm``, ``players``, ``imm_ground``, heals, hurts or cures status; Wish counts
                      ``heal``; weather: ``log``, ``pkm``, ``players``,       down and heals when its turn reaches 0
                      ``damage``, ``weather_protected``; slot (Wish):
                      ``log``, ``player``, ``players``, ``heal``
``switch_in``         slot: ``log``, ``pkm``, ``players``, ``heal``,          slot (asked with ``first=True``): heals,
                      ``cure_status``; terrain: ``log``, ``pkm``,             cures status, clears itself and returns
                      ``players``, ``use_item``, ``boost``                    ``True``; terrain: consumes matching seed
``entry_hazards``     ``log``, ``pkm``, ``players``, ``grounded``,            applies hazard in source order
                      ``imm_poison``, ``add_status``, ``damage``, ``boost``   (toxicspikes, spikes, stickyweb, rock)
``before_move``       ``log``, ``target``, ``move``, ``players``              emits and returns ``True`` when stopped
``before_priority``   ``log``, ``target``, ``players``                        emits and returns ``True`` when stopped
====================  ======================================================  =========================================

Not here, on purpose (the plan's section 10): rules owned by an ability or move rather than by the field state --
the weather abilities (``engine/rules/abilities.py``, batch 5d), Weather Ball and Solar Beam/Solar Blade (``engine/utils.py``, 5g),
Morning Sun/Moonlight/Synthesis and Shore Up (``engine/rules/moves_status.py``, 5f), Brick Break/Psychic Fangs breaking screens
(``engine/utils.py``, 5g), Sand Force (pending issue 54, 5d), and ``Utils.step_turn_pkm`` (unused test helper).
Known quirks carried verbatim: Electric Terrain stops sleep regardless of groundedness (pending 177), Crafty Shield
checks ``move['target'] == 'common'`` (pending 191), and Psychic Terrain stops any non-zero priority move regardless
of groundedness.
"""
from engine.events import emit
from engine.hooks import field

from engine.ids import logType



# ---- before a status is applied (engine/mon.py add_status)


@field('before_status', 'mistyterrain')
def the_misty_terrain_before_status(env, log, pkm, players, imm_ground, **given):
    if not imm_ground(pkm, env):
        emit(log, actor=pkm, event='+mistyterrain', players=players)
        return True


@field('before_status', 'electricterrain')
def the_electric_terrain_before_status(env, log, pkm, players, status, imm_ground, **given):
    if status == 'slp' and not imm_ground(pkm, env):
        emit(log, actor=pkm, event='+electricterrain', players=players)
        return True


@field('before_status', 'safeguard')
def safeguard_before_status(env, log, pkm, players, bypass_sub=False, **given):
    if not bypass_sub:
        emit(log, actor=pkm, event='+safeguard', players=players)
        return True


@field('before_stat_drop', 'mist')
def mist_before_stat_drop(env, log, pkm, players, source=None, bypass_sub=False, **given):
    if source is not None and source is not pkm and not bypass_sub:
        emit(log, actor=pkm, event='+mist', players=players)
        return True


# ---- end of the turn (engine/mon.py end_turn, engine/env.py Env.step)


@field('end_of_turn', 'grassyterrain')
def the_grassy_terrain_at_end_of_turn(env, log, pkm, players, imm_ground, heal, **given):
    if pkm.alive and not imm_ground(pkm, env):
        if pkm.HP < pkm.maxHP:
            emit(log, actor=pkm, event='+grassyterrain', players=players)
        heal(log, pkm, env, players, 0, 1 / 16)


@field('end_of_turn', 'hail')
def hail_at_end_of_turn(env, log, pkm, players, damage, weather_protected=False, **given):
    # a Magic Guard keeps the buffet off too -- the line used to be told for a damage the funnel kept
    # off (the user's word 2026-12-22: it must not be told at all), as the hazards below already ask
    if (not weather_protected and pkm.item != 'Safety Goggles' and pkm.ability != 'Magic Guard'
            and pkm.alive):
        if 'Ice' not in pkm.attr:
            emit(log, actor=pkm, event='+hail', players=players)
            damage(log, pkm, env, players, 0, 1 / 16)


@field('end_of_turn', 'Sandstorm')
def a_sandstorm_at_end_of_turn(env, log, pkm, players, damage, weather_protected=False, **given):
    if (not weather_protected and pkm.item != 'Safety Goggles' and pkm.ability != 'Magic Guard'
            and pkm.alive):
        if not set(pkm.attr).intersection(set(['Ground', 'Rock', 'Steel'])):
            emit(log, actor=pkm, event='+Sandstorm', players=players)
            damage(log, pkm, env, players, 0, 1 / 16)


@field('end_of_turn', 'Wish')
def a_wish_at_end_of_turn(env, log, player, players, heal, **given):
    slot = env.get_slotcond(player)
    slot['Wish']['turn'] -= 1
    if slot['Wish']['turn'] == 0:
        emit(log, actor=player.get_pivot(), event='+wish', players=players)
        heal(log, player.get_pivot(), env, players, slot['Wish']['val'], blockable=True)
        slot['Wish'] = None


@field('future_attack', 'future')
def future_attack_at_end_of_turn(env, log, player, players, resolve, **given):
    slot = env.get_slotcond(player)
    entry = slot['future']
    entry['turn'] -= 1
    if entry['turn'] == 0:
        slot['future'] = None
        resolve(env, players, player, entry)


# ---- switching in: slot conditions (engine/mon.py switch, asked with first=True in source elif order)


@field('switch_in', 'healingwish')
def healing_wish_on_switch(env, log, pkm, players, heal, cure_status, **given):
    emit(log, actor=pkm, event='+healingwish', players=players)
    heal(log, pkm, env, players, pkm.maxHP)
    cure_status(log, pkm, env, players)
    env.get_slotcond(pkm)['healingwish'] = 0
    return True


@field('switch_in', 'lunardance')
def lunar_dance_on_switch(env, log, pkm, players, heal, cure_status, **given):
    emit(log, actor=pkm, event='+lunardance', players=players)
    heal(log, pkm, env, players, pkm.maxHP)
    cure_status(log, pkm, env, players)
    pkm.pp = pkm.maxpp.copy()
    env.get_slotcond(pkm)['lunardance'] = 0
    return True


@field('switch_in', 'heal')
def z_heal_on_switch(env, log, pkm, players, heal, cure_status, **given):
    heal(log, pkm, env, players, pkm.maxHP)
    cure_status(log, pkm, env, players)
    env.get_slotcond(pkm)['heal'] = 0
    return True


# ---- switching in: terrain seeds (engine/utils.py switch_on)


@field('switch_in', 'electricterrain')
def the_electric_terrain_on_switch(env, log, pkm, players, use_item, boost, **given):
    if pkm.item == 'Electric Seed':
        emit(log, actor=pkm, event='use item', players=players)
        use_item(log, pkm, env, players)
        boost(log, pkm, env, players, 'def', 1)


@field('switch_in', 'grassyterrain')
def the_grassy_terrain_on_switch(env, log, pkm, players, use_item, boost, **given):
    if pkm.item == 'Grassy Seed':
        emit(log, actor=pkm, event='use item', players=players)
        use_item(log, pkm, env, players)
        boost(log, pkm, env, players, 'def', 1)


@field('switch_in', 'psychicterrain')
def the_psychic_terrain_on_switch(env, log, pkm, players, use_item, boost, **given):
    if pkm.item == 'Psychic Seed':
        emit(log, actor=pkm, event='use item', players=players)
        use_item(log, pkm, env, players)
        boost(log, pkm, env, players, 'spd', 1)


@field('switch_in', 'mistyterrain')
def the_misty_terrain_on_switch(env, log, pkm, players, use_item, boost, **given):
    if pkm.item == 'Misty Seed':
        emit(log, actor=pkm, event='use item', players=players)
        use_item(log, pkm, env, players)
        boost(log, pkm, env, players, 'spd', 1)


# ---- entry hazards (engine/mon.py switch, registered in source order: toxicspikes, spikes, stickyweb, stealthrock)


@field('entry_hazards', 'toxicspikes')
def toxic_spikes_on_entry(env, log, pkm, players, grounded, imm_poison, add_status, **given):
    if not grounded:
        return
    side = env.get_sidecond(pkm)
    if 'Poison' in pkm.attr:
        side['toxicspikes'] = 0
        emit(log, actor=pkm, event='-toxicspikes', players=players)
    elif not imm_poison(pkm):
        emit(log, actor=pkm, event='+toxicspikes', players=players)
        if side['toxicspikes'] == 1:
            add_status(log, pkm, env, players, 'psn')
        else:
            add_status(log, pkm, env, players, 'tox')


@field('entry_hazards', 'spikes')
def spikes_on_entry(env, log, pkm, players, grounded, damage, **given):
    if not grounded:
        return
    if pkm.ability != 'Magic Guard':
        emit(log, actor=pkm, event='+spikes', players=players)
        damage(log, pkm, env, players, 0, perc=env.get_sidecond(pkm)['spikes'] / 8)


@field('entry_hazards', 'stickyweb')
def sticky_web_on_entry(env, log, pkm, players, grounded, boost, **given):
    if not grounded:
        return
    emit(log, actor=pkm, event='+stickyweb', players=players)
    opp = players[1 - pkm.pid]
    foe = opp.get_pivot() if opp.pivot >= 0 else None
    boost(log, pkm, env, players, 'spe', -1, src=foe, bypass_sub=True)


@field('entry_hazards', 'stealthrock')
def stealth_rock_on_entry(env, log, pkm, players, damage, **given):
    if pkm.ability != 'Magic Guard':
        emit(log, actor=pkm, event='+stealthrock', players=players)
        damage(log, pkm, env, players, 0, perc=1 / 8, attr='Rock')


# ---- before a move executes (engine/utils.py resolve_move)


@field('before_move', 'craftyshield')
def crafty_shield_before_move(env, log, target, move, players, **given):
    if (move['category'] == 'Status'
            and move['target'] not in ('self', 'all', 'allySide', 'allyTeam', 'foeSide', 'adjacentAllyOrSelf')):
        emit(log, actor=target, event='+craftyshield', players=players)
        return True


@field('before_move', 'matblock')
def mat_block_before_move(env, log, target, move, players, **given):
    if (move['category'] != 'Status' and 'protect' in move['flags']
            and move['target'] not in ('self', 'all', 'allySide', 'allyTeam', 'adjacentAllyOrSelf')):
        emit(log, actor=target, event='+matblock', players=players)
        return True


@field('before_move', 'wideguard')
def wide_guard_before_move(env, log, target, move, players, **given):
    if move['target'] in ('allAdjacent', 'allAdjacentFoes'):
        emit(log, actor=target, event='+wideguard', players=players)
        return True


@field('before_priority', 'psychicterrain')
def the_psychic_terrain_before_priority(env, log, target, players, grounded=True, **given):
    if grounded:
        emit(log, actor=target, event='+psychicterrain', players=players)
        return True


@field('before_priority', 'quickguard')
def quick_guard_before_priority(env, log, target, players, **given):
    emit(log, actor=target, event='+quickguard', players=players)
    return True
