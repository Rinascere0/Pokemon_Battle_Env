# -*- coding: utf-8 -*-
"""What the battle window says, as pure functions of what the engine sends: the tokens of the condition panel and
of the badges above a Pokémon on the field, the parts of its name tag, the wording of the turn prompt, and the
hover text of a Pokémon.  Nothing here needs Qt, so it imports without PyQt5 (tests/test_ui_status.py).

The desktop window (``ui/battle_window.py``) is told what to show by the presenter, which asks these functions
(``ui/presenter.py``); since batch 4h of the refactor (2026-12-10) the page is told the same, by its server
(``main/web_server.py`` ``PageView``) -- it kept a port of this file in ``web/format.js`` until then, checked
function for function by ``tests/test_web_client_js.py``; the cases of that check are kept in Python alone in
``tests/test_ui_presenter.py`` (``WordingCases``).  The styles of the desktop window's controls are in
``ui/styles.py``.  Until batch 4f-1 of the refactor (2026-12-09) all of this stood in
``ui/battle_window.py``, and ``pkm_to_tip`` was a method of its window class.
"""
import html
import math

from engine.project import LEFT

from ui.display import WeatherNames, upper_stat



def _pivot_gender_symbol(gender):
    if gender == "M":
        return "\u2642"
    if gender == "F":
        return "\u2640"
    return ""


def _pivot_field_caption_parts(pkm):
    """What the name tag of a Pokémon on the field shows: its name, then the text
    that follows it (gender sign and level), as two separate pieces."""
    name = pkm.get("name") or ""
    sym = _pivot_gender_symbol(pkm.get("gender"))
    lv = pkm.get("lv")
    suffix = ""
    if sym:
        suffix += " " + sym
    if lv is not None and lv != "":
        suffix += f" Lv.{lv}"
    return name, suffix


# ---------------------------------------------------------------------------
# The words of the window's own chrome: the titles of its sections and the names of the ways into what
# is not on show (2026-12-12, the redesign of the battle window).  They are written here once: the desktop
# window (ui/battle_window.py) reads them, and the page takes them with its tables (/api/config ``labels``:
# main/web_server.py) -- a section is called the same on both.  What the window says of the battle comes from
# the functions below, in English; and since 2026-12-13 so are these, which were the only Chinese in the window
# (they had been written in the words of the lobby it stands in): the user asked for the battle window to say it
# all in English.  The lobby round it keeps its Chinese until it is changed in its own right.
# ---------------------------------------------------------------------------
LABELS = {
    'moves': 'Moves',                # over the four move buttons
    'team': 'Switch',                # over the six to switch to
    'log': 'Battle Log',             # the battle log, and the last lines of it on a phone
    'all': 'Full log',               # the way from the last lines to the whole log
    'field': 'Field',                # the states of the field, of each side
    'back': 'Back',                  # a phone: from the window's page to the lobby's (the battle goes on)
    'more': 'More',                  # the menu of the battle behind its figure
    'close': 'Close',
    'online': 'Online',              # the toolbar of a window that plays online (no tier is the page's to say)
    'replay': 'Replay',              # the toolbar of a window of a replay
    'log_new': '{n} unread',         # the pill at the foot of the log while its reader is back in its history: the lines since
    'log_jump': 'Jump to latest',    # ... and what a press on it does
    'tier_prefix': 'Gen 7 ',         # before the tier's name in the toolbar, as the lobby's list has it
}


# ---------------------------------------------------------------------------
# The HP bar.  How full a bar is decides its colour (``hp_rgb``): the design of the battle window (2026-12-12)
# took the three bright colours the games use for quieter ones that read on the window's dark panels, and set
# the lines where they change where the games have them: more than half, a fifth to a half, a fifth or less.
# The bar of a Pokémon on the field and the bar of a team slot take it from here (both windows), and the page's
# ``web/format.js`` has the same table (``hpZoneRgb``; tests/test_web_client_js.py keeps the two alike).
# ---------------------------------------------------------------------------
HP_GREEN = (101, 196, 140)         # #65C48C
HP_YELLOW = (223, 185, 87)         # #DFB957
HP_RED = (219, 113, 120)           # #DB7178
HP_FAINT = (145, 153, 161)         # a Pokémon that fainted: no bar, the grey its slot is drawn in


