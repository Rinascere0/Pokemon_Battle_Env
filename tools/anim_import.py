# -*- coding: utf-8 -*-
"""Import the battle animations of The Gen 9 Move Animation Project into the assets.

The project is a table of animations in Pokémon Essentials' format (``Data/PkmnAnimations.rxdata``: frames of
cels, 27 numbers each) and the pictures and sounds they refer to (``Graphics/Animations/``,
``Audio/SE/Anim/``).  This tool reads the table without Ruby (``tools/anim_rxdata.py``) and writes what the
clients play (``web/fx.js``, ``docs/plans/BATTLE_ANIMATION.md``):

- ``clips/<id>.json``: one animation: its frames (a frame is the list of its cels, each 27 numbers as in the
  table; a cel that is not there is null) and its timings (sound cues, backdrop and foreground planes);
- ``index.json``: every clip with how long it is and on which frame it lands, and under which engine move
  it is played;
- ``sheets/``, ``planes/``: the pictures, a sheet cut to the rows its clips use;
- ``se/``: the sounds the clips play, under names a URL can carry;
- ``CREDITS.md``: where it all comes from;
- ``COVERAGE.md``: which moves of the engine have a clip and which have none, whether every move the preset
  teams carry has one, and which event of the engine plays which common animation.

A clip's id is ``move:<key>`` for ``Move:NAME``, ``oppmove:<key>`` for ``OppMove:NAME`` (the same move played
by the other side: the project has these for some moves) and ``common:<name>`` for ``Common:NAME``; ``<key>``
is the move's key in ``data/moves.py``.

Usage, from the root of the repository (the project unpacked anywhere outside it; Pillow is needed for the
sheets, and it is not among the requirements of the game):

    python tools/anim_import.py --source "<the project: Data/, Graphics/, Audio/>"
    python tools/anim_import.py --source <dir> --moves earthquake,icebeam --common StatUp,HealthUp
    python tools/anim_import.py --source <dir> --report       # what was read, and why a clip was left out

Every record of the table that names a move of the engine (``Move:`` and ``OppMove:``) and every ``Common:``
one is taken; ``--moves`` and ``--common`` take some only.  What was in the four folders of the output
before and is not written again is deleted: the output is made by this tool alone.

What stays on the field while a weather or a terrain lasts is in the catalog too (``keep`` of the clip the
weather or the terrain opens with, ``KEEP``), and is played by ``web/fx.js`` without its sounds.
"""
import argparse
import contextlib
import io
import json
import math
import os
import re
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# The cel's properties, as AnimFrame of Essentials numbers them
X, Y, ZOOMX, ANGLE, MIRROR, BLEND, VISIBLE, PATTERN, OPACITY = range(9)
ZOOMY, CR, CG, CB, CA = 11, 12, 13, 14, 15
TR, TG, TB, TGRAY = 16, 17, 18, 19
LOCKED, PRIORITY, FOCUS = 20, 25, 26

# what a cel that says nothing of a property means (pbResetCel of the animation player)
DEFAULTS = [0, 0, 100, 0, 0, 0, 1, 0, 255, 0, 0, 100, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 4]

CELL, PER_ROW, FPS = 192, 5, 20
FOCUSUSER, FOCUSTARGET = (128, 224), (384, 96)     # Battle::Scene::FOCUSUSER_X/Y, FOCUSTARGET_X/Y
NEAR = 90            # how far from where the target stands an effect still lies on it

