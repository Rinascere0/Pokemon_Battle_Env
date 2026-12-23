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

What the battle is at each cue
------------------------------
The state a beat is sent with is that of its end: by then the engine has played the whole beat.  A window that
animates cannot show it as the first line comes (the Pokémon would be hurt, evolved and gone before anything was
told of it), so with each cue the window is told what the battle was *then*: a seat that animates has the
director answer for the battle as it stands whenever an event is told (``standing``, ``Game.standing``), and the
director keeps, for each cue, the standing taken as the event after the cue's last one was told -- everything the
lines shown up to that cue have done is in it, and nothing the lines after it tell of (``beat['cues']``, one
entry per cue of ``ui/fx_plan.plan``; None at the end of the beat, where the state sent is right).  Three things
in the engine are told the other way round from what they do, and are set right where they are met:

- damage that does not knock out, and healing, are done *before* their line is told: the HP that line tells of is
  put back until its cue (``Director._as_told``);
- a Pokémon is renamed, and its stats and types changed, *after* "evolved" is told: nothing to do, the standing of
  the next event has it, and the cue of "evolved" is shown with it;
- the Pokémon that comes in for one going back is on the field, and has taken its entry damage, *before* "sent
  out" is told: the cue of "come back!" is as the battle stands as that is told -- the one going back is still
  there (``Director.feed``).

What a seat is sent is made by ``for_seat``: the standing of each cue as what was other in it than in the state
of the beat's end (``changes``), so that a beat says it in a few lines; the page's server and the desktop's
player make the states of it again (``ui/fx_plan.cue_states``).  A Pokémon that fainted keeps its place until its
fainting is over (there too).  Until 2026-12-13 a beat said nothing of this (``v`` 1): the HP a cue told of was
taken off the end's state, and everything else -- a Mega Evolution, a status, a transformation -- was shown with
whatever cue next set the window.  Old beats, in replays recorded before, are still played that way.

Nothing here changes a game: the director asks which Pokémon of a seat is on the field to know who a step is
played on, and -- through ``standing``, from the thread of the battle as an event is told, as ``send_log`` asks
for the event -- what each seat is told of the battle; and nothing else.  The engine is not told of beats; the
other drivers (the arena, the training environment) never make a director.

What a seat is sent is made by ``for_seat``: the seats become the seat's own side (``'my'``) and the other
one (``'foe'``), and a move becomes the clip the catalog has for it (``session/game.py``, ``send_beat``).
"""
import json

from data.moves import Moves

LOG, HP = 'log', 'hp'

# how near -- as a share of the maximum HP -- the HP of a Pokemon must have moved between two standings for the
# HP a line tells of to be that move: a line tells of it in per cent with one decimal, and a state tells the
# other side of HP with two decimals and its own side exactly
HP_MOVE = (0.00075, 0.0055)      # in the state of the Pokemon's own seat, in that of the other seat
# what tells of a Pokemon's HP: the event's name, and whether it takes (the HP went down) or gives back
HP_TOLD = {'lost': True, 'heal': False}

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
         'desolateland': 'common:sun', 'primordialsea': 'common:rain',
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


# ---- what the battle is at a moment -------------------------------------------------------------------------

def detached(state):
    """A state as ``Game.get_state`` answers it, sharing nothing that moves with the engine: the types of a Pokemon
    and the two masks are the engine's own lists (``engine/observe.py``) and would change under a state that is
    kept until its cue.  The state is the caller's, made for this: it is changed in place."""
    for team in ('my_team', 'foe_team'):
        for pkm in ((state or {}).get(team) or {}).get('pkms') or []:
            if type(pkm.get('type')) is list:
                pkm['type'] = list(pkm['type'])
    masks = ((state or {}).get('my_team') or {}).get('masks') or {}
    for key in ('move', 'z'):
        if type(masks.get(key)) is list:
            masks[key] = list(masks[key])
    return state


def mon_in(state, viewer, who):
    """The Pokemon ``who`` (``(seat, place)``) in the state seat ``viewer`` is told: its own side is ``my_team``
    there and the other side's ``foe_team``.  None where the state has no such Pokemon."""
    team = (state or {}).get('my_team' if who[0] == viewer else 'foe_team') or {}
    pkms = team.get('pkms') or []
    return pkms[who[1]] if 0 <= who[1] < len(pkms) else None


def with_hp(state, viewer, who, hp):
    """``state`` with the Pokemon ``who`` at the HP it has in ``hp`` (a Pokemon of a state: its ``hp_perc``, and its
    ``hp`` where it tells of it).  Nothing of the state given is touched: what is on the way to the Pokemon is
    copied, the rest is shared with it."""
    key = 'my_team' if who[0] == viewer else 'foe_team'
    team, pkm = dict(state[key]), dict(mon_in(state, viewer, who))
    for name in ('hp_perc', 'hp'):
        if name in pkm or name in hp:
            pkm[name] = hp[name]
    team['pkms'] = list(team['pkms'])
    team['pkms'][who[1]] = pkm
    out = dict(state)
    out[key] = team
    return out


