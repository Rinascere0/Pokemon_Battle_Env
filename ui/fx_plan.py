"""The battle animated: a beat as a line in time, and where what it shows stands (docs/plans/BATTLE_ANIMATION.md).

The page plays a battle animated in ``web/fx.js``; the desktop window shows the same battle with Qt
(``ui/fx_stage.py``, ``ui/fx_player.py``).  What is decided there without a canvas is kept here, apart from Qt,
as it is in the page: every function takes what its counterpart in ``web/fx.js`` takes and answers the same
(``tests/test_ui_fx_plan.py`` runs the page's on the same inputs in node).  The times are ``ui/beats.py``'s:
what the seat's play queue waits for the seat that animates.

- ``plan``: how long a beat takes, and for each part of it when its lines are shown (``cues``) and when its
  step is played (``steps``).
- ``blow``, ``power_of``, ``pose``: the camera after a blow, and how a Pokémon is shown while a step the window
  draws itself is on (a lunge, a flash, coming out, going back, fainting).
- ``mapper``, ``layer``: the screen of a clip (512 x 384, Pokémon Essentials) on the field, and over what a cel
  is drawn.
- ``plane_states``: the two planes of a clip (a colour or a picture over the whole field), frame by frame.
- ``state_at``: the state of the field as it is at a point of a beat.
- ``cue_states``: the states the page's window is set to along a beat, one for each of its cues (the server works
  the page's view models out for them, ``app/web_server.py``; the page had the rule itself until batch 4h).
"""
import copy
import math

from ui import beats

FPS = 20
FRAME = 1000 / FPS                 # fx/index.json fps
CELL = 192                         # a sheet's cells, five to a row
USER = (128, 224)                  # Battle::Scene::FOCUSUSER_X/Y, FOCUSTARGET_X/Y
TARGET = (384, 96)
LATENCY = 200                      # ms: the pace of the lines (ui/beats.py Director.latency)
AFTER_CLIP = beats.AFTER_CLIP * 1000
MEGA_CLIP = 'common:megaevolution'          # ui/beats.py OTHERS: the clip a Mega Evolution opens with
MOST_LINES = beats.MOST_LINES
SENDOUT, WITHDRAW, FAINT, HIT = beats.SENDOUT, beats.WITHDRAW, beats.FAINT, beats.HIT
OTHER = 0.25                       # OWN_SECONDS[None]: a step the catalog has no clip for
HIT_AT = 0.2                       # fx:hit lands this many seconds after it starts
# A Pokémon is shown SPRITE_SCALE times as big as its pixels, and where its zone has not the room for that, as
# big as ZONE_SHARE of its zone lets it (ZONE_SHARE of 2, the user found the Pokémon a little big at 2; at 1.8
# still: 90 % of that, and of 1.62 since 2026-12-06)
SPRITE_SCALE = 1.62
ZONE_SHARE = 0.9
EFFECT_SCALE = 1.4                 # the pictures of a clip are this multiple of their pixels
CLIPS_KEPT = 48                    # the clips kept in memory
BLOW_SECONDS = 0.35                # how long the camera moves after a blow
PUSH = 0.06                        # how far in it goes toward the Pokémon a heavy blow struck
STRUCK = 0.18                      # seconds the Pokémon a move landed on shows in the move's colour
LAYER = 0.8                        # how strong what stays on the field is drawn, next to the clip it comes from
SPEEDS = (1, 2, 4)                 # how fast the battle can be played (the "Speed" menu)
FIELD = beats.FIELD                # the weather and the terrain: the clip each opens with
WHITE = (255, 255, 255)
# what the 27 numbers of a cel are (AnimFrame of Essentials)
X, Y, ZOOMX, ANGLE, MIRROR, BLEND, VISIBLE, PATTERN, OPACITY = range(9)
ZOOMY, CR, CG, CB, CA, TR, TG, TB, TGRAY = 11, 12, 13, 14, 15, 16, 17, 18, 19
PRIORITY, FOCUS = 25, 26           # a cel's focus: 1 the target, 2 the user, 3 the two of them, 4 the screen
MY_Z, FOE_Z = 50, 45               # the player's Pokémon is drawn over the opponent's
FIELD_W, FIELD_H = 600, 370        # the backdrop's box in the window
BLEED = 12                         # the stage is this much larger than the backdrop on every side
# where the backdrop's box stands in the window: the field is 12 px under the window's top, as the log is on
# the right (Client_UI.init_ui; the web's client.css .field-backdrop)
FIELD_AT = (0, 12)
# where the sprites stand with the animations off and on (the web's client.css: #myPivot, #foePivot,
# [data-fx="on"]), in the window's coordinates: left, top, width, height.  Off, the box's bottom edge is
# the line the static pictures stand on -- my feet at 353, the other side's at 244 of the field (the
# picture's ground, 342 and 232 of its 370; pending issue 206): the sprite is pressed to the box's bottom
# (the page's .pivot align-items, the window's Side.layout) and keeps 4/6 px of the picture's own bottom
# edge.  On, the player's zone is where the plates over its Pokémon start at the round badge's left edge
# (72), 232 wide and no wider (the user's words of 2026-12-06 and 2026-12-07).
ZONES = {'off': {'my': (100, 107, 250, 250), 'foe': (370, 0, 250, 250)},
         'on': {'my': (43, 160, 232, 234), 'foe': (326, 69, 206, 226)}}