SOURCE_URL = 'https://eeveeexpo.com/resources/1480/'
ENGINE_URL = 'https://github.com/Rinascere0/Pokemon_Battle_Env'
# What stays on the field while a weather or a terrain lasts (``keep`` of a clip in the catalog; the page
# plays it, web/fx.js Stage.field): the look of the weather or the terrain is taken from the clip it opens
# with.  ``loop``: the frames of it played over and over (from, up to: the last one not included);
# ``hold``: the frame whose planes (a picture or a colour over the whole field) stay, ``planes`` times as
# strong as in the clip (1: as strong); ``scroll``: how far the plane held moves each frame, to the left
# (RGSS Plane#ox); ``tint``: a colour over the field besides, ``[r, g, b, alpha]``.  Read off the clips
# frame by frame (their planes fade in and out, their particles fall once).
KEEP = {
    'common:sun': {'hold': 8, 'planes': 0.35},                     # the rays from the top left corner, faint
    'common:rain': {'loop': [0, 30], 'tint': [24, 48, 128, 0.14]},  # the streaks fall; the field is darker
    'common:sandstorm': {'hold': 10, 'scroll': 25},                # the sand blown across, as strong as in the clip
    'common:hail': {'loop': [4, 27], 'hold': 10, 'planes': 0.35},  # the flakes fall; the field is cold
    'common:grassyterrain': {'loop': [9, 31], 'hold': 25, 'planes': 0.22},         # the tufts; the field green
    'common:electricterrain': {'loop': [3, 23], 'hold': 13, 'planes': 0.2},        # the sparks pulse
    'common:mistyterrain': {'hold': 20, 'planes': 0.25},            # the mist, the field violet
    'common:psychicterrain': {'loop': [29, 34], 'hold': 33, 'planes': 0.25},       # the waves; the field purple
}

# The frame a move lands on, where reading it off the clip (``hit_frame``) goes wrong, read off the clips
# by eye instead (``--report`` lists the rest).  The number is the frame, counted from 0.
HIT_OVERRIDES = {
    'move:smartstrike': 34, 'oppmove:smartstrike': 33,      # sparks gather round the target long before the blow
    'move:thunderbolt': 2,                                 # the first bolt strikes; the target shakes after the second
    'move:suckerpunch': 16, 'move:seismictoss': 60,        # the target is taken hold of first, and lands at the end
    'move:knockoff': 14, 'move:judgment': 6, 'move:rocktomb': 6,
    'oppmove:sacredfire': 15,
}

CREDITS = u"""# Credits: battle animations (fx/)

The animations in `fx/` come from **The Gen 9 Move Animation Project** (Eevee Expo resource 1480,
<%s>, the version of 2024-08-09).  `tools/anim_import.py` of
[Pokemon_Battle_Env](https://github.com/Rinascere0/Pokemon_Battle_Env) read its table and copied the
frames, the pictures and the sounds that engine plays; nothing of the project's code is here.

Its credits, as the resource page gives them:

> Thanks to the Reborn team for letting people use their resources. You are awesome.
> Gen 8 Animation Project led by StCooler, with additional contributions by DarrylBD99, WolfPP,
> ardicoozer, riddlemeree, Drake Baku
> Thanks to BellBlitzKing for his Pokemon Sound Effects Pack: Gen 1 to Gen 7 - All Attacks SFX.
> Gen 9 Animation Project led by KRLW890 and Nut0066, with additional contributions by Toxillian,
> QuahogTheCreator, Lcorp, and Shashu-Greninja

The animations are made for Pokémon Essentials.  The art is Nintendo-derived fan work that the project
gives to fan games, as the sprites of `pkm/` are; Pokémon is not ours.
""" % SOURCE_URL


def slug(name):
    """A file name out of anything: small letters, digits and dashes."""
    return re.sub(r'[^a-z0-9]+', '-', str(name).lower()).strip('-') or 'x'


def _tables():
    """``(Moves, list_preset_team_ids, read_team_by_id)``: the engine's move table and the preset teams."""
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        from data.moves import Moves
        from data import teams as read_team
    return Moves, read_team.list_preset_team_ids, read_team.read_team_by_id


