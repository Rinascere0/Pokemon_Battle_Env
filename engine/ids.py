"""Engine-side enums and small tables the whole program shares (was engine/ids.py, stage 6b)."""


class SwitchType:
    Common, In_turn, End_turn = range(3)


class ActionType:
    Common, Mega, Z_Move, Switch, Pass = range(5)


class Status:
    Burn, Sleep, Toxic, Poison, Paralyse, Frozen = range(6)


class Weather:
    Harsh, Rain, Sandstorm, Hail = range(4)


class logType:
    common, env, ability = range(3)


vstatus_turn = ['taunt', 'encore', 'flinch', 'followme', 'roost', 'protect', 'disable', 'magiccoat',
                'partiallytrapped', 'lockon', 'embargo', 'healblock', 'spikyshield',
                'kingsshield', 'banefulbunker', 'endure', 'magnetrise', 'telekinesis', 'yawn',
                'laserfocus', 'bide', 'charge', 'electrify', 'helpinghand', 'powder', 'ragepowder',
                'snatch', 'spotlight']


full_status = {
    'brn': 'burned',
    'slp': 'asleep',
    'tox': 'badly poisoned',
    'psn': 'poisoned',
    'par': 'paralysed',
    'frz': 'frozen'
}


full_stat = {
    'atk': 'Atk',
    'def': 'Def',
    'spa': 'Sp. Atk',
    'spd': 'Sp. Def',
    'spe': 'Spe',
    'evasion': 'Evasion',
    'accuracy': 'Accuracy',
    'ct': 'Crit. Rate'
}