# where the plates of a Pokémon on the field stand (its badges, its name, its HP bar: left, top).  Off,
# they hug a picture 150/140 px high over the feet line (the HP track's top at the picture's top, as they
# did at the zone's middle).  While the battle is animated they stand right over what is drawn of it
# (plate_tops, once its sprite is read: the tops here are where client.css has them until then); the
# player's start at the round badge's left edge in both.
PLATES = {'off': {'my': {'badges': (72, 161), 'caption': (72, 183), 'hp': (72, 203)},
                  'foe': {'badges': (350, 62), 'caption': (350, 84), 'hp': (350, 104)}},
          'on': {'my': {'badges': (72, 143), 'caption': (72, 165), 'hp': (72, 187)},
                 'foe': {'badges': (354, 37), 'caption': (354, 59), 'hp': (354, 81)}}}
# where the badges of a Pokémon on the field start, how wide they may grow, and where they must end
# (ClientUI._anchors of the page): the foe's long row never covered the round badge (which ended at 272) with
# the animations off, and never reached the three buttons of the animations at the field's top right (from 464)
# while they were on.  Both have stood in the toolbar since the redesign of 2026-12-12; the limits of the field's
# picture are kept as they were.
ANCHORS = {'off': {'my': (72, 250, None), 'foe': (350, 182, 458)},
           'on': {'my': (72, 150, 222), 'foe': (354, 150, 458)}}
# What stands over a Pokémon on the field -- its badges, its name, its HP bar -- is put right over what is
# drawn of it: the HP bar (PLATE_BAR high) PLATE_GAP over its top, the name and the badges a row over the HP
# bar each (PLATE_STEP), all three going down together where the badges would stand over the top of the field
# (their top never under PLATE_TOP: the name tag so never comes higher than 43 in the window, clear of the
# three buttons of the animations, 17 to 39).  The numbers are the style's (the web's client.css).
PLATE_GAP, PLATE_BAR, PLATE_STEP, PLATE_TOP = 10, 16, 22, 7


def js_round(x):
    """``Math.round``: to the nearest whole number, halves toward the greater one."""
    return math.floor(x + 0.5)


def clamp01(p):
    return max(0.0, min(1.0, p))


def ease_in(p):
    return p * p


def ease_out(p):
    return 1 - (1 - p) * (1 - p)


def ease_in_out(p):
    return 2 * p * p if p < 0.5 else 1 - 2 * (1 - p) * (1 - p)


def overshoot(p):
    c = 1.70158
    return 1 + (c + 1) * math.pow(p - 1, 3) + c * math.pow(p - 1, 2)


# ---- a beat as a line in time --------------------------------------------------------------

def seconds(part, clips):
    """How long a step takes in seconds (ui/beats.py Director._clip_seconds)."""
    clip = part.get('clip')
    if clip and clips and clips.get(clip):
        return clips[clip]['n'] / FPS
    clip = HIT if part.get('kind') == 'move' else (clip if clip in beats.OWN_SECONDS and clip is not None else None)
    return beats.OWN_SECONDS.get(clip, OTHER)


def lands(part, clips):
    """How many milliseconds into a step the move lands (the frame fx/index.json says)."""
    info = clips.get(part.get('clip')) if part.get('clip') and clips else None
    ms = seconds(part, clips) * 1000
    if not info and (part.get('clip') == HIT or part.get('kind') == 'move'):
        return HIT_AT * 1000
    if not info:
        return ms / 2
    return (info['n'] / 2 if info.get('hit') is None else info['hit']) * FRAME


