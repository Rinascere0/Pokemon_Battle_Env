"""Beats: what the battle told, gathered into what a seat that animates the battle plays as one.

The engine reports event by event (``engine/events.py``), and ``BattleLog`` sends every event to the seats as
it comes, with the text of the log.  A client that animates cannot take them one by one: a move is one thing
to show, told in a dozen events ("used Earthquake!", the damage, "It's super effective!", a status, a
fainting), and only the first of them says which move it is.  So when a seat asks for animation the log does
not send what it is told: it hands it to a ``Director``, which keeps the events until one comes that starts
something else, and then the game sends what was kept together: a beat.

A beat is a list of parts, in the order the events were told:

- a step: what is played on the field -- a move, a Pokémon coming out or going back, one fainting, a stat
  up or down, a status, the weather, the terrain -- with the lines told of it before it lands (``start``),
  as it lands (``hit``) and after (``end``).  It is played on the Pokémon the event tells of (``user``);
  what is told of nobody (the weather or the terrain that sets in) is played on the field as a whole
  (``user`` None);
- lines told of no step.

Every line the log makes of an event is in exactly one of those places, in the order it was told, and that a
Pokémon lost or regained HP is told with its line (``['hp', seat, place, percent]``).  So a client that plays
a beat shows the same battle log as one that takes the events one by one (``tests/test_beats.py`` holds the
two side by side); it only spreads them over the time the steps take.

A beat's own length is what a client takes to play it (``Director.seconds``); the seat's play queue waits that
long for the seat to say it was shown, and ``GRACE`` longer (until stage 4, batch 4j of the refactor, the battle
itself did).

Nothing here changes a game: the director asks which Pokémon of a seat is on the field to know who a step is
played on, and nothing else.  The engine is not told of beats; the other drivers (the arena, the training
environment) never make a director.

What a seat is sent is made by ``for_seat``: the seats become the seat's own side (``'my'``) and the other
one (``'foe'``), and a move becomes the clip the catalog has for it (``main/game.py``, ``send_beat``).
"""
import json

from data.moves import Moves

LOG, HP = 'log', 'hp'

# what ``Moves`` says of a move that is made on the Pokémon using it and on no other: the engine then makes
# the user its own target (``Utils.resolve_move``)
ON_ITSELF = ('self', 'allySide')

# steps the clients draw themselves (no clip of the project is played): a Pokémon coming out, going back,
# one fainting, a move the catalog has no clip for
SENDOUT, WITHDRAW, FAINT, HIT = 'fx:sendout', 'fx:withdraw', 'fx:faint', 'fx:hit'

# how long such a step takes, in seconds, and one whose clip the catalog has not
OWN_SECONDS = {SENDOUT: 0.6, WITHDRAW: 0.4, FAINT: 0.7, HIT: 0.5, None: 0.25}
AFTER_CLIP = 0.35            # the HP bar (350 ms) starts as the clip lands: a step takes that much longer
# how long the seat's play queue (``session/play.py``) waits past a beat's own length for the seat to say it was
# shown (``presented``): the message takes a moment to reach the page and its clock starts there, and a clip may
# come late -- without this the queue went on as the page finished, and the next beat cut the last of the one before
GRACE = 1.0
MOST_LINES = 3               # lines of no step are shown for a beat's latency each, up to this many

MOVE, SENDOUT_KIND, TEXT = 'move', 'sendout', 'text'      # a beat's kind: how it was opened

# what opens a beat, and of what kind: the beat is what was told since the last of these
OPENS = {'use': MOVE, 'mega': MOVE, 'zmove': MOVE, 'use_item': MOVE,
         'switch': SENDOUT_KIND, 'withdraw': SENDOUT_KIND, 'round': TEXT}

# the steps events start.  A step is played on the Pokémon the event tells of, except a move (on its user and
# the other side's Pokémon on the field, or on the user alone when the move is made on itself: ``on_itself``)
# and a Pokémon coming out (on the seat's pivot, once it is there).
STATUS_CLIPS = {'burned': 'common:burn', 'asleep': 'common:sleep', 'badly poisoned': 'common:toxic',
                'poisoned': 'common:poison', 'paralysed': 'common:paralysis', 'frozen': 'common:frozen'}