def move_key(symbol):
    """The key of the move that a ``Move:NAME`` of the table names, None when the engine has no such move.
    The engine's keys are the names in small letters without blanks and hyphens; a few differ from that
    (``10000000voltthunderbolt``), and those are found through the name."""
    Moves, _, _ = _tables()
    key = re.sub(r'[^a-z]', '', symbol.lower())
    if key in Moves:
        return key
    for k, move in Moves.items():
        if re.sub(r'[^a-z]', '', str(move['name']).lower()) == key:
            return k
    return None


def clip_id(name):
    """``move:<key>``, ``oppmove:<key>`` or ``common:<name>`` for a record called ``Move:NAME`` and so on;
    None for a record that is no animation of a move or a common one (the table holds headings and spare
    slots too) or that names a move the engine has not."""
    for prefix, kind in (('OppMove:', 'oppmove'), ('Move:', 'move')):
        if name.startswith(prefix):
            key = move_key(name[len(prefix):])
            return kind + ':' + key if key else None
    if name.startswith('Common:'):
        return 'common:' + re.sub(r'[^a-z0-9]', '', name[len('Common:'):].lower())
    return None


def frames_of(record):
    """``(frames, dropped)``: the frames of a record, each the list of its cels (27 whole numbers, a cel
    the table does not hold as null) without the frames that are all null at the end, and how many rows of
    the table were not a cel (the editor leaves such rows in)."""
    frames, dropped = [], 0
    for frame in record.get('array') or []:
        cels = []
        for cel in (frame if isinstance(frame, list) else []):
            if isinstance(cel, list) and len(cel) >= 27 and all(
                    v is None or (isinstance(v, (int, float)) and not isinstance(v, bool)) for v in cel[:27]):
                cels.append([DEFAULTS[i] if v is None else int(round(v)) for i, v in enumerate(cel[:27])])
            else:
                dropped += isinstance(cel, list)
                cels.append(None)
        while cels and cels[-1] is None:
            cels.pop()
        frames.append(cels)
    while frames and not any(frames[-1]):
        frames.pop()
    return frames, dropped


def timings_of(record):
    """The timings of a record, by frame.  A sound cue is ``[frame, 'se', name, volume, pitch]``; a plane
    (a picture or a colour over the whole field, behind everything or in front of it) is set by
    ``[frame, 'bg'|'fg', 'set', graphic or None, opacity, x, y, [r, g, b, a]]`` and moved by
    ``[frame, 'bg'|'fg', 'move', duration, opacity or None, x or None, y or None, [r, g, b, a] or None]``."""
    out = []
    for timing in record.get('timing') or []:
        t = getattr(timing, 'ivars', timing)       # as the reader gives it: an object with its variables
        frame, kind = t.get('frame') or 0, t.get('timingType') or 0
        if kind == 0:
            out.append([frame, 'se', t.get('name') or '', 100 if t.get('volume') is None else t.get('volume'),
                        100 if t.get('pitch') is None else t.get('pitch')])
            continue
        colour = [t.get('colorRed') or 0, t.get('colorGreen') or 0, t.get('colorBlue') or 0, t.get('colorAlpha') or 0]
        where = 'bg' if kind in (1, 2) else 'fg'
        if kind in (1, 3):
            out.append([frame, where, 'set', t.get('name') or None,
                        255 if t.get('opacity') is None else t.get('opacity'), t.get('bgX') or 0, t.get('bgY') or 0,
                        colour])
        else:
            out.append([frame, where, 'move', t.get('duration') or 0, t.get('opacity'), t.get('bgX'), t.get('bgY'),
                        colour if any(colour) else None])
    out.sort(key=lambda t: (t[0], t[1] != 'se'))
    return out


def actor(frame, pattern):
    """The first cel of ``frame`` that draws the user (pattern -1) or the target (-2), None when there is none."""
    for cel in frame:
        if cel is not None and cel[PATTERN] == pattern:
            return cel
    return None