def plan(beat, clips, speed=1):
    """``{'length', 'cues', 'steps'}``: how long the beat takes in milliseconds, and for each part of it a cue
    ``{'t', 'phase', 'part', 'items'}`` -- when its lines are shown (phase 'start', 'hit', 'end' or 'lines'; a
    lines part shows up to MOST_LINES of them, one a latency) -- and ``{'t0', 't1', 'hit', 'part'}`` for each
    step that is played.  The times are the director's: the seat's play queue waits no longer than this.  At a
    ``speed`` of 2 or 4 everything comes sooner by it: the client is told a beat was shown that much sooner."""
    t, cues, steps = 0.0, [], []
    speed = speed or 1
    latency, after = LATENCY / speed, AFTER_CLIP / speed
    for i, part in enumerate(beat.get('parts') or []):
        if 'lines' in part:
            lines, start = part['lines'], t
            for k, item in enumerate(lines):
                cues.append({'t': start + latency * min(k, MOST_LINES - 1), 'phase': 'lines', 'part': i, 'items': [item]})
            t += min(len(lines), MOST_LINES) * latency
            continue
        ms, hit = seconds(part, clips) * 1000 / speed, lands(part, clips) / speed
        # a Mega Evolution's step ends its cue as its clip is over, not after the pause the other steps keep for the
        # HP bar (there is none to walk there): the Pokemon is shown in its other form as the animation is done
        end = t + ms if part.get('clip') == MEGA_CLIP else t + ms + after
        cues.append({'t': t, 'phase': 'start', 'part': i, 'items': part.get('start') or []})
        cues.append({'t': t + hit, 'phase': 'hit', 'part': i, 'items': part.get('hit') or []})
        cues.append({'t': end, 'phase': 'end', 'part': i, 'items': part.get('end') or []})
        steps.append({'t0': t, 't1': t + ms, 'hit': t + hit, 'part': part})
        t += ms + after
    return {'length': max(t, latency), 'cues': cues, 'steps': steps}


def lines(beat):
    """The lines of a beat in the order they were told (what the log shows without animations)."""
    out = []
    for part in beat.get('parts') or []:
        items = part['lines'] if 'lines' in part else (part.get('start') or []) + (part.get('hit') or []) + (part.get('end') or [])
        out.extend(item[1] for item in items if item[0] == 'log')
    return out


def goes_away(own):
    """A step after which the Pokémon it is played on is not there any more (it went back, it fainted): the
    window sets the field again before it is drawn as it rests."""
    return own in (WITHDRAW, FAINT)


# ---- the camera and the blows -----------------------------------------------------------------

def zoom_in(age):
    """How far in the camera goes after a heavy blow, ``age`` seconds after it landed: in over a twelfth of a
    second, held to a fifth, back by BLOW_SECONDS."""
    if age < 1 / 12:
        return ease_out(age * 12)
    if age < 0.2:
        return 1.0
    return 1 - ease_in_out(clamp01((age - 0.2) / (BLOW_SECONDS - 0.2)))


def blow(age, power, calm):
    """What a blow does to the camera ``age`` seconds after it landed: ``{'x', 'y', 'z'}`` -- the field is
    shaken (by half pixels), less as it goes; a heavy one (``power`` 1) has the camera go in toward the Pokémon
    struck.  ``power`` is 0 (nothing, or less than a fifth of the HP lost) to 1 (half of it or more)."""
    if calm or not power > 0 or age < 0 or age >= BLOW_SECONDS:
        return {'x': 0.0, 'y': 0.0, 'z': 1.0}
    fade = 1 - age / BLOW_SECONDS
    amp = (2 + 5 * power) * fade
    return {'x': js_round(amp * math.sin(age * 95) * 2) / 2,
            'y': js_round(amp * math.cos(age * 78) * 2) / 2,
            'z': 1.0 if power < 1 else 1 + PUSH * zoom_in(age)}


def power_of(lost):
    """How much of a blow a move is by the HP it took (percent): 0 under a fifth of the Pokémon's HP, then up
    to 1 at half of it or more."""
    return 0 if lost < 20 else min(1, lost / 50)


# ---- how a Pokémon is shown while the window draws a step itself --------------------------------------

def pose(run, side, t, calm, from_, to):
    """``{'dx', 'dy', 'scale', 'alpha', 'flash', 'solid'}``: where the Pokémon (``side``: a side of the stage -- its
    ``name``, its ``sprite`` and its ``scale``) stands from its own place, how big and how opaque it is, and how
    it flashes (its opaque pixels in ``solid``), ``t`` seconds into a step the window draws itself (``run['own']``);
    ``from`` and ``to`` are its own place and the other one's."""
    out = {'dx': 0.0, 'dy': 0.0, 'scale': 1.0, 'alpha': 1.0, 'flash': 0.0, 'solid': run.get('color') or WHITE}
    own = run.get('own')
    mine, theirs = run.get('user') == side.name, run.get('target') == side.name
    if own == SENDOUT and mine:                    # coming out: growing from small, with a flash
        p = clamp01(t / beats.OWN_SECONDS[SENDOUT])
        if calm:
            out['alpha'] = p
        else:
            out['scale'] = 0.1 + 0.9 * overshoot(p)
            out['alpha'] = min(1, p * 4)
        out['flash'] = max(0, 1 - t / 0.25)
    elif own == WITHDRAW and mine:                 # going back: shrinking
        p = clamp01(t / beats.OWN_SECONDS[WITHDRAW])
        out['scale'] = 1.0 if calm else 1 - 0.92 * ease_in(p)
        out['alpha'] = 1 - (p if calm else 0.7 * ease_in(p))
    elif own == FAINT and mine:                    # fainting: sinking and fading
        p = clamp01(t / beats.OWN_SECONDS[FAINT])
        out['dy'] = 0.0 if calm else ease_in(p) * side.sprite.height * side.scale * 0.3
        out['alpha'] = 1 - ease_in(p)
    elif own == HIT:
        if mine and not calm:                      # at the other one, and back
            p = ease_in_out(t / 0.15) if t < 0.15 else (1.0 if t < 0.25 else 1 - ease_in_out(clamp01((t - 0.25) / 0.25)))
            out['dx'] = (to[0] - from_[0]) * 0.22 * p
            out['dy'] = (to[1] - from_[1]) * 0.22 * p
        elif theirs and t >= HIT_AT:               # struck: a flash, a shake
            q = clamp01((t - HIT_AT) / 0.25)
            out['flash'] = 1.0 if (q < 0.2 or 0.4 <= q < 0.6) else 0.0
            if not calm:
                out['dx'] = (1 - q) * 7 * math.sin(q * math.pi * 6)
    elif mine:                                     # a status, the weather: a glow in the move's colour
        p = clamp01(t / (run['length'] / 1000))
        out['flash'] = math.sin(math.pi * p) * 0.5
    return out