def changes(end, state, path=()):
    """What was other in ``state`` than in ``end`` -- two states of one seat, ``end`` the later --: a list of
    ``[path, value]`` (the value ``state`` had where ``path`` leads: keys of dictionaries and indexes of lists)
    and of ``[path, None, True]`` (nothing there in ``state``: a key ``end`` has and it had not).  Lists of
    another length are told whole.  The values are ``state``'s own, to be read and not to be changed."""
    out = []
    if isinstance(end, dict) and isinstance(state, dict):
        for key, value in end.items():
            if key not in state:
                out.append([list(path + (key,)), None, True])
            else:
                out.extend(changes(value, state[key], path + (key,)))
        out.extend([list(path + (key,)), value] for key, value in state.items() if key not in end)
    elif isinstance(end, list) and isinstance(state, list) and len(end) == len(state):
        for i, (a, b) in enumerate(zip(end, state)):
            out.extend(changes(a, b, path + (i,)))
    elif type(end) is not type(state) or end != state:
        out.append([list(path), state])
    return out


class Director:
    """Keeps what the battle told until it is a beat.  ``clips`` is the catalog (``catalog()``), which says
    how long a clip takes; ``pivot_of(seat)`` which Pokémon of a seat is on the field (its place in the
    team).  ``feed`` is called with every event as the log takes it.  ``seconds`` is how long a client takes
    to play a beat; the seat's play queue waits that and ``grace`` (``GRACE``) for the seat to say it was
    shown.

    ``standing()`` answers what the battle is for each seat as it is now (``Game.standing``), and is asked
    as each event comes: with it each cue of a beat says what the battle was then (see the module); without
    it a beat says nothing of that, as before 2026-12-13."""

    grace = GRACE

    def __init__(self, clips=None, pivot_of=None, latency=0.2, standing=None):
        self.clips = clips if clips is not None else {'moves': {}, 'clips': {}}
        self.pivot_of = pivot_of or (lambda seat: None)
        self.latency = latency
        self.standing = standing      # what the battle is for each seat now (a state a seat), or None
        self.beat = None              # the beat being kept
        self.step = None              # the step the events go to (None: the lines of no step)
        self._cue = None              # the cue the event told last belongs to (None: none yet in this beat)
        self._final = -1              # every cue up to this one is as it is to be set
        self._at = 0                  # the cue the step being told opens with
        self._was = None              # what the battle was as the event before was told

    # ---- what the events make ------------------------------------------------------------------

    def feed(self, event, text):
        """One event (as ``BattleLog.add`` keeps it) and the line the log made of it.  The beat this event
        ended, when it did: the caller sends it.  The loss ends the beat it is told in."""
        standing = self.standing() if self.standing is not None else None      # as this event is told
        name = event.get('event')
        ended = None
        joins = (name == 'use' and self._awaits_use()) or (name == 'switch' and self._awaits_switch(event.get('actor')))
        if name in OPENS and not joins:
            if self.beat is not None:
                self._settle(standing, None, len(self.beat['cues']))     # its last cues: as the battle stands now
            ended = self.flush()
            self.beat, self.step = {'kind': OPENS[name], 'parts': [], 'cues': []}, None
        elif self.beat is None:
            self.beat = {'kind': TEXT, 'parts': [], 'cues': []}
            self.step, self._cue, self._final = None, None, -1
        step = self._step_of(event)
        if step is not None and not self._goes_on(step):
            self.beat['parts'].append(step)
            self._at = len(self.beat['cues'])
            self.beat['cues'].extend([None] * 3)          # its start, its hit and its end
            self.step = step
        elif self.step is not None and self.step['kind'] != MOVE and not (
                step is not None and self._goes_on(step)):
            self.step = None           # what follows a step that is no move is told after it
        at = self._tell(event, text)
        if name == 'mega' and standing is not None:
            # A Mega Evolution is told of before the Pokemon is the other form (engine/mon.py mega_evolve), and the
            # form is shown once the clip of the evolution is over, not as the clip begins (the user's word of
            # 2026-12-22): the cues of its step up to its end are as the battle stands as this event is told.  The
            # end cue is settled as the next event comes, or as the beat ends, and is the other form then.
            self.beat['cues'][at], self.beat['cues'][at + 1] = standing, standing
            self._final = at + 1
        if self._cue is not None and at != self._cue:
            self._settle(standing, event, at)             # the cue before: as the battle stands as this event is told
        if name == 'withdraw' and standing is not None:   # told to go back: the one going back is still on the field
            self.beat['cues'][at], self._final = standing, at
        self._cue, self._was = at, standing
        if name in ('lose', 'surrender'):
            ended = self.flush()
        return ended

    def flush(self):
        """The beat kept so far (None when there is none): it is sent as it was kept, and the seats that animate
        are shown the battle in beats from it on.  Its last cues, not settled as yet, are the end of the beat."""
        beat, self.beat, self.step = self.beat, None, None
        self._cue, self._final = None, -1
        return beat

    def _settle(self, standing, event, upto):
        """The cues from the one the event told last belongs to, up to ``upto`` - 1, are as the battle stands in
        ``standing`` -- taken as ``event``, the one told after them, came to the director (None: as a beat is
        opened, and there is nothing of HP to put back).  Cues already final are left."""
        told = self._as_told(standing, event)
        for at in range(max(self._final + 1, self._cue), upto):
            self.beat['cues'][at] = told

    def _as_told(self, standing, event):
        """``standing`` -- the battle as ``event`` is told -- as the cues before it are set.  Damage that does not
        knock out and healing are done before their line is told (``engine/mon.py``: ``damage``, ``heal``): the HP
        that ``event``'s line tells of is not shown before its cue, so the HP the Pokemon had as the event before
        was told is put back -- where that is what moved: the HP moved by what the line tells of.  (A blow that
        knocks out is told first and done after: its HP is in the standing, as its cue is to show it.)"""
        was = self._was
        if standing is None or event is None or was is None or len(was) != len(standing):
            return standing                        # nothing is told of HP as a beat is opened
        name, val = event.get('event'), event.get('val')
        who = mon(event.get('actor')) if name in HP_TOLD and val else None
        if who is None:
            return standing
        out = list(standing)
        for viewer, (now, before) in enumerate(zip(standing, was)):
            pkm, had = mon_in(now, viewer, who), mon_in(before, viewer, who)
            if pkm is None or had is None or 'hp_perc' not in pkm or 'hp_perc' not in had:
                continue
            moved = had['hp_perc'] - pkm['hp_perc'] if HP_TOLD[name] else pkm['hp_perc'] - had['hp_perc']
            if abs(moved - val / 100) < HP_MOVE[who[0] != viewer]:    # told with two decimals in the other seat's state
                out[viewer] = with_hp(now, viewer, who, had)
        return tuple(out) if isinstance(standing, tuple) else out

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
        hit or its end, or to the lines of no step.  Said: the cue the event's line is shown in (each line of
        no step is a cue of its own, as is each thing told of with it: ``ui/fx_plan.plan``)."""
        name, actor = event.get('event'), event.get('actor')
        items = [[LOG, text]]
        who = mon(actor)
        if name in ('lost', 'heal') and who and event.get('val'):
            items.append([HP, who[0], who[1], -event['val'] if name == 'lost' else event['val']])
        step = self.step
        if step is None:
            at = len(self.beat['cues'])
            self._lines().extend(items)
            self.beat['cues'].extend([None] * len(items))
        elif not (step['start'] or step['hit'] or step['end']):
            step['start'].extend(items)                    # the event that started the step
            at = self._at
        elif step['kind'] == MOVE and not step['end']:
            if (who is not None and who == step['target']) or (who is None and name in HIT_TALK):
                step['hit'].extend(items)                  # said as the move lands
                at = self._at + 1
            elif who is not None and not step['hit']:
                step['start'].extend(items)                # said of the user before anything landed
                at = self._at
            else:
                step['end'].extend(items)
                at = self._at + 2
        else:
            step['end'].extend(items)                      # told at the end of the step
            at = self._at + 2
        return at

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


def for_seat(beat, viewer, clips, pivot_of, end=None):
    """What seat ``viewer`` is sent for ``beat``: ``{'v', 'kind', 'parts'}``.  A seat is ``'my'`` or
    ``'foe'``, a move carries the clip the catalog has for it as that seat sees it (None when it has none),
    and a Pokémon that came out is the seat's pivot now.

    ``end`` is the state the beat is sent with (that of its end).  Where the director was told what the battle
    was at each cue (see the module) and ``'cues'`` with it: one entry for each cue of ``ui/fx_plan.plan``,
    saying what was other then than in ``end`` (``changes``), None where nothing was -- and ``v`` is 2.  A beat
    that says nothing of it is sent as ``v`` 1, without ``'cues'``."""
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
    sent = {'v': 1, 'kind': beat['kind'], 'parts': parts}
    told = beat.get('cues') or []
    if end is not None and any(t is not None for t in told) and all(t is None or viewer < len(t) for t in told):
        sent['v'], sent['cues'] = 2, [
            None if t is None else (changes(end, t[viewer]) or None) for t in told]
    return sent


def text_of(beat):
    """The lines of a beat in the order they were told, as one text."""
    lines = []
    for part in beat['parts']:
        items = part['lines'] if 'lines' in part else part['start'] + part['hit'] + part['end']
        lines.extend(it[1] for it in items if it[0] == LOG)
    return '\n'.join(lines)