def pose(cel):
    """What a clip does to a Pokémon it draws: where it stands, how it is turned, scaled, shown and tinted."""
    return (cel[X], cel[Y], cel[ZOOMX], cel[ZOOMY], cel[ANGLE], cel[MIRROR], cel[OPACITY], cel[VISIBLE],
            cel[TR], cel[TG], cel[TB], cel[TGRAY], cel[CA])


def hit_frame(frames, timings, swapped=False):
    """The frame the move lands on.  The table marks no such frame, so it is read off the clip: the first
    frame the Pokémon struck is not as it rested (knocked back, flashed), unless that comes at the very
    end (the last frame of a clip puts things back); else the first frame an effect stands where it
    stands (a beam that has reached it, the burst of a blow -- a picture that was not there from the first
    frame on: what stands there from the start is the wind-up, as the orbs Absorb gathers); else the frame
    the other Pokémon is back
    where it rested after winding up (the last frame if it never comes back); else the first sound cue
    after the first third of the clip, else the last one, else the middle -- and never the first frame.
    In an ``OppMove`` animation
    (``swapped``) the two have changed places: the one struck is in the user's slot.  ``HIT_OVERRIDES``
    says it where reading it off goes wrong."""
    count = len(frames)
    if not count:
        return None
    struck, where = (-1, FOCUSUSER) if swapped else (-2, FOCUSTARGET)     # the Pokémon the move lands on
    other = -2 if swapped else -1
    first = actor(frames[0], struck)
    reaction = None
    if first is not None:
        for i, frame in enumerate(frames):
            cel = actor(frame, struck)
            if cel is not None and pose(cel) != pose(first):
                reaction = i
                break
    if reaction is not None and reaction < count * 0.85:
        return reaction
    # what stands by the target from the first frame on is the wind-up (the orbs Absorb gathers): the blow is
    # a picture that was not there
    wind = {cel[PATTERN] for cel in frames[0]
            if cel is not None and cel[PATTERN] >= 0 and cel[VISIBLE] == 1 and on_target(cel, where)}
    for i, frame in enumerate(frames):
        if i and any(cel is not None and cel[PATTERN] >= 0 and cel[VISIBLE] == 1 and cel[PATTERN] not in wind
                     and on_target(cel, where) for cel in frame):
            return i
    if reaction is not None:
        return reaction
    first = actor(frames[0], other)
    if first is not None:
        moved = False
        for i, frame in enumerate(frames):
            cel = actor(frame, other)
            if cel is not None and pose(cel) != pose(first):
                moved = True
            elif moved:
                return i
        if moved:
            return count - 1
    cues = sorted(t[0] for t in timings if t[1] == 'se')
    late = [f for f in cues if f >= count / 3.0]
    if late:
        return late[0]
    return cues[-1] if cues and cues[-1] > 0 else count // 2      # a sound of the first frame is the wind-up's


def on_target(cel, where):
    """Whether an effect cel stands within ``NEAR`` of ``where`` (the Pokémon the move lands on, in the
    clip's own screen)."""
    return math.hypot(cel[X] - where[0], cel[Y] - where[1]) <= NEAR


def used_patterns(frames):
    """The numbers of the cells of the sheet the frames draw."""
    return sorted({cel[PATTERN] for frame in frames for cel in frame if cel is not None and cel[PATTERN] >= 0})


def preset_spellings():
    """How the preset teams (``team/``) write the names of their moves: ``{spelling: key}`` (Hidden Power by
    its type is a spelling and a move of its own)."""
    _, list_ids, read_team = _tables()
    out = {}
    with contextlib.redirect_stdout(io.StringIO()):
        for tid in list_ids():
            for pkm in read_team(tid):
                for move in getattr(pkm, 'moves', []):
                    key = move_key(str(move))
                    if key:
                        out[str(move)] = key
    return out


def clip_file(ident):
    """``clips/<id>.json``, the colon of the id as a dash."""
    return 'clips/' + ident.replace(':', '-') + '.json'