def ball(run, side, t, calm, w, h):
    """Poké Ball animation state for ``SENDOUT`` and ``WITHDRAW`` steps (None otherwise or when ``calm``).
    Returns ``{'x', 'y', 'r', 'angle', 'alpha', 'burst', 'beam', 'k'}`` in stage coordinates (``k``: the
    field's width against the desk's 600 -- the ball's own sizes follow the field like the clips do)."""
    if calm or not run or run.get('user') != side.name:
        return None
    own = run.get('own')
    if own not in (SENDOUT, WITHDRAW):
        return None
    k = w / 600.0
    tx, ty = side.place[0], side.place[1]
    from_left = side.name == 'my'
    edge_x = -16.0 * k if from_left else float(w) + 16.0 * k
    if own == SENDOUT:
        p = clamp01(t / beats.OWN_SECONDS[SENDOUT])
        if p >= 0.8:
            return None
        if p < 0.35:
            q = p / 0.35
            x = edge_x + (tx - edge_x) * q
            y = (ty - 40.0 * k) + 40.0 * k * q - 4.0 * 52.0 * k * q * (1.0 - q)
            return {'x': x, 'y': y, 'r': 12.0 * k, 'angle': q * 540.0 * (1.0 if from_left else -1.0),
                    'alpha': 1.0, 'burst': None, 'beam': None, 'k': k}
        q = (p - 0.35) / 0.45
        return {'x': float(tx), 'y': float(ty), 'r': 12.0 * k * (1.0 + 0.3 * q), 'angle': 0.0,
                'alpha': max(0.0, 1.0 - q * 1.4),
                'burst': {'r': 10.0 * k + 44.0 * k * ease_out(q), 'alpha': (1.0 - q) * 0.85},
                'beam': None, 'k': k}
    # WITHDRAW
    p = clamp01(t / beats.OWN_SECONDS[WITHDRAW])
    bx = tx - 68.0 * k if from_left else tx + 68.0 * k
    by = ty - 36.0 * k
    if p < 0.6:
        q = p / 0.6
        return {'x': float(bx), 'y': float(by), 'r': 12.0 * k, 'angle': 0.0,
                'alpha': min(1.0, q * 3.0),
                'burst': None,
                'beam': {'x0': float(bx), 'y0': float(by), 'x1': float(tx), 'y1': float(ty),
                         'alpha': (1.0 - 0.3 * q) * 0.75}, 'k': k}
    q = (p - 0.6) / 0.4
    x = bx + (edge_x - bx) * q
    y = by - 12.0 * k * q
    return {'x': x, 'y': y, 'r': 12.0 * k, 'angle': q * 240.0 * (-1.0 if from_left else 1.0),
            'alpha': max(0.0, 1.0 - q), 'burst': None, 'beam': None, 'k': k}


# ---- where things stand --------------------------------------------------------------------

def effect_scale(field_w):
    """The EFFECT_SCALE of a stage whose drawing space is ``field_w`` wide: a fixed multiple drew a phone's tall
    field at desk size (the user's word 2026-12-21), so the multiple follows the field (600 is the desk's)."""
    return EFFECT_SCALE * field_w / 600.0


def fit(zone_w, zone_h, w, h):
    """How big a picture of ``w x h`` pixels is shown to fit a zone: as SPRITE_SCALE, less where it does not
    fit in the part of the zone a Pokémon takes up at most (ZONE_SHARE)."""
    return min(SPRITE_SCALE, ZONE_SHARE * zone_w / max(w, 1), ZONE_SHARE * zone_h / max(h, 1))