STAT_UP = {'+1': 'common:statup', '+2': 'common:statup', '+3': 'common:statup', '+6': 'common:statup'}
STAT_DOWN = {'-1': 'common:statdown', '-2': 'common:statdown', '-3': 'common:statdown'}
# what is told of a Pokémon as the battle goes (``{event: clip}``): HP regained and lost, what holds it,
# the kinds of protection, items.  An event that is not here starts no step: its line is told where it comes
CLIP_OF = {
    'heal': 'common:healthup', '+wish': 'common:healthup', '+blacksludge': 'common:healthup',
    '+raindish': 'common:healthup', '+icebody': 'common:healthup', '+dryskin': 'common:healthup',
    '+grassyterrain': 'common:healthup', 'leftovers': 'common:healthup', 'shellbell': 'common:healthup',
    '+healingwish': 'common:healingwish', '+lunardance': 'common:lunardance',
    '+psn': 'common:poison', '+brn': 'common:burn', '+leechseed': 'common:leechseed',
    '+partiallytrapped': 'common:bind', 'toxicorb': 'common:toxic', 'flameorb': 'common:burn',
    '+hail': 'common:healthdown', '+Sandstorm': 'common:healthdown', '-blacksludge': 'common:healthdown',
    '-dryskin': 'common:healthdown', 'solarpower': 'common:healthdown', '+nightmare': 'common:healthdown',
    '+confusion': 'common:healthdown', '+roughskin': 'common:healthdown', '+ironbarbs': 'common:healthdown',
    'rockyhelmet': 'common:healthdown', 'recoil': 'common:healthdown',
    'knockoff': 'common:useitem', 'trick': 'common:useitem', 'burn_item': 'common:useitem',
    '+protect': 'common:protect', 'zprotect': 'common:protect', '+craftyshield': 'common:craftyshield',
    '+quickguard': 'common:quickguard'}
# the weather and the terrain of the engine (``Env.weather``, ``Env.terrain``): what they open is played on
# the field as a whole, and stays on it while they last (web/fx.js Stage.field)
FIELD = {'sunnyday': 'common:sun', 'RainDance': 'common:rain', 'Sandstorm': 'common:sandstorm', 'hail': 'common:hail',
         'grassyterrain': 'common:grassyterrain', 'electricterrain': 'common:electricterrain',
         'mistyterrain': 'common:mistyterrain', 'psychicterrain': 'common:psychicterrain'}
# the events that open a step by their own name; the weather and the terrain (``FIELD``) are told of nobody
OTHERS = {'confusion': 'common:confusion', 'protect': 'common:protect',
          'sunnyday': 'common:sun', 'RainDance': 'common:rain', 'Sandstorm': 'common:sandstorm',
          'hail': 'common:hail', 'mega': 'common:megaevolution', 'zmove': 'common:zpower',
          'use_item': 'common:eatberry'}
OTHERS.update(FIELD)

# the lines of no Pokémon that are said of a hit ("A critical hit!", "It's super effective!")
HIT_TALK = {'ct', 'effect', 'neffect'}


def catalog(path):
    """What ``tools/anim_import.py`` wrote (``fx/index.json``): ``{'moves': {key: {'move': id, 'opp': id}},
    'clips': {id: {'n': frames, ...}}, ...}``; an empty one when the file is not there."""
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {'moves': {}, 'clips': {}}


def clip_of_move(clips, key, user, viewer):
    """The clip of the move ``key`` as seat ``viewer`` sees seat ``user`` play it: the ``OppMove`` one when
    the other side plays it and there is one (it is drawn for that side), the ``Move`` one otherwise; None
    when the catalog has none (the client shows a flash in the move's type)."""
    entry = clips.get('moves', {}).get(key)
    if not entry:
        return None
    if user != viewer and entry.get('opp'):
        return entry['opp']
    return entry.get('move')


def move_key(name):
    """The key of a move in ``data/moves.py``: its name in small letters without what is not a letter."""
    return ''.join(c for c in str(name).lower() if c.isalpha())


def on_itself(move):
    """Whether the move ``move`` (by its name) is made on the Pokémon using it and on no other (Slack Off,
    Swords Dance, Reflect): its clip is played on that Pokémon alone.  The clips are made for a game that
    then shows one sprite as the user and as the target; played on the other side's Pokémon too, the clip
    poses that one as well (it yawned when the other one used Slack Off)."""
    return Moves.get(move_key(move), {}).get('target') in ON_ITSELF


def mon(actor):
    """``(seat, place)`` of the Pokémon an event tells of, None when it tells of a seat or of nobody."""
    place = getattr(actor, 'pkm_id', None)
    return None if place is None else (actor.player.pid, place)


