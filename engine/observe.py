"""What a seat sees of the battle, asked in one place: ``observe(game, pid)`` is what ``Game.get_state(pid)``
answers (stage 3b of the refactor).

A seat sees its own side whole -- every Pokemon's item, ability, HP, stats, status, stages, moves with their
PP, volatile statuses, and what it may do (the masks the engine keeps: ``move_mask``, ``z_mask``, ``can_switch``,
``mega``) -- and the other side as a game shows it: each Pokemon's HP to a hundredth, its status, its stages, the
moves it has used (one whose PP is untouched is ``'unrevealed'``), the ability it has shown, never its item.  And
the field: the weather and the terrain with what is left of them, both sides' side and slot conditions and the
pseudo-weathers; the round; who lost.

Nothing is changed, drawn or told here.  What is handed back is a dictionary of the engine's own making, but the
lists and dictionaries it holds of the engine are the engine's (the types, the stages, the volatile statuses, the
conditions of the field, the masks): as ``Game.get_state`` always handed them, and what pending issue 71 says.
Nothing of that is changed by moving the building of the observation here: the foe's ``is_pivot`` is still worked
out with the seat's own place on the field, the foe's volatile statuses and the count of its status are still
given, the stats are still those of the last ``calc_stat`` (pending issues 16, 71): each is to be fixed on its
own, as a change that is declared.

``game`` is what holds a battle together: ``players`` (the two seats, by pid), ``env``, ``Round`` and the ``log``
whose ``loser`` says which seat lost -- a ``Game``, the shell of a ``BattleEnv``, or the shell of a copy.
"""
UNREVEALED = 'unrevealed'


def own_mon(pkm, place, player):
    """What the seat sees of a Pokemon of its own side: everything it keeps."""
    info = {'name': pkm.name,
            'id': place,
            'lv': pkm.lv,
            'type': pkm.attr,
            'gender': pkm.gender,
            'nature': pkm.nature,
            'item': pkm.base_item,
            'ability': pkm.current_ability,
            'weight': pkm.weight,
            'hp': pkm.HP,
            'maxhp': pkm.maxHP,
            'hp_perc': pkm.HP / pkm.maxHP,
            'atk': pkm.Atk,
            'def': pkm.Def,
            'spa': pkm.Satk,
            'spd': pkm.Sdef,
            'spe': pkm.Spe,
            'status': pkm.status,
            'status_turn': pkm.status_turn,
            'stat_lv': pkm.stat_lv,
            'alive': pkm.alive,
            'belong': player.pid,
            'is_pivot': player.pivot == place}
    info['moves'] = [{'move_id': move_id, 'name': move, 'pp': pkm.pp[move_id], 'maxpp': pkm.maxpp[move_id]}
                     for move_id, move in enumerate(pkm.moves)]
    info['vstatus'] = pkm.vstatus
    return info


def foe_mon(pkm, place, player):
    """What the seat sees of a Pokemon of the other side: what a game shows.  The item is never told; the ability
    only once it was shown; a move only once it used PP.  ``is_pivot`` is worked out with the seat's own place on
    the field, not the foe's (pending issue 71); the volatile statuses and the count of the status are given whole
    (pending issue 71)."""
    info = {'name': pkm.name,
            'gender': pkm.gender,
            'id': place,
            'type': pkm.attr,
            'lv': pkm.lv,
            'hp_perc': round(pkm.HP / pkm.maxHP, 2),
            'status': pkm.status,
            'status_turn': pkm.status_turn,
            'stat_lv': pkm.stat_lv,
            'weight': pkm.weight,
            'alive': pkm.alive,
            'belong': 1 - player.pid,
            'is_pivot': player.pivot == place}
    info['item'] = UNREVEALED
    info['ability'] = pkm.ability if pkm.ability_revealed else UNREVEALED
    info['moves'] = [{'name': move, 'pp': pp, 'maxpp': maxpp} if pp < maxpp else {'name': UNREVEALED}
                     for move, pp, maxpp in zip(pkm.moves, pkm.pp, pkm.maxpp)]
    info['vstatus'] = pkm.vstatus
    return info


def field_of(env):
    """The field as both seats see it: the weather and the terrain with what is left of them, the side and slot
    conditions of both sides, the pseudo-weathers."""
    return {'weather': {'name': env.weather, 'remain': env.weather_turn},
            'terrain': {'name': env.terrain, 'remain': env.terrain_turn},
            'slotcond': env.slot_condition,
            'sidecond': env.side_condition,
            'pseudo_weather': env.pseudo_weather}


def observe(game, pid):
    """What seat ``pid`` sees of the battle ``game`` holds: the dictionary ``Game.get_state`` always answered."""
    player, foe = game.players[pid], game.players[1 - pid]
    pivot = player.get_pivot()
    return {'round': game.Round,
            'my_team': {'pkms': [own_mon(pkm, place, player) for place, pkm in enumerate(player.pkms)],
                        'pivot': player.pivot,
                        'masks': {'switch': pivot.can_switch, 'move': pivot.move_mask,
                                  'mega': bool(player.mega[player.pivot]), 'z': pivot.z_mask}},
            'foe_team': {'pkms': [foe_mon(pkm, place, player) for place, pkm in enumerate(foe.pkms)],
                         'pivot': foe.pivot},
            'env': field_of(game.env),
            'loser': game.log.loser}