# Where a Pokémon's feet stand while the stage draws it (web/fx.js Stage, the user's word of 2026-12-21:
# the small ones stood in the middle of the air): the zone's bottom edge less an inset.  On its side the
# zones are the field's own boxes (client.css [data-fx="on"], scaled with the field) and the insets put
# the feet on the picture's ground (342 and 232 of the field's 370); held upright they are the grid's
# rows, and the feet keep to the line the static pictures stand on (client.css [data-layout="tall"]
# .pivot, the same inset).  A desk draws with the same line: the insets put the feet on the picture's
# ground there too (2027-01-01, pending issue 206; a theme's scene and its shifts are retuned with it).
FEET_INSETS = {'wide': {'my': 52, 'foe': 63}, 'tall': {'my': 4, 'foe': 6},
               'desktop': {'my': 41, 'foe': 51}}


def feet_of(zone, layout, side):
    """The y the feet of ``side`` ('my' | 'foe') stand at on ``layout`` ('tall' | 'wide' | anything else):
    the zone's bottom less the layout's inset, or None where the Pokémon keeps the zone's middle."""
    inset = FEET_INSETS.get(layout)
    return None if not inset else zone[1] + zone[3] - inset[side]


def place_of(zone, feet, height, scale):
    """Where the drawn centre of a sprite of ``height`` pixels shown ``scale`` times stands (a page's
    ``place_of``): over the ground ``feet`` where the side has one -- its feet reach it --, else in the
    middle of the zone, as a desk has always drawn it."""
    y = zone[1] + zone[3] / 2 if feet is None else feet - height * scale / 2
    return js_round(zone[0] + zone[2] / 2), js_round(y)


def plate_tops(top):
    """Where the plates of a Pokémon stand whose top-most drawn pixel is ``top`` pixels under the field's top:
    the tops of its badges, its name and its HP bar, in the field's own coordinates (the page's plateTops)."""
    hp = top - PLATE_GAP - PLATE_BAR
    shift = max(0, PLATE_TOP - (hp - 2 * PLATE_STEP))
    return (hp - 2 * PLATE_STEP + shift, hp - PLATE_STEP + shift, hp + shift)


def ink_top(w, h, frames):
    """The first row any frame of a sprite (``w x h`` pixels, RGBA, a ``bytes`` a frame) draws on: many have
    empty rows over the Pokémon (a bird in flight: 60 of its 190), and what stands over a Pokémon is placed
    from what is drawn.  ``h`` where a frame draws nothing (the page's inkTop)."""
    top = h
    for data in frames:
        for y in range(top):
            if any(data[y * w * 4 + 3:(y * w + w) * 4:4]):
                top = y
                break
        if top <= 0:
            break
    return top


class Mapping(object):
    """The animation's own 512 x 384 screen on the field (``mapper``)."""

    def __init__(self, mirror, at, screen):
        self.mirror = mirror           # the user is to the right of the target: what goes from one to the other goes the other way
        self.at = at                   # at(x, y, focus, pattern): where a cel of the clip stands (pattern: a Pokémon's cel)
        self.screen = screen           # screen(x, y): where a point of that screen lies (a cel focused on the screen)
        self.user = None               # whose Pokémon the clip's cel of the user stands for, and its cel of the target
        self.target = None             # (told by Stage.mapping: the step's two, the other way round for an OppMove clip)


def actors(clip, user, target):
    """The sides whose Pokémon the two cels of a clip stand for: its cel of the user and its cel of the target
    (``clip``: the clip, or its id).  They are the step's ``user`` and ``target`` -- but not for an ``OppMove``
    clip: that is made for the other side's using the move, and is played as it was made, the two the other
    way round (as Essentials plays it): what it draws at its user's place lands on the Pokémon the move is used
    on, and what it draws at its target's place is the Pokémon using it."""
    other = str(getattr(clip, 'id', clip) or '').startswith('oppmove:')
    return (target or user, user) if other else (user, target or user)


def _identity(x, y):
    return (x, y)


