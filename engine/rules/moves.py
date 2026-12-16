"""Declaration tables for move categories and overrides (stage 5, batch 5g-1).

Zero-import declarative tables owned by the rule layer.  ``engine/ids.py``
re-exports the legacy category lists under their original names so external
callers (AI, UI, tools, tests) continue referencing the same objects.
"""

PROTECT_MOVES = [
    'Protect',
    'Detect',
    'Spiky Shield',
    "King's Shield",
    'Baneful Bunker',
    'Endure',
]

PULSE_MOVES = [
    'Aura Sphere',
    'Dark Pulse',
    'Water Pulse',
    'Origin Pulse',
    'Dragon Pulse',
    'Heal Pulse',
]

RECOIL_MOVES = [
    'Brave Bird',
    'Double Edge',    # legacy spelling without hyphen ('Double-Edge' in data/moves.py)
    'Flare Blitz',
    'Head Charge',
    'Head Smash',
    'High Jump Kick',
    'Jump Kick',
    'Submission',
    'Take Down',
    'Wild Charge',
]

BITING_MOVES = [
    'Bite',
    'Crunch',
    'Fire Fang',
    'Thunder Fang',
    'Ice Fang',
    'Fishious Rend',
    'Hyper Fang',
    'Jaw Lock',
    'Poison Fang',
    'Psychic Fangs',
]

CRIT_MOVES = [
    'Slash',
    'Cross Poison',
    'Night Slash',
    'Psycho Cut',
    'Shadow Claw',
    'Crabhammer',
    'Cross Chop',
    'Stone Edge',
    'Spacial Rend',
    'Attack Order',
    'Aeroblast',
    'Blaze Kick',
    'Drill Run',
    'Sky Attack',
    'Razor Leaf',
    'Poison Tail',
    'Karate Chop',
    'Razor Wind',
    'Snipe Shot',
    'Air Cutter',
]

Z_POWER_OVERRIDES = {
    'Mega Drain': 120,
    'Weather Ball': 160,
    'Hex': 160,
    'Gear Grind': 180,
    'V-create': 220,
    'Flying Press': 170,
    'Core Enforcer': 140,
}

SELF_DESTRUCT_MOVES = ('Mind Blown', 'Explosion', 'Self-Destruct')

CHARGE_SUN_MOVES = ('Solar Beam', 'Solar Blade')

OFF_FIELD_MOVES = ('Shadow Force', 'Phantom Force', 'Fly', 'Dig', 'Bounce', 'Dive')

SLEEP_TALK_UNUSABLE = (
    'Assist', 'Beak Blast', 'Bide', 'Chatter', 'Copycat', 'Focus Punch',
    'Me First', 'Metronome', 'Mimic', 'Mirror Move', 'Nature Power',
    'Shell Trap', 'Sketch', 'Sleep Talk', 'Uproar',
)

ENCORE_FAIL_MOVES = (
    'Assist', 'Copycat', 'Encore', 'Me First', 'Metronome', 'Mimic',
    'Mirror Move', 'Nature Power', 'Sketch', 'Sleep Talk', 'Struggle', 'Transform',
)

COPYCAT_SKIP_RECORD = ('Copycat',)

COPYCAT_FAIL_MOVES = (
    'Assist', 'Baneful Bunker', 'Beak Blast', 'Bestow', 'Chatter', 'Circle Throw', 'Copycat',
    'Counter', 'Covet', 'Destiny Bond', 'Detect', 'Dragon Tail', 'Endure', 'Feint', 'Focus Punch',
    'Follow Me', 'Helping Hand', "King's Shield", 'Mat Block', 'Me First', 'Metronome', 'Mimic',
    'Mirror Coat', 'Mirror Move', 'Protect', 'Rage Powder', 'Roar', 'Shell Trap', 'Sketch',
    'Snatch', 'Spiky Shield', 'Spotlight', 'Struggle', 'Switcheroo', 'Thief', 'Transform',
    'Trick', 'Whirlwind',
)

ASSIST_FAIL_MOVES = (
    'Assist', 'Baneful Bunker', 'Beak Blast', 'Belch', 'Bestow', 'Bounce', 'Chatter', 'Circle Throw',
    'Copycat', 'Counter', 'Covet', 'Destiny Bond', 'Detect', 'Dig', 'Dive', 'Dragon Tail', 'Endure',
    'Feint', 'Fly', 'Focus Punch', 'Follow Me', 'Helping Hand', "King's Shield", 'Mat Block',
    'Me First', 'Metronome', 'Mimic', 'Mirror Coat', 'Mirror Move', 'Nature Power', 'Phantom Force',
    'Protect', 'Rage Powder', 'Roar', 'Shadow Force', 'Shell Trap', 'Sketch', 'Sky Drop',
    'Sleep Talk', 'Snatch', 'Spiky Shield', 'Spotlight', 'Struggle', 'Switcheroo', 'Thief',
    'Transform', 'Trick', 'Whirlwind',
)

INSTRUCT_FAIL_MOVES = (
    'Bide', 'Bounce', 'Dig', 'Dive', 'Fly', 'Focus Punch', 'Ice Ball', 'Instruct', "King's Shield",
    'Me First', 'Mimic', 'Outrage', 'Petal Dance', 'Phantom Force', 'Rollout', 'Shadow Force',
    'Sketch', 'Skull Bash', 'Sky Attack', 'Sky Drop', 'Solar Beam', 'Solar Blade', 'Struggle',
    'Thrash', 'Transform', 'Uproar',
)

ME_FIRST_FAIL_MOVES = (
    'Chatter', 'Counter', 'Covet', 'Focus Punch', 'Me First', 'Metal Burst', 'Mirror Coat',
    'Struggle', 'Thief',
)

MIMIC_FAIL_MOVES = (
    'Chatter', 'Metronome', 'Mimic', 'Sketch', 'Struggle', 'Transform',
)

CAMOUFLAGE_TERRAIN_TYPES = {
    'electricterrain': 'Electric',
    'grassyterrain': 'Grass',
    'mistyterrain': 'Fairy',
    'psychicterrain': 'Psychic',
}

NATURE_POWER_TERRAIN_MOVES = {
    'electricterrain': 'Thunderbolt',
    'grassyterrain': 'Energy Ball',
    'mistyterrain': 'Moonblast',
    'psychicterrain': 'Psychic',
}