def seat(actor):
    """The seat an event tells of (a Pokémon's seat too), None when it tells of nobody."""
    if _is_mon(actor):
        return actor.player.pid
    return getattr(actor, 'pid', None)


def _is_mon(actor):
    return getattr(actor, 'pkm_id', None) is not None


class Director:
    """Keeps what the battle told until it is a beat.  ``clips`` is the catalog (``catalog()``), which says
    how long a clip takes; ``pivot_of(seat)`` which Pokémon of a seat is on the field (its place in the
    team).  ``feed`` is called with every event as the log takes it.  ``seconds`` is how long a client takes
    to play a beat; the seat's play queue waits that and ``grace`` (``GRACE``) for the seat to say it was
    shown."""

    grace = GRACE

    def __init__(self, clips=None, pivot_of=None, latency=0.2):
        self.clips = clips if clips is not None else {'moves': {}, 'clips': {}}
        self.pivot_of = pivot_of or (lambda seat: None)
        self.latency = latency
        self.beat = None              # the beat being kept
        self.step = None              # the step the events go to (None: the lines of no step)

    # ---- what the events make ------------------------------------------------------------------

    def feed(self, event, text):
        """One event (as ``BattleLog.add`` keeps it) and the line the log made of it.  The beat this event
        ended, when it did: the caller sends it.  The loss ends the beat it is told in."""
        name = event.get('event')
        ended = None
        joins = (name == 'use' and self._awaits_use()) or (name == 'switch' and self._awaits_switch(event.get('actor')))
        if name in OPENS and not joins:
            ended = self.flush()
            self.beat, self.step = {'kind': OPENS[name], 'parts': []}, None
        elif self.beat is None:
            self.beat = {'kind': TEXT, 'parts': []}
        step = self._step_of(event)
        if step is not None and not self._goes_on(step):
            self.beat['parts'].append(step)
            self.step = step
        elif self.step is not None and self.step['kind'] != MOVE and not (
                step is not None and self._goes_on(step)):
            self.step = None           # what follows a step that is no move is told after it
        self._tell(event, text)
        if name in ('lose', 'surrender'):
            ended = self.flush()
        return ended

    def flush(self):
        """The beat kept so far (None when there is none): it is sent as it was kept, and the seats that animate
        are shown the battle in beats from it on."""
        beat, self.beat, self.step = self.beat, None, None
        return beat

    def _awaits_use(self):
        """The beat was opened by "evolved" or "Z-Power" and the move was not told yet."""
        return bool(self.beat and self.beat['kind'] == MOVE and
                    not any(part.get('move') for part in self.beat['parts']))

    def _awaits_switch(self, actor):
        """The beat is one Pokémon of the seat going back: the one that comes out in its place is told in
        the same beat."""
        return bool(self.beat and self.beat['kind'] == SENDOUT_KIND and len(self.beat['parts']) == 1 and
                    self.beat['parts'][0]['kind'] == 'withdraw' and self.beat['parts'][0]['user'][0] == seat(actor))

    def _goes_on(self, step):
        """The step the event would start is the one being told of: it goes on (Leftovers heal, and the HP
        regained is told of a second later as a healing)."""
        return bool(self.step is not None and self.step['kind'] != MOVE and
                    self.step['clip'] == step['clip'] and self.step['user'] == step['user'])

    def _step_of(self, event):
        """The step an event starts, None when it starts none: what is played (``clip``; None for a move
        until the catalog says), on whom (``user``, and ``target`` for a move) and of what kind."""
        name, actor, val = event.get('event'), event.get('actor'), event.get('val')
        if name == 'use':
            user = mon(actor)
            if user is None:
                return None
            if on_itself(val):                     # made on the user itself: its target is no other Pokémon
                return self._make(None, MOVE, user, move=move_key(val), target=user)
            foe = 1 - user[0]
            return self._make(None, MOVE, user, move=move_key(val), target=(foe, self.pivot_of(foe)))
        if name in OTHERS:
            return self._make(OTHERS[name], 'other', mon(actor))
        if name == 'faint':
            return self._make(FAINT, 'faint', mon(actor))
        if name == 'switch':
            return self._make(SENDOUT, SENDOUT_KIND, (seat(actor), None))      # the place: the seat's pivot
        if name == 'withdraw':
            who = seat(actor)
            return self._make(WITHDRAW, 'withdraw', (who, self.pivot_of(who)))
        if name == 'status':
            return self._make(STATUS_CLIPS.get(val), 'other', mon(actor))
        if name in STAT_UP:
            return self._make(STAT_UP[name], 'other', mon(actor))
        if name in STAT_DOWN:
            return self._make(STAT_DOWN[name], 'other', mon(actor))
        if name in CLIP_OF:
            return self._make(CLIP_OF[name], 'other', mon(actor))
        return None

    def _make(self, clip, kind, who, move=None, target=None):
        return {'clip': clip, 'kind': kind, 'move': move, 'user': who, 'target': target,
                'start': [], 'hit': [], 'end': []}

    def _lines(self):
        """The part the lines of no step go to: the last part when that is one, else a new one."""
        if not self.beat['parts'] or 'lines' not in self.beat['parts'][-1]:
            self.beat['parts'].append({'lines': []})
        return self.beat['parts'][-1]['lines']

    def _tell(self, event, text):
        """The line of an event, with the HP it tells of, goes where it was told: to the step's start, its
        hit or its end, or to the lines of no step."""
        name, actor = event.get('event'), event.get('actor')
        items = [[LOG, text]]
        who = mon(actor)
        if name in ('lost', 'heal') and who and event.get('val'):
            items.append([HP, who[0], who[1], -event['val'] if name == 'lost' else event['val']])
        step = self.step
        if step is None:
            self._lines().extend(items)
        elif not (step['start'] or step['hit'] or step['end']):
            step['start'].extend(items)                    # the event that started the step
        elif step['kind'] == MOVE and not step['end']:
            if (who is not None and who == step['target']) or (who is None and name in HIT_TALK):
                step['hit'].extend(items)                  # said as the move lands
            elif who is not None and not step['hit']:
                step['start'].extend(items)                # said of the user before anything landed
            else:
                step['end'].extend(items)
        else:
            step['end'].extend(items)                      # told at the end of the step
        return items

    # ---- how long it takes ----------------------------------------------------------------------

    def seconds(self, beat):
        """How long a client takes to play ``beat``: what the seat's play queue waits for it to say it was shown."""
        total = 0.0
        for part in beat['parts']:
            if 'lines' in part:
                total += min(len(part['lines']), MOST_LINES) * self.latency
            else:
                total += self._clip_seconds(part) + AFTER_CLIP
        return max(total, self.latency)

    def _clip_seconds(self, part):
        clip = part['clip']
        if part['kind'] == MOVE:
            clip = clip_of_move(self.clips, part['move'], part['user'][0], part['user'][0]) if part['user'] else None
        if clip in self.clips.get('clips', {}):
            return self.clips['clips'][clip]['n'] / 20.0
        if part['kind'] == MOVE:
            return OWN_SECONDS[HIT]
        return OWN_SECONDS.get(clip, OWN_SECONDS[None])


