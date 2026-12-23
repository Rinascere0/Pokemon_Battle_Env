"""Generic attacking-move effect interpreters (stage 5, batch 5g-1).

Extracts the generic attacking-move pipelines (hit count, contact reactions,
secondary effects, drain, recoil, self-destruct, and charge/off-field tracking)
out of ``engine/utils.py`` while preserving exact RNG call order and reporting.
RNG helpers and state primitives are supplied by the caller so the rule layer
never draws randomness or imports ``engine.mon``.
"""
from engine.events import emit
import engine.hooks as hooks
from engine.rules.moves import CHARGE_SUN_MOVES, OFF_FIELD_MOVES


def apply_self_destruct(log, user, env, players, self_destruct, phase, *, damage, sacrifice=None):
    """Apply ``move['selfdestruct']`` on the matching phase (``'always'`` or ``'ifHit'``)."""
    if self_destruct == phase:
        if phase == 'ifHit' and sacrifice is not None:
            sacrifice(log, user, env, players)
        else:
            damage(log, user, env, players, 0, 100)


def apply_charge_and_off_field(log, user, env, players, move, *, use_item=None):
    """Advance charge and off-field move flags; return ``True`` when the move holds this turn."""
    sk_name = move['name']
    if 'charge' in move['flags']:
        if user.charge is None:
            user.charge = sk_name
            user.charge_round = 0
            if sk_name in CHARGE_SUN_MOVES:
                emit(log, actor=user, event='solar', players=players)
                if env.weather in ('sunnyday', 'desolateland'):
                    user.charge = None
            if user.charge is not None and user.item and use_item is not None:
                if hooks.ask(hooks.ITEM_HOOKS, 'before_charge', user.item, log, user, env, players, use_item):
                    user.charge = None
                    return False
            if user.charge is not None:
                if sk_name in OFF_FIELD_MOVES:
                    user.off_field = sk_name
                return True
        else:
            user.charge = None
            user.charge_round = 0
            if user.off_field:
                user.off_field = None
    return False


def apply_hit_count(move, user, choices):
    """Resolve the hit count of an attacking move in ``Utils.effect_move``."""
    count = 1
    if 'multihit' in move and 'multiaccuracy' not in move:
        count = hooks.ask(hooks.ABILITY_HOOKS, 'hit_count', user.ability) or move['multihit']
        fixed = hooks.ask(hooks.MOVE_POINT_HOOKS, 'hit_count', move['name'], user)
        if fixed is not None:
            count = fixed
        elif type(count) is list:
            count = choices([2, 3, 4, 5], [1 / 3, 1 / 3, 1 / 6, 1 / 6])[0]
    return count


def apply_contact(log, user, target, env, players, *, damage, boost, add_vstate, add_status, toss, lose_item=None):
    """Run contact reactions in exact legacy order: before-item abilities, item, after-item abilities."""
    before_item = hooks.ABILITY_HOOKS['contact_before_item'].get(target.ability)
    if before_item is not None:
        before_item(log, user, target, env, players, damage=damage)

    if target.item:
        hooks.ask(hooks.ITEM_HOOKS, 'contact_item', target.item, log, user, target, env, players, damage)

    after_item = hooks.ABILITY_HOOKS['contact_after_item'].get(target.ability)
    if after_item is not None:
        after_item(log, user, target, env, players, damage=damage, boost=boost,
                   toss=toss, add_vstate=add_vstate, add_status=add_status, lose_item=lose_item)


def apply_secondaries(log, user, target, env, players, move, dmg, *,
                      add_status, add_vstate, boost, choices, toss, roll_int):
    """Resolve secondary, secondaries, volatileStatus, and self effects of an attacking move."""
    sec_target = target
    effects = []
    if 'secondary' in move and move['secondary']:
        effects.append(move['secondary'])
    elif 'secondaries' in move:
        effects += move['secondaries']
    elif 'volatileStatus' in move:
        effects.append({'volatileStatus': move['volatileStatus']})
    elif 'self' in move and move['self']:
        effects.append(move['self'])
        sec_target = user

    if hooks.ask(hooks.ABILITY_HOOKS, 'remove_secondary_effects', user.ability):
        effects = None

    if effects and not (sec_target == target and hooks.ask(
            hooks.ABILITY_HOOKS, 'prevent_secondary_effect', target.ability, log, target, players)):
        for effect in effects:
            chance = effect['chance'] / 100 if 'chance' in effect else 1
            adjusted = hooks.ask(hooks.ABILITY_HOOKS, 'secondary_chance', user.ability, chance)
            if adjusted is not None:
                chance = adjusted
            hit = choices([True, False], [chance, 1 - chance])[0]
            if hit:
                if 'self' in effect:
                    effect = effect['self']
                    sec_target = user
                if sec_target is user or dmg >= 0:
                    if 'status' in effect:
                        add_status(log, sec_target, env, players, effect['status'], user)

                    flinch = False
                    if 'volatileStatus' in effect:
                        add_vstate(log, sec_target, env, players, effect['volatileStatus'], user=user)
                        if effect['volatileStatus'] == 'flinch':
                            flinch = True
                    after_secondary = hooks.ABILITY_HOOKS['after_secondary_effect'].get(user.ability)
                    if not flinch and after_secondary is not None:
                        after_secondary(log, user, target, env, players, toss, add_vstate)

                    if 'boosts' in effect:
                        items = list(effect['boosts'].items())
                        for idx, (stat, lv) in enumerate(items):
                            boost(log, sec_target, env, players, stat, lv, defer_herb=(idx < len(items) - 1))

                    hooks.ask(hooks.MOVE_POINT_HOOKS, 'secondary_effect', move['name'],
                              log, user, sec_target, env, players, add_status=add_status, roll_int=roll_int)


def apply_drain(log, user, target, env, players, move, dmg, *, heal):
    """Apply ``move['drain']`` recovery."""
    if 'drain' in move and dmg > 0:
        drained = int(move['drain'][0] / move['drain'][1] * dmg)
        heal(log, user, env, players, drained, False, target, drain=True)


def apply_recoil(log, user, env, players, move, dmg, *, damage):
    """Apply ``move['recoil']`` or ``move['struggleRecoil']`` self-damage."""
    if 'struggleRecoil' in move:
        if user.alive:
            recoil = max(1, round(user.maxHP / 4))
            emit(log, actor=user, event='recoil', players=players)
            damage(log, user, env, players, recoil, direct=True)
        return
    if 'recoil' in move and dmg > 0 and user.alive:
        if not hooks.ask(hooks.ABILITY_HOOKS, 'prevent_recoil', user.ability, log, user, players) \
                and not hooks.ask(hooks.ABILITY_HOOKS, 'before_damage', user.ability, None):
            recoil = int(move['recoil'][0] / move['recoil'][1] * dmg)
            emit(log, actor=user, event='recoil', players=players)
            damage(log, user, env, players, recoil)