def hue_shift(image, hue):
    """The picture with its colours turned by ``hue`` degrees, as RGSS turns a bitmap's for an animation's
    ``hue``."""
    from PIL import Image
    bands = image.convert('RGB').convert('HSV').split()
    turned = bands[0].point(lambda v: (v + int(round(hue * 255 / 360.0))) % 256)
    out = Image.merge('HSV', (turned, bands[1], bands[2])).convert('RGBA')
    out.putalpha(image.getchannel('A'))
    return out


class Files:
    """Writes the pictures and sounds of the project (under ``source``) into ``out``.  Pillow is needed for
    the sheets: a sheet is cut to the rows its clips use and turned in hue where the table says so."""

    def __init__(self, source, out, log=print):
        self.source, self.out, self.log = source, out, log
        self.sheets, self.planes, self.sounds, self.written = {}, {}, {}, set()
        self.names = set()                   # the files written, that two pictures never share a name

    def there(self, *parts):
        return os.path.join(self.source, *parts)

    def graphic(self, name):
        """The file of a picture the table names under ``Graphics/Animations/``: as it is named or with
        ``.png`` added (the table gives both forms for one and the same picture), None when there is none."""
        for candidate in (name, name + '.png', name + '.jpg'):
            path = self.there('Graphics', 'Animations', candidate)
            if os.path.isfile(path):
                return path
        return None

    def _name(self, folder, wanted):
        """``wanted`` under ``folder``, with a number when another file of the folder is called so."""
        stem, ext = os.path.splitext(wanted)
        name, n = wanted, 2
        while os.path.join(folder, name) in self.names:
            name = '%s-%d%s' % (stem, n, ext)
            n += 1
        self.names.add(os.path.join(folder, name))
        return name

    def _write(self, folder, name, data=None, copy_from=None):
        name = self._name(folder, name)
        path = os.path.join(self.out, folder, name)
        if data is None:
            shutil.copyfile(copy_from, path)
        else:
            with open(path, 'wb') as f:
                f.write(data)
        self.written.add(os.path.join(folder, name))
        return folder + '/' + name

    def _sheet(self, path, rows, hue):
        """The bytes of the first ``rows`` rows of the sheet in ``path``, turned by ``hue``."""
        from PIL import Image
        with Image.open(path) as picture:
            image = picture.convert('RGBA')
            height = min(image.height, rows * CELL)
            image = hue_shift(image.crop((0, 0, image.width, height)), hue) if hue else image.crop((0, 0, image.width, height))
            buf = io.BytesIO()
            image.save(buf, 'PNG', optimize=True)
        return buf.getvalue()

    def sheet(self, graphic, rows, hue):
        """The file of the first ``rows`` rows of a sheet, under ``sheets/``, written once for every clip
        that uses it; ``graphic`` as ``graphic()`` takes it.  None when there is no such picture."""
        path = self.graphic(graphic)
        if path is None:
            return None
        key = (path, rows, hue)
        if key not in self.sheets:
            # named by what it is -- the picture, how many rows of it, its hue -- so that the name of a cut
            # does not depend on which clips an import happened to take before it
            self.sheets[key] = self._write(
                'sheets', '%s-r%d%s.png' % (slug(os.path.splitext(os.path.basename(path))[0]), rows,
                                           '-h%d' % hue if hue else ''),
                self._sheet(path, rows, hue))
        return self.sheets[key]

    def plane(self, graphic):
        """A picture a timing draws over the whole field, under ``planes/``; None when there is none."""
        path = self.graphic(graphic)
        if path is None:
            return None
        if path not in self.planes:
            self.planes[path] = self._write('planes', slug(os.path.splitext(os.path.basename(path))[0]) + '.png',
                                            copy_from=path)
        return self.planes[path]

    def sound(self, name):
        """The file a sound of the project (``Audio/SE/Anim/``, with or without its extension) is copied
        to, under ``se/``; None when the project has no such file."""
        if name not in self.sounds:
            found = None
            for base in ('Anim', ''):
                for ext in ('', '.wav', '.ogg', '.mp3'):
                    if os.path.isfile(self.there('Audio', 'SE', base, name + ext)):
                        found = self.there('Audio', 'SE', base, name + ext)
                        break
                if found:
                    break
            self.sounds[name] = None if found is None else self._write(
                'se', slug(os.path.splitext(name)[0]) + os.path.splitext(found)[1].lower(), copy_from=found)
        return self.sounds[name]