def for_seat(beat, viewer, clips, pivot_of):
    """What seat ``viewer`` is sent for ``beat``: ``{'v', 'kind', 'parts'}``.  A seat is ``'my'`` or
    ``'foe'``, a move carries the clip the catalog has for it as that seat sees it (None when it has none),
    and a Pokémon that came out is the seat's pivot now."""
    def side(who):
        return None if who is None else ['my' if who[0] == viewer else 'foe', who[1]]

    def item(it):
        return [it[0], it[1]] if it[0] == LOG else [HP, 'my' if it[1] == viewer else 'foe', it[2], it[3]]

    parts = []
    for part in beat['parts']:
        if 'lines' in part:
            parts.append({'lines': [item(it) for it in part['lines']]})
            continue
        user = part['user']
        if user and user[1] is None:
            user = (user[0], pivot_of(user[0]))
        out = {'kind': part['kind'], 'clip': part['clip'], 'user': side(user), 'target': side(part['target'])}
        if part['move']:
            out['move'] = part['move']
            out['clip'] = clip_of_move(clips, part['move'], user[0] if user else viewer, viewer)
        for when in ('start', 'hit', 'end'):
            out[when] = [item(it) for it in part[when]]
        parts.append(out)
    return {'v': 1, 'kind': beat['kind'], 'parts': parts}


def text_of(beat):
    """The lines of a beat in the order they were told, as one text."""
    lines = []
    for part in beat['parts']:
        items = part['lines'] if 'lines' in part else part['start'] + part['hit'] + part['end']
        lines.extend(it[1] for it in items if it[0] == LOG)
    return '\n'.join(lines)