def hp_rgb(hp):
    """``(r, g, b)`` of the HP bar of a Pokémon whose HP is ``hp`` of its maximum (0 to 1): green above half,
    yellow down to a fifth, red below, grey at nought."""
    if hp > 0.5:
        return HP_GREEN
    if hp > 0.2:
        return HP_YELLOW
    if hp > 0:
        return HP_RED
    return HP_FAINT


# A move's card says its type twice more than by the strip of the type's colour at its left edge (the user's trial
# of the window, 2026-12-12: four cards on one ground could not be told apart): its ground takes a little of the
# type's colour (``TYPE_TINT``, a share of it over the card's own), and where the card is wide enough to name the
# type, the name is written in the type's colour taken towards white (``type_ink``).  The desktop's MoveCard
# (ui/battle_widgets.py) and the page's style sheet (client.css .move.typed, .m-sub) take both from here; the
# page's sum of the second is web/format.js ``typeInk`` (tests/test_web_client_js.py keeps the two alike).
TYPE_TINT = 0.10
TYPE_INK_LIGHT = 0.38


def type_ink(rgb):
    """``'r,g,b'`` to name a move's type in on its card: the type's colour ``rgb`` (``'r,g,b'``, engine/ids.py Color)
    taken ``TYPE_INK_LIGHT`` of the way to white, that it reads on the card's dark ground.  A channel is rounded
    half up, as web/format.js ``typeInk`` rounds it (JavaScript's ``Math.round``; Python's ``round`` takes an
    exact half to the even neighbour -- a channel of 80 or 180 is one)."""
    channels = [float(v) for v in rgb.split(',')]
    return ','.join(str(int(math.floor(c + (255 - c) * TYPE_INK_LIGHT + 0.5))) for c in channels)


# ---------------------------------------------------------------------------
# Battle-status formatting.  Pure functions on the state dict: the condition
# panel, the pivot badges and the turn prompt all read from here, so the
# wording can be unit-tested without a QApplication.
# ---------------------------------------------------------------------------

_C_HAZARD = '#ff9d7a'
_C_SCREEN = '#8fd0ff'
_C_FIELD = '#ffe08a'
_C_BOOST = '#ff9494'
_C_DROP = '#8fb8ff'
_C_VOLATILE = '#ffcf7a'
_C_PLAIN = '#d8dce8'
_C_EMPTY = 'rgba(160, 166, 190, 0.45)'
_COND_EMPTY_HTML = '<span style="color:%s">—</span>' % _C_EMPTY

# status condition -> (token, full name, background, foreground)
_STATUS_BADGES = {
    'brn': ('BRN', 'Burned', '#ff8a5c', '#2a1200'),
    'par': ('PAR', 'Paralyzed', '#ffe066', '#2a2000'),
    'psn': ('PSN', 'Poisoned', '#c88cff', '#1d0a33'),
    'tox': ('TOX', 'Badly poisoned', '#9a5cff', '#f7f2ff'),
    'slp': ('SLP', 'Asleep', '#aab2c8', '#141824'),
    'frz': ('FRZ', 'Frozen', '#8fe3ff', '#03222e'),
}

# volatile statuses worth a token.  A key the engine sets but this table does
# not know still shows up, prettified, so nothing active is hidden.
_VSTATUS_NAMES = {
    'confusion': 'Confused', 'taunt': 'Taunt', 'encore': 'Encore', 'disable': 'Disable',
    'attract': 'Infatuated', 'partiallytrapped': 'Trapped', 'uproar': 'Uproar',
    'nightmare': 'Nightmare', 'leechseed': 'Leech Seed', 'substitute': 'Substitute',
    'mustrecharge': 'Recharging', 'destinybond': 'Destiny Bond', 'focusenergy': 'Focused',
    'lockon': 'Lock-On', 'rage': 'Rage', 'curse': 'Cursed', 'ingrain': 'Ingrain',
    'aquaring': 'Aqua Ring', 'charge': 'Charged', 'stockpile': 'Stockpile',
    'magnetrise': 'Levitating', 'telekinesis': 'Telekinesis', 'healblock': 'Heal Block',
    'embargo': 'Embargo', 'torment': 'Torment', 'protect': 'Protected', 'endure': 'Enduring',
    'flinch': 'Flinched', 'roost': 'Roosted', 'magiccoat': 'Magic Coat', 'yawn': 'Drowsy',
}
# volatiles whose value is a number of turns (the others count layers or hold HP).  On my side every one the
# engine counts; on the other side only those whose count the public history gives (``engine.project.LEFT``):
# of the rest a seat is told a flag under the information contract, and a flag is no count.
_VSTATUS_TURNS = ('confusion', 'taunt', 'encore', 'disable', 'attract', 'partiallytrapped',
                  'uproar', 'nightmare', 'healblock', 'embargo', 'magnetrise', 'telekinesis', 'yawn')