def take(record, files):
    """One record of the table as a clip: ``(clip, info)``, the dictionary written to its file and what the
    index says of it; ``(None, why)`` when it cannot be played."""
    name = record.get('name') or ''
    ident = clip_id(name)
    frames, dropped = frames_of(record)
    if not frames:
        return None, 'no frames'
    graphic, hue = record.get('graphic') or '', record.get('hue') or 0
    sheet = None
    patterns = used_patterns(frames)
    if patterns:
        sheet = files.sheet(graphic, max(patterns) // PER_ROW + 1, hue)
        if sheet is None:
            return None, 'its sheet %r is not there' % graphic
    timings = []
    for t in timings_of(record):
        if t[1] == 'se':
            if not t[2]:
                continue                        # the user's cry: the engine has no cries
            sound = files.sound(t[2])
            if sound is None:
                continue                        # the project names a sound it does not carry
            t = t[:2] + [sound] + t[3:]
        elif t[2] == 'set':
            if t[3]:
                plane = files.plane(t[3])
                if plane is None:
                    continue                    # the project names a picture it does not carry
                t = t[:3] + [plane] + t[4:]
            else:
                t = t[:3] + [None] + t[4:]      # a colour over the field
        timings.append(t)
    clip = {'id': ident, 'sheet': sheet, 'timing': timings, 'frames': frames}
    struck_first = name.startswith('OppMove:')       # the animation of the other side: its slots have changed places
    info = {'n': len(frames), 'hit': HIT_OVERRIDES.get(ident, hit_frame(frames, timings, struck_first)), 'sheet': sheet,
            'file': clip_file(ident)}
    if ident in KEEP:
        info['keep'] = KEEP[ident]            # it stays on the field while a weather or a terrain lasts
    if dropped:
        files.log('%s: %d rows of its table are not a cel' % (name, dropped))
    return clip, info


FOLDERS = ('clips', 'sheets', 'planes', 'se')


def played_by():
    """``{clip id: [events]}``: the events of the engine that play each common animation, as ``main/beats.py``
    maps them (a status as ``status: burned``, a stat change as ``+1``)."""
    from main import beats
    out = {}

    def add(clip, event):
        if clip:
            out.setdefault(clip, []).append(event)

    for status, clip in beats.STATUS_CLIPS.items():
        add(clip, 'status: ' + status)
    for table in (beats.STAT_UP, beats.STAT_DOWN, beats.CLIP_OF, beats.OTHERS):
        for event, clip in table.items():
            add(clip, event)
    return out


def _share(part, whole):
    return '%.1f %%' % (100.0 * part / max(whole, 1))


def kept(keep):
    """What the catalog says of how a clip stays on the field, in words (``KEEP``)."""
    words = []
    if 'loop' in keep:
        words.append('frames %d to %d over and over' % tuple(keep['loop']))
    if 'hold' in keep:
        word = 'the planes of frame %d kept' % keep['hold']
        if keep.get('planes', 1) != 1:
            word += ' at %.0f %%' % (keep['planes'] * 100)
        words.append(word)
    if keep.get('scroll'):
        words.append('the plane blown %d pixels a frame' % keep['scroll'])
    if keep.get('tint'):
        words.append('a tint')
    return '; '.join(words) or 'nothing'


def coverage_text(index, moves, spellings, teams, played, left_out=()):
    """``COVERAGE.md``: the clips and the engine's moves (``moves``: ``{key: {'name': ...}}``), the ways the preset
    teams write their moves (``spellings``: ``{spelling: key}`` of ``teams`` teams) and which have a clip, the
    common animations and the events of the engine that play them (``played``: ``played_by()``), and the
    records of the table that could not be played (``left_out``)."""
    clips, have = index['clips'], index['moves']
    without = sorted(key for key in moves if key not in have)
    missing = sorted((spelling, key) for spelling, key in spellings.items() if key not in have)
    both = sum(1 for entry in have.values() if entry.get('opp'))
    out = ['# Coverage: the moves of Pokemon_Battle_Env and the clips in `fx/`', '',
           'Written by `tools/anim_import.py` of [Pokemon_Battle_Env](%s) with `index.json`: a report of that run,'
           " of the engine's move table as the tool read it." % ENGINE_URL, '',
           '**Clips.** %d: %d moves (%d of them also with the animation made for the other side) and %d common ones.'
           % (len(clips), len(have), both, len(index['commons'])), '',
           "**The moves of the engine.** It has %d; %d of them (%s) have a clip here; the page shows the other %d"
           " itself, as a lunge and an impact in the move's type's colour:"
           % (len(moves), len(have), _share(len(have), len(moves)), len(without)), '']
    if without:
        names = ['`%s` (%s)' % (key, (moves[key] or {}).get('name', key)) for key in without]
        out.append(' '.join(names) + '.')
    out += ['',
            '**The preset teams.** The %d teams of `team/` carry %d ways of writing a move (a Hidden Power by its type'
            ' is one each); %d of them (%s) have a clip here.' % (teams, len(spellings), len(spellings) - len(missing),
                                                                 _share(len(spellings) - len(missing), len(spellings)))]
    if missing:
        out.append('Without one: ' + ', '.join('%s (`%s`)' % pair for pair in missing) + '.')
    out += ['', '**The common animations**, the events of the engine that play them (`main/beats.py`: a status as'
            ' `status: burned`, a stat change as `+1`; an event the engine does not have is not listed), and how'
            ' one that is a weather or a terrain stays on the field while it lasts:', '',
            '| clip | frames | lands on | played by | stays on the field |', '|---|---|---|---|---|']
    for name, ident in sorted(index['commons'].items()):
        info = clips[ident]
        out.append('| `%s` | %d | %s | %s | %s |' % (
            ident, info['n'], info['hit'], ', '.join('`%s`' % event for event in played.get(ident, [])) or '--',
            kept(info['keep']) if 'keep' in info else '--'))
    if left_out:
        out += ['', '**Left out** (records that cannot be played):'] + ['- %s: %s' % pair for pair in sorted(left_out)]
    return '\n'.join(out) + '\n'


def import_table(table, source, out, moves=None, common=None, log=print, files=None):
    """Write the clips of ``table`` (the records of an animation table, as ``anim_rxdata.load`` gives them)
    into ``out``: ``(index, left_out)``.  The index is ``{'v', 'fps', 'source', 'clips': {id: info},
    'moves': {key: {'move': id, 'opp': id}}, 'commons': {name: id}}`` -- ``move`` the clip of the move as the
    one playing it sees it, ``opp`` the one made for the other side, where the table has it --; ``left_out`` the records that cannot
    be played, with why.  ``source`` is where the project is (its ``Data/``, ``Graphics/`` and ``Audio/``).

    ``moves``: the keys of the moves to take; None takes every move of the table the engine has.  ``common``:
    the common animations to take (by the name after ``Common:``); None takes them all.  ``files``: how the
    pictures and sounds are written (``Files`` of the project under ``out``).  ``COVERAGE.md`` is written too
    (``coverage_text``).
    """
    for folder in FOLDERS:
        if not os.path.isdir(os.path.join(out, folder)):
            os.makedirs(os.path.join(out, folder))
    files = files or Files(source, out, log)
    commons = None if common is None else {clip_id('Common:' + name) for name in common}
    clips, left_out = {}, []
    for record in sorted(table, key=lambda r: r.get('name') or ''):
        name = record.get('name') or ''
        if name.startswith(('Move:', 'OppMove:')):
            ident = clip_id(name)
            if ident is None or (moves is not None and ident.split(':')[1] not in moves):
                continue
        elif not (name.startswith('Common:') and clip_id(name) is not None and
                  (commons is None or clip_id(name) in commons)):
            continue
        clip, info = take(record, files)
        if clip is None:
            left_out.append((name, info))
            continue
        clips[clip['id']] = info
        with open(os.path.join(out, info['file']), 'w', encoding='utf-8') as f:
            json.dump(clip, f, separators=(',', ':'), sort_keys=True)
        files.written.add(info['file'])
    index = {'v': 1, 'fps': FPS, 'source': SOURCE_URL, 'clips': dict(sorted(clips.items())), 'moves': {}, 'commons': {}}
    for ident in sorted(clips):
        kind, key = ident.split(':', 1)
        if kind == 'common':
            index['commons'][key] = ident
        else:
            index['moves'].setdefault(key, {})['opp' if kind == 'oppmove' else kind] = ident
    with open(os.path.join(out, 'index.json'), 'w', encoding='utf-8') as f:
        json.dump(index, f, indent=1, sort_keys=True)
    with open(os.path.join(out, 'CREDITS.md'), 'w', encoding='utf-8') as f:
        f.write(CREDITS)
    Moves, list_ids, _ = _tables()
    with open(os.path.join(out, 'COVERAGE.md'), 'w', encoding='utf-8') as f:
        f.write(coverage_text(index, Moves, preset_spellings(), len(list_ids()), played_by(), left_out))
    for folder in FOLDERS:                      # what an import before left and this one does not write
        for name in sorted(os.listdir(os.path.join(out, folder))):
            if os.path.join(folder, name) not in files.written:
                os.remove(os.path.join(out, folder, name))
    return index, left_out


def load_table(path):
    """The records of an animation table (what each keeps in its instance variables), read from the
    ``PkmnAnimations.rxdata`` of a project."""
    from tools.anim_rxdata import RUserClass, load
    return [r.ivars for r in load(path) if isinstance(r, RUserClass)]


def main(argv=None):
    parser = argparse.ArgumentParser(description='Import battle animations into the assets (see the module docstring)')
    parser.add_argument('--source', required=True, help='the project unpacked: Data/, Graphics/, Audio/')
    parser.add_argument('--out', default=os.path.join('resource', 'assets', 'fx'), help='where the clips go')
    parser.add_argument('--moves', help='only these moves (keys or names, comma-separated)')
    parser.add_argument('--common', help='only these common animations (comma-separated)')
    parser.add_argument('--report', action='store_true', help='say of every clip how long it is and where it lands')
    args = parser.parse_args(argv)
    moves = [move_key(m.strip()) for m in args.moves.split(',')] if args.moves else None
    common = tuple(c.strip() for c in args.common.split(',')) if args.common else None
    table = load_table(os.path.join(args.source, 'Data', 'PkmnAnimations.rxdata'))
    index, left_out = import_table(table, args.source, args.out, moves, common)
    for name, why in sorted(left_out):
        print('left out: %s (%s)' % (name, why))
    if args.report:
        for ident, info in sorted(index['clips'].items()):
            print('%-36s %3d frames, lands on %s' % (ident, info['n'], info['hit']))
    Moves, _, _ = _tables()
    have = len(index['moves'])
    print('%d clips (%d of the engine\'s %d moves, %d common) -> %s' % (
        len(index['clips']), have, len(Moves), len(index['commons']), args.out))
    return 0


if __name__ == '__main__':
    sys.exit(main())
