"""What a seat sees of the battle, asked in one place: ``observe(game, pid)`` is what ``Game.get_state(pid)``
answers (stage 3b of the refactor).

A seat sees its own side whole -- every Pokemon's item, ability, HP, stats, status, stages, moves with their
PP, volatile statuses, and what it may do (the masks the engine keeps: ``move_mask``, ``z_mask``, ``can_switch``,
``mega``) -- and the other side as a game shows it: each Pokemon's HP to a hundredth, its status, its stages, the
moves it has used (one whose PP is untouched is ``'unrevealed'``), the ability it has shown, never its item.  And
the field: the weather and the terrain with what is left of them, both sides' side and slot conditions and the
pseudo-weathers; the round; who lost.

The stats and the weight of a Pokemon are what it has now, worked out by ``engine.queries.stats`` when the
state is asked -- with its stages, its status, its ability, its item and the field as they are -- and kept nowhere:
a Pokemon works its own stats out when it comes in, when a move is resolved and at the end of a turn, so what it
keeps is as old as the last of those, and on the bench it is what the Pokemon had when it left the field (that was
pending issue 16).  The weight of a Pokemon of the other side is worked out the same way.

Nothing else is changed, drawn or told here, and nothing is kept.  What is handed back is a dictionary of the
engine's own making.  Of a Pokemon of the other side, ``is_pivot`` names the one that side has on the field (pending
issue 71: it used to be worked out with the seat's own place).  The stages and the volatile statuses of every Pokemon
and the conditions of the field are copies, equal to what the engine keeps: what a caller does to them does not reach
the battle (pending issue 71: they used to be the engine's own).  The types and the masks are the engine's own, as
``Game.get_state`` always handed them.  Still given as they always were, and a game does not show them: the other
side's volatile statuses and the count of its status (what is left of pending issue 71: to be changed on its own, as
a change that is declared).

``game`` is what holds a battle together: ``players`` (the two seats, by pid), ``env``, ``Round`` and the ``log``
whose ``loser`` says which seat lost -- a ``Game``, the shell of a ``BattleEnv``, or the shell of a copy.
"""
from engine import queries

UNREVEALED = 'unrevealed'


def own_mon(pkm, place, player, env):
    """What the seat sees of a Pokemon of its own side: everything it keeps, its stats and its weight as it has
    them now (``queries.stats``: as ``Pokemon.calc_stat`` works them out for the Pokemon itself -- no Unaware, no
    Mold Breaker -- but without keeping them).  The stages and the volatile statuses are copies."""
    now = queries.stats(pkm, env)
    info = {'name': pkm.name,
            'id': place,
            'lv': pkm.lv,
            'type': pkm.attr,
            'gender': pkm.gender,
            'nature': pkm.nature,
            'item': pkm.base_item,
            'ability': pkm.current_ability,
            'weight': now.weight,
            'hp': pkm.HP,
            'maxhp': pkm.maxHP,
            'hp_perc': pkm.HP / pkm.maxHP,
            'atk': now.atk,
            'def': now.def_,
            'spa': now.satk,
            'spd': now.sdef,
            'spe': now.spe,
            'status': pkm.status,
            'status_turn': pkm.status_turn,
            'stat_lv': dict(pkm.stat_lv),
            'alive': pkm.alive,
            'belong': player.pid,
            'is_pivot': player.pivot == place}
    info['moves'] = [{'move_id': move_id, 'name': move, 'pp': pkm.pp[move_id], 'maxpp': pkm.maxpp[move_id]}
                     for move_id, move in enumerate(pkm.moves)]
    info['vstatus'] = dict(pkm.vstatus)
    return info


def foe_mon(pkm, place, foe):
    """What the seat sees of a Pokemon of the other side: what a game shows.  The item is never told; the ability
    only once it was shown; a move only once it used PP.  ``is_pivot`` names the Pokemon the other side has on the
    field.  The weight is what the Pokemon weighs now (``Heavy Metal`` and ``Light Metal`` asked of the ability in
    force), not what its last ``calc_stat`` left.  The stages and the volatile statuses are copies; the volatile
    statuses and the count of the status are given whole, as they always were (pending issue 71)."""
    info = {'name': pkm.name,
            'gender': pkm.gender,
            'id': place,
            'type': pkm.attr,
            'lv': pkm.lv,
            'hp_perc': round(pkm.HP / pkm.maxHP, 2),
            'status': pkm.status,
            'status_turn': pkm.status_turn,
            'stat_lv': dict(pkm.stat_lv),
            'weight': queries.weight_of(pkm, queries.ability_in_force(pkm)),
            'alive': pkm.alive,
            'belong': foe.pid,
            'is_pivot': foe.pivot == place}
    info['item'] = UNREVEALED
    info['ability'] = pkm.ability if pkm.ability_revealed else UNREVEALED
    info['moves'] = [{'name': move, 'pp': pp, 'maxpp': maxpp} if pp < maxpp else {'name': UNREVEALED}
                     for move, pp, maxpp in zip(pkm.moves, pkm.pp, pkm.maxpp)]
    info['vstatus'] = dict(pkm.vstatus)
    return info


def _copies(conditions):
    """Copies of what the field keeps for each side (``Env.slot_condition``, ``Env.side_condition``): a dictionary
    of a side holds counts, and ``Wish`` a dictionary of its own."""
    return [{key: dict(value) if type(value) is dict else value for key, value in side.items()} for side in conditions]


def field_of(env):
    """The field as both seats see it: the weather and the terrain with what is left of them, the side and slot
    conditions of both sides, the pseudo-weathers.  The conditions are copies."""
    return {'weather': {'name': env.weather, 'remain': env.weather_turn},
            'terrain': {'name': env.terrain, 'remain': env.terrain_turn},
            'slotcond': _copies(env.slot_condition),
            'sidecond': _copies(env.side_condition),
            'pseudo_weather': dict(env.pseudo_weather)}


def observe(game, pid):
    """What seat ``pid`` sees of the battle ``game`` holds: the dictionary ``Game.get_state`` always answered."""
    player, foe = game.players[pid], game.players[1 - pid]
    pivot = player.get_pivot()
    return {'round': game.Round,
            'my_team': {'pkms': [own_mon(pkm, place, player, game.env) for place, pkm in enumerate(player.pkms)],
                        'pivot': player.pivot,
                        'masks': {'switch': pivot.can_switch, 'move': pivot.move_mask,
                                  'mega': bool(player.mega[player.pivot]), 'z': pivot.z_mask}},
            'foe_team': {'pkms': [foe_mon(pkm, place, foe) for place, pkm in enumerate(foe.pkms)],
                         'pivot': foe.pivot},
            'env': field_of(game.env),
            'loser': game.log.loser}
