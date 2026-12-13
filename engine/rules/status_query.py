"""Action restrictions imposed by volatile statuses. These queries only read the battle."""

from engine.hooks import volatile


@volatile('may_switch_or_act', 'encore')
def encore_limits_move(pkm, move):
    return bool(pkm.vstatus['encore'] and pkm.encore_move and move != pkm.encore_move)


@volatile('may_switch_or_act', 'disable')
def disable_limits_move(pkm, move):
    # The engine keeps the disabled move separately from the countdown.
    return move == pkm.disable_move


@volatile('may_switch_or_act', 'taunt')
def taunt_limits_move(pkm, move_id):
    return pkm.vstatus['taunt'] > 0 and pkm.move_infos[move_id]['category'] == 'Status'


@volatile('may_switch_or_act', 'torment')
def torment_limits_move(pkm, move):
    return bool(pkm.vstatus['torment'] and pkm.last_move and pkm.last_move != 'Struggle' and move == pkm.last_move)


@volatile('may_switch_or_act', 'mustrecharge')
def must_recharge(pkm):
    return bool(pkm.vstatus['mustrecharge'])


@volatile('may_switch_or_act', 'partiallytrapped')
def is_trapped(pkm):
    return pkm.vstatus['partiallytrapped']