def mapper(user, target, home, screen=None):
    """``user`` and ``target`` are where the two Pokémon stand (their centres); ``screen(x, y)`` is where a
    point of the clip's own 512 x 384 screen lies on the field.  With ``home`` one Pokémon is both the user
    and the target (a common animation, a move made on the user itself) every cel keeps its distance from the
    slot it was made for: a Pokémon's cel (``pattern`` -1 the user's, -2 the target's) from its own slot, a
    picture focused on the target from the target's and any other from the user's (what was made for "the two
    of them" lies by the user too: a glow drawn on it is shown there, not a screen away).  The distance is the
    clip's own, shown at the field's size (``screen`` says the ratio, pending issue 129: the offsets used to
    keep the clip's pixels whatever the field's size, and scattered past the Pokémon on a phone).
    Without ``home`` the clip's line is laid from the user's slot to the target's, reversed when the target
    stands to the user's left (``mirror``: the pictures between the two are mirrored then).  The two Pokémon
    the clip poses ride the line; a picture focused on one Pokémon alone (focus 1 and 2) keeps its distance
    from that Pokémon's own place at the field's size, never flipped -- Essentials lays those out by the slot
    they were made for, and a flame drawn under the target stays under it however the line runs (pending
    issue 128: fitting the line to a reversed pair of places turned those offsets upside down); the pictures
    between the two (focus 3) ride the line, as before."""
    screen = screen or _identity
    zero = screen(0, 0)

    def spread(x, y):
        """The clip offset (x, y) at the field's size."""
        return (screen(x, y)[0] - zero[0], screen(x, y)[1] - zero[1])

    if home:
        def at(x, y, focus, pattern=None):
            if focus == 4:
                return screen(x, y)
            frm = (USER if pattern == -1 else TARGET) if pattern is not None and pattern < 0 else (TARGET if focus == 1 else USER)
            ox, oy = spread(x - frm[0], y - frm[1])
            return (user[0] + ox, user[1] + oy)
        return Mapping(False, at, screen)
    # one above the other rather than side by side: the line keeps some length, or the screen of the clip would
    # fold up.  Where an axis is clamped, the line no longer ends at the target's own place; there the target's
    # cel takes its stand on the target instead (as with ``home``), so a move's animation stays on the Pokémon
    # it is made on.
    dx, dy = target[0] - user[0], target[1] - user[1]
    x_clamped, y_clamped = abs(dx) < 64, abs(dy) < 32
    sx = ((-64 if dx < 0 else 64) if x_clamped else dx) / (TARGET[0] - USER[0])
    sy = ((-32 if dy < 0 else 32) if y_clamped else dy) / (TARGET[1] - USER[1])

    def at(x, y, focus, pattern=None):                  # ``pattern``: of a Pokémon's cel, which slot is its own (a home play alone)
        if focus == 4:
            return screen(x, y)
        if pattern is None and focus in (1, 2):         # a picture made for one Pokémon's place: by that place,
            slot = TARGET if focus == 1 else USER       # at the field's size, whichever way the line runs
            place = target if focus == 1 else user
            ox, oy = spread(x - slot[0], y - slot[1])
            return (place[0] + ox, place[1] + oy)
        px, py = user[0] + (x - USER[0]) * sx, user[1] + (y - USER[1]) * sy
        if pattern == -2:
            if x_clamped:
                px = target[0] + spread(x - TARGET[0], 0)[0]
            if y_clamped:
                py = target[1] + spread(0, y - TARGET[1])[1]
        return (px, py)
    return Mapping(sx < 0, at, screen)


def layer(priority, focus, user, target):
    """Over what a cel that is not a Pokémon is drawn (pbSpriteSetAnimFrame): behind everything (10), in front
    of everything (80), just behind or just in front of the Pokémon it is focused on.  ``user`` and ``target``
    are the two sides (objects with a ``z``), or None."""
    on = target if focus == 1 else (user if focus == 2 else None)
    if priority == 0:
        return 10
    if priority == 2:
        return on.z - 1 if on is not None else 20
    if priority == 3:
        return on.z + 1 if on is not None else 80
    return 80


def tone(cel):
    """The tone a cel gives its picture (RGSS: the channels moved, the picture faded to grey), None when it
    gives none."""
    return (cel[TR], cel[TG], cel[TB], cel[TGRAY]) if (cel[TGRAY] or cel[TR] or cel[TG] or cel[TB]) else None


def color(cel):
    """The colour a cel pulls its picture toward (RGSS: by the colour's alpha), None when it gives none."""
    return (cel[CR], cel[CG], cel[CB], cel[CA]) if cel[CA] else None


def toward(c, v):
    """Where a channel of ``c`` lies after it moved toward ``v`` (RGSS: by no more than half the way there)."""
    d = min(abs(c - v), 127.5)
    return v + d if c > v else v - d


def shaded(r, g, b, tint=None, paint=None, solid=None):
    """A pixel (0-255 a channel) as ``tone`` and ``color`` make it, or in ``solid`` (a flash: every opaque pixel
    takes that colour) -- what the page's ``shade`` does to a picture, one pixel at a time."""
    if solid:
        return (solid[0], solid[1], solid[2])
    if tint:
        luma = 0.299 * r + 0.587 * g + 0.114 * b
        k = 1 - tint[3] / 255
        r = (r - luma) * k + luma + tint[0]
        g = (g - luma) * k + luma + tint[1]
        b = (b - luma) * k + luma + tint[2]
    if paint and paint[3]:
        a = paint[3] / 255
        r += (toward(r, paint[0]) - r) * a
        g += (toward(g, paint[1]) - g) * a
        b += (toward(b, paint[2]) - b) * a
    # a canvas keeps the channels as whole numbers, halves to the even one
    return (round(min(255, max(0, r))), round(min(255, max(0, g))), round(min(255, max(0, b))))


def _blank():
    return {'picture': None, 'x': 0, 'y': 0, 'opacity': 0, 'colour': [0, 0, 0, 0], 'colourOpacity': 0, 'moves': None}


def _copy_plane(one):
    return {'picture': one['picture'], 'x': one['x'], 'y': one['y'], 'opacity': one['opacity'],
            'colour': list(one['colour']), 'colourOpacity': one['colourOpacity']}