_VSTATUS_TOLD = tuple(sorted(LEFT))

_WEATHER_NAMES = {
    'sunnyday': 'Sun', 'RainDance': 'Rain', 'Sandstorm': 'Sandstorm', 'hail': 'Hail',
    'desolateland': 'Harsh Sun', 'primordialsea': 'Heavy Rain', 'deltastream': 'Strong Winds',
}
_PSEUDO_NAMES = {
    'trickroom': 'Trick Room', 'magicroom': 'Magic Room', 'wonderroom': 'Wonder Room',
    'fairylock': 'Fairy Lock', 'gravity': 'Gravity', 'iondeluge': 'Ion Deluge',
    'mudsport': 'Mud Sport', 'watersport': 'Water Sport',
}

# side condition -> (name, kind).  The kind tells what the number in the state
# means: layers of a hazard, turns left on a wall, or just "set" for a hazard
# that stays until cleared.
_SIDE_NAMES = {
    'stealthrock': ('Stealth Rock', 'hazard'),
    'spikes': ('Spikes', 'layers'),
    'toxicspikes': ('Toxic Spikes', 'layers'),
    'stickyweb': ('Sticky Web', 'hazard'),
    'reflect': ('Reflect', 'turns'),
    'lightscreen': ('Light Screen', 'turns'),
    'auroraveil': ('Aurora Veil', 'turns'),
    'safeguard': ('Safeguard', 'turns'),
    'mist': ('Mist', 'turns'),
    'tailwind': ('Tailwind', 'turns'),
    'luckychant': ('Lucky Chant', 'turns'),
    'quickguard': ('Quick Guard', 'turns'),
    'wideguard': ('Wide Guard', 'turns'),
    'matblock': ('Mat Block', 'turns'),
    'craftyshield': ('Crafty Shield', 'turns'),
}

# turn-prompt look by phase kind: (text, border, background)
_PROMPT_LOOKS = {
    'action': ('#eafff5', 'rgba(120, 220, 180, 0.60)', 'rgba(20, 70, 55, 0.55)'),
    'waiting': ('rgba(236, 240, 255, 0.82)', 'rgba(255, 255, 255, 0.14)', 'rgba(0, 0, 0, 0.35)'),
    'won': ('#dff7ee', 'rgba(120, 220, 180, 0.60)', 'rgba(30, 110, 80, 0.55)'),
    'lost': ('#ffd6d6', 'rgba(255, 120, 130, 0.55)', 'rgba(120, 40, 50, 0.55)'),
    'ended': ('rgba(236, 240, 255, 0.88)', 'rgba(255, 255, 255, 0.20)', 'rgba(0, 0, 0, 0.40)'),
    'replay': ('#e8ecff', 'rgba(150, 170, 255, 0.50)', 'rgba(60, 70, 130, 0.50)'),
}


def _esc(text):
    return html.escape(str(text), quote=False)


def _to_int(val):
    if type(val) is bool:
        return 0
    try:
        return int(val)
    except (TypeError, ValueError):
        return 0


def _plain_token(text, tip, color):
    """One coloured item of a status row; `tip` is its line in the tooltip."""
    return (str(text), str(tip),
            '<span style="color:%s; font-weight:600;">%s</span>' % (color, _esc(text)))


def _timed_token(name, turns, color):
    """'Rain 3' when a turn count is known, the bare name otherwise."""
    if turns > 0:
        return _plain_token('%s %d' % (name, turns), '%s: %d turns left' % (name, turns), color)
    return _plain_token(name, name, color)


# What a tag that brings no colour of its own is written on (a stat stage, a volatile status)
_TAG_GROUND = 'rgba(14, 17, 27, 0.78)'
_NNBSP = '\u00a0'


def _tokens_html(tokens, tagged=False):
    """The tokens as rich text.  ``tagged``: each on a ground of its own, as the badges of a Pokémon
    on the field are -- a status condition in its colour, anything else on a dark tag -- and nothing
    around the row (it used to be one grey pill round all of them)."""
    if not tagged:
        return '&nbsp;&nbsp;'.join(t[2] for t in tokens)
    out = []
    for token in tokens:
        body = token[2]
        if 'background-color' not in body:
            body = '<span style="background-color:%s;">&nbsp;%s&nbsp;</span>' % (_TAG_GROUND, body)
        out.append(body)
    return '&nbsp;&nbsp;'.join(out)


def _tokens_tip(tokens):
    return '\n'.join(t[1] for t in tokens)


def _pivot_tokens(pkm, foe=False):
    """What is on one Pokémon right now: status condition, stat stages, volatiles.  ``foe``: a Pokémon of the other
    side, whose counts are shown where alone they are told."""
    tokens = []
    status = pkm.get('status')
    if status:
        badge = _STATUS_BADGES.get(str(status).lower())
        if badge:
            token, full, bg, fg = badge
            tokens.append((token, full, (
                '<span style="background-color:%s; color:%s; font-weight:700;">&nbsp;%s&nbsp;</span>'
                % (bg, fg, token))))
        else:
            tokens.append(_plain_token(str(status).upper(), 'Status: ' + str(status), _C_VOLATILE))
    stat_lv = pkm.get('stat_lv') or {}
    for key in stat_lv:                        # engine order, the same as the tooltip
        lv = _to_int(stat_lv.get(key))
        if not lv:
            continue
        name = upper_stat.get(key, str(key).title())
        # a chip says its stat and then the change, with an arrow (the design of 2026-12-12: "Atk ↓1"); the
        # tooltip says it as it always did
        tokens.append(_plain_token('%s %s%d' % (name, '↑' if lv > 0 else '↓', abs(lv)), '%s %+d' % (name, lv),
                                   _C_BOOST if lv > 0 else _C_DROP))
    vstatus = pkm.get('vstatus') or {}
    for key, val in vstatus.items():
        if not val:
            continue
        name = _VSTATUS_NAMES.get(key, str(key).replace('_', ' ').title())
        if key in (_VSTATUS_TOLD if foe else _VSTATUS_TURNS) and type(val) is int:
            tokens.append(_timed_token(name, val, _C_VOLATILE))
        else:
            tokens.append(_plain_token(name, name, _C_VOLATILE))
    return tokens


def _field_tokens(env):
    """Field-wide conditions: weather, terrain, pseudo-weather."""
    env = env or {}
    tokens = []
    weather = env.get('weather') or {}
    key = weather.get('name')
    if key:
        name = _WEATHER_NAMES.get(key, WeatherNames.get(key, str(key)))
        tokens.append(_timed_token(name, _to_int(weather.get('remain')), _C_FIELD))
    terrain = env.get('terrain') or {}
    key = terrain.get('name')
    if key:
        name = WeatherNames.get(key, str(key).title())
        tokens.append(_timed_token(name, _to_int(terrain.get('remain')), _C_FIELD))
    for key, val in (env.get('pseudo_weather') or {}).items():
        if val:
            name = _PSEUDO_NAMES.get(key, WeatherNames.get(key, str(key).title()))
            tokens.append(_timed_token(name, _to_int(val), _C_FIELD))
    return tokens


def _side_tokens(sidecond, slotcond=None):
    """One side's conditions: hazards first, then walls, then its slot (Wish)."""
    tokens = []
    sidecond = sidecond or {}
    for key in _SIDE_NAMES:
        val = sidecond.get(key, 0)
        if not val:
            continue
        name, kind = _SIDE_NAMES[key]
        if kind == 'layers':
            n = _to_int(val)
            tokens.append(_plain_token(
                name if n <= 1 else '%s ×%d' % (name, n),
                '%s: %d layer%s' % (name, n, '' if n == 1 else 's'), _C_HAZARD))
        elif kind == 'turns':
            tokens.append(_timed_token(name, _to_int(val), _C_SCREEN))
        else:
            tokens.append(_plain_token(name, name, _C_HAZARD))
    for key, val in sidecond.items():          # engine keys the table does not know
        if val and key not in _SIDE_NAMES:
            tokens.append(_plain_token(str(key).title(), str(key), _C_SCREEN))
    for key, val in (slotcond or {}).items():
        if not val:
            continue
        turns = _to_int(val.get('turn')) if isinstance(val, dict) else 0
        tokens.append(_timed_token(str(key).title(), turns, _C_FIELD))
    return tokens