def plane_states(timings, frames):
    """The state of the two planes of a clip ('bg': behind everything, 'fg': in front of it), frame by frame,
    as PBAnimation#playTiming leaves them: a timing sets one at its frame, and one that moves it goes from
    where it was then to where it says over its duration.  ``timings``: ``[frame, which, 'set', picture, opacity,
    x, y, colour]`` and ``[frame, which, 'move', duration, opacity, x, y, colour]`` (the sounds left out);
    a ``picture`` is whatever stands for the loaded picture, None for a colour."""
    state = {'bg': _blank(), 'fg': _blank()}
    states = []
    for f in range(frames):
        for i, t in enumerate(timings):                 # the moves that are on the go
            duration = (t[3] or 0) if t[2] == 'move' else 0
            if duration <= 0 or t[0] > f or t[0] + duration < f:
                continue                               # its last frame included
            one = state[t[1]]
            frm = one["moves"].get(i) if one["moves"] else None      # not set yet on the frame it starts
            if frm is None:
                continue
            fraction = (f - t[0]) / duration
            if one['picture'] is None:
                if t[4] is not None:
                    one['colourOpacity'] = frm['opacity'] + (t[4] - frm['opacity']) * fraction
            else:
                if t[5] is not None:
                    one['x'] = frm['x'] - ((t[5] - frm['x']) * fraction)
                if t[6] is not None:
                    one['y'] = frm['y'] - ((t[6] - frm['y']) * fraction)
                if t[4] is not None:
                    one['opacity'] = frm['opacity'] + (t[4] - frm['opacity']) * fraction
            if t[7]:
                for k in range(4):
                    one['colour'][k] = frm['colour'][k] + (t[7][k] - frm['colour'][k]) * fraction
        for i, t in enumerate(timings):                 # what this frame starts
            if t[0] != f:
                continue
            one = state[t[1]]
            if t[2] == 'set':
                if t[3]:
                    one.update({'picture': t[3], 'x': -(t[5] or 0), 'y': -(t[6] or 0), 'opacity': t[4] or 0,
                                'colour': list(t[7]), 'colourOpacity': 0})
                else:
                    one.update({'picture': None, 'opacity': 0, 'colour': list(t[7]), 'colourOpacity': t[4] or 0})
            elif t[2] == 'move' and (t[3] or 0) > 0:
                one['moves'] = one['moves'] or {}
                one['moves'][i] = {'x': one['x'], 'y': one['y'],
                                   'opacity': one['colourOpacity'] if one['picture'] is None else one['opacity'],
                                   'colour': list(one['colour'])}
        states.append({'bg': _copy_plane(state['bg']), 'fg': _copy_plane(state['fg'])})
    return states


def sampling(zoom_x, zoom_y, angle, device, sharp):
    """How a picture is scaled onto the screen, a pixel of which is ``device`` of the canvas's units: ``0``
    nearest (a whole number of pixels each); ``1`` smoothly as it is; or its pixels put out so many times each
    (``2`` or more) and then smoothly by less than that -- as sharp as nearest where the scale lies between whole
    numbers (1.8, as the Pokémon are shown).  A picture that is not ``sharp`` (the pictures of a clip), one
    turned, one not as wide as tall, or one made smaller than its pixels is scaled smoothly as it is."""
    shown = zoom_x * (device or 1)
    if not sharp or zoom_x != zoom_y or shown < 1 or angle % 360:
        return 1
    return 0 if abs(shown - js_round(shown)) < 0.02 else max(2, math.ceil(shown))


def state_at(state, unapplied, faints):
    """The state of the field as it is at a point of the beat: the HP the beat had not told of yet is put back
    (``unapplied``: its ``['hp', side, place, percent]`` items -- what an item tells of is in per cent, the
    state's ``hp_perc`` a share), and a Pokémon that faints later in the beat is still up (the window clears it
    when the step it fainted in is over)."""
    out = copy.deepcopy(state or {})
    teams = {'my': out.get('my_team'), 'foe': out.get('foe_team')}
    for item in unapplied:
        team = teams.get(item[1])
        if team and team.get('pkms') and 0 <= item[2] < len(team['pkms']):
            pkm = team['pkms'][item[2]]
            pkm['hp_perc'] = (pkm.get('hp_perc') or 0) - item[3] / 100
    for who in faints:
        team = teams.get(who[0])
        if team and team.get('pkms') and 0 <= who[1] < len(team['pkms']):
            team['pkms'][who[1]]['alive'] = True
    return out


def _changed(root, path, value, gone):
    """``root`` with ``value`` at ``path`` (keys of dictionaries, indexes of lists), or with nothing there
    (``gone``): what is on the way to it is copied, the rest is the root's own -- nothing of it is touched."""
    if not path:
        return None if gone else value
    key, rest = path[0], path[1:]
    out = list(root) if type(root) is list else dict(root)
    if rest:
        out[key] = _changed(root[key], rest, value, gone)
    elif gone:
        del out[key]
    else:
        out[key] = value
    return out