def _turn_prompt(phase, online, round_no=None):
    """(kind, text) of the turn prompt for a UI phase; ('idle', '') hides it."""
    if phase == 'waiting':
        return 'waiting', 'Waiting for the opponent…' if online else 'Resolving turn…'
    return {
        'move': ('action', 'Choose a move or switch'),
        'switch': ('action', 'Choose a Pokémon to send out'),
        'matchmaking': ('waiting', 'Waiting for a match…'),
        'won': ('won', 'Victory!'),
        'lost': ('lost', 'You lost the battle'),
        'over': ('ended', 'Battle over'),
        'ended': ('ended', 'Battle ended'),
        'replay': ('replay', 'Replay · Round %s' % round_no),
        'replay_done': ('replay', 'Replay finished'),
    }.get(phase, ('idle', ''))


# generate pkm info to display as tip
def pkm_to_tip(pkm):
    tip = ""
    tip += pkm['name'] + '\n'
    stat_lv = pkm['stat_lv']

    def lv_to_str(lv):
        if lv > 0:
            return '(+' + str(lv) + ')'
        elif lv < 0:
            return '(' + str(lv) + ')'
        else:
            return ""

    def gen_lv_str(key):
        if stat_lv[key]:
            return upper_stat[key] + ': ' + lv_to_str(stat_lv[key]) + '\n'
        else:
            return ""

    def gen_stat_str(key):
        if key in ['accuracy', 'evasion', 'ct']:
            return gen_lv_str(key)
        else:
            return upper_stat[key] + ': ' + str(pkm[key]) + lv_to_str(stat_lv[key]) + '\n'

    def gen_type_str():
        s = "Type:"
        for type in pkm['type']:
            if type:
                s += ' ' + type + ','
            else:
                s += ' ' + 'None' + ','
        return s[:-1] + "\n"

    def gen_move_str():
        s = ""
        for move in pkm['moves']:
            name = move['name']
            if name == 'unrevealed':
                continue
            s += '- ' + name + ' ' + str(move['pp']) + '/' + str(move['maxpp']) + '\n'

        return s

    def gen_ability_str():
        if pkm['ability'] == 'unrevealed':
            return ""
        elif pkm['ability']:
            return 'Ability: ' + pkm['ability'] + '\n'
        else:
            return 'Ability: None\n'

    def gen_item_str():
        if pkm['item'] == 'unrevealed':
            return ""
        elif pkm['item']:
            return 'Item: ' + pkm['item'] + '\n'
        else:
            return 'Item: None\n'

    # my_pkm
    if 'hp' in pkm:
        if not pkm['alive']:
            tip += '(faint)\n'
        tip += gen_type_str()
        tip += gen_ability_str()
        tip += gen_item_str()
        tip += 'HP: ' + str(pkm['hp']) + '/' + str(pkm['maxhp']) + '\n'

        for key in pkm['stat_lv']:
            tip += gen_stat_str(key)
        tip += gen_move_str()
        if pkm['status']:
            tip += 'Status: ' + pkm['status'] + '\n'

        vstatus = [key for key, turn in pkm['vstatus'].items() if turn]
        if vstatus:
            tip += 'VStatus: ' + ', '.join(vstatus) + '\n'


    else:
        if not pkm['alive']:
            tip += '(faint)\n'
        tip += gen_type_str()
        tip += gen_ability_str()
        tip += gen_item_str()
        tip += 'HP: ' + str(round(pkm['hp_perc'] * 100, 2)) + '%\n'
        for key in stat_lv:
            tip += gen_lv_str(key)
        tip += gen_move_str()
        if pkm['status']:
            tip += 'Status: ' + pkm['status'] + '\n'
        vstatus = [key for key, turn in pkm['vstatus'].items() if turn]
        if vstatus:
            tip += 'VStatus: ' + ', '.join(vstatus) + '\n'

    return tip[:-1]


def move_to_tip(move):
    """The hover text of a move button from the move's row in ``data/moves.py``: its type, its category, its base
    power where it has one, its accuracy and, where the data has it, its description.  The presenter asks it for
    the window (``ui/presenter.py``), and so for the page since batch 4h of the refactor (the page kept its own,
    ``moveToTip`` of ``web/format.js``, until then)."""
    s = ''
    s += 'Type: ' + move['type'] + '\n'
    s += 'Category: ' + move['category'] + '\n'
    if move['category'] != 'Status':
        s += 'BasePower: ' + str(move['basePower']) + '\n'
    s += 'Accuracy: ' + str(move['accuracy']) + '\n'
    if 'desc' in move:
        s += 'Desc: ' + move['desc']
    return s