def patched(state, told):
    """The state of an earlier point of the battle, from ``state`` (the later one) and what was other then
    (``main/beats.changes``): what the two do not differ in is shared with ``state``, so neither is to be
    changed.  The values of ``told`` are put in as they are."""
    for change in told:
        state = _changed(state, change[0], change[1], len(change) > 2)
    return state


def kept_up(state, who):
    """``state`` with the Pokémon ``who`` (``[side, place]``) still on the field: it fainted, but its fainting is
    being played.  Nothing of the state given is touched."""
    key = who[0] + '_team'
    team, pkm = dict(state[key]), dict(state[key]['pkms'][who[1]])
    pkm['alive'] = True
    team['pkms'] = list(team['pkms'])
    team['pkms'][who[1]] = pkm
    out = dict(state)
    out[key] = team
    return out


def _fainting(beat):
    """``{cue: the Pokémon fainted in the beat whose fainting is not over at that cue}``: a Pokémon that faints keeps
    its place from the start of the beat to the end of the step it fainted in -- its bar runs out as the blow lands
    and the window is told it is gone at the first cue after -- so that the step can sink and fade it."""
    out, at = {}, 0
    for part in beat.get('parts') or []:
        if 'lines' in part:
            at += len(part['lines'])
            continue
        if part.get('kind') == 'faint' and part.get('user'):
            for cue in range(at + 3):
                out.setdefault(cue, []).append(part['user'])
        at += 3
    return out


def _told_along(beat, state, told):
    """The states of the cues of a beat that says what the battle was at each of them (``v`` 2, ``ui/beats.py``):
    one a cue -- the state of the beat's end with what was other then put back (``patched``; a cue that says
    nothing is the end's state itself) -- and the Pokémon whose fainting is not over still on the field.  Cues
    that come to the same are given one state, the same object: a window is set where it is another."""
    def down(shown, who):
        team = shown.get(who[0] + '_team') or {}
        return 0 <= who[1] < len(team.get('pkms') or []) and not team['pkms'][who[1]].get('alive')

    out, up, was, base, last_patch = [], _fainting(beat), None, None, object()
    for cue, patch in enumerate(told):
        if patch is None:
            shown = state                    # the end's state: nothing was other
        elif patch != last_patch:
            shown = patched(state, patch)
        else:
            shown = base                     # as the cue before
        base, last_patch = shown, patch
        keeping = tuple(who for who in up.get(cue, ()) if down(shown, who))
        if was is not None and was[0] is shown and was[1] == keeping:
            out.append(out[-1])              # as the cue before, and nobody else is kept up
            continue
        for who in keeping:
            shown = kept_up(shown, who)
        was = (base, keeping)
        out.append(shown)
    return out


def cue_states(beat, state):
    """The states the page's window is set to along a beat that it animates: a list with an entry for each cue of
    ``plan(beat)`` -- the state of the field as the window is set to it at that cue, or None where the cue sets no
    window.  The desktop's player (``ui/fx_player.py``) sets its window by the same.

    A beat that says what the battle was at each of its cues (``'cues'``, since 2026-12-13: ``ui/beats.py``)
    has a state for each of them, and only a Pokémon whose fainting is not over yet is kept on the field
    (``_told_along``).

    A beat that says nothing of it -- those recorded before, in replays -- is read off the state of its end as
    the page's player kept the rule for itself until batch 4h of the refactor (``_cue`` of ``web/fx.js``): where a
    step sends a Pokémon out (at its start), and wherever the cue tells of HP (the HP told in the lines of no step,
    the end of a turn, counts too).  Which cues set it does not depend on the clips or on the speed.  The server
    works the page's view models out for these states (``app/web_server.py``); ``tests/test_ui_fx.py`` holds the
    desktop's player to it."""
    laid = plan(beat, None, 1)
    told = beat.get('cues')
    if told is not None and len(told) == len(laid['cues']):
        return _told_along(beat, state or {}, told)
    unapplied, faints = [], []
    out = [None] * len(laid['cues'])
    for step in laid['steps']:
        part = step['part']
        for when in ('start', 'hit', 'end'):
            unapplied.extend(item for item in part.get(when) or [] if item[0] != 'log')   # the HP not shown yet, in order
        if part.get('kind') == 'faint' and part.get('user'):
            faints.append(part['user'])
    parts = beat.get('parts') or []
    for k, cue in enumerate(laid['cues']):
        told = False
        for item in cue['items']:
            if item[0] != 'log':                       # what the cue tells of the field
                if item in unapplied:
                    unapplied.remove(item)
                told = True
        if told or (cue['phase'] == 'start' and parts[cue['part']].get('kind') == 'sendout'):
            out[k] = state_at(state, unapplied, faints)
    return out
