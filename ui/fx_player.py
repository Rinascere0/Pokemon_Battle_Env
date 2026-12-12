"""What the desktop window (``main/client_ui.py``) hands a beat to, that the battle is animated (the page's
``Player`` in ``web/fx.js``).

While "Animation" is on, the window takes the events of the battle in beats (``main/beats.py``): what a message
carries is shown by the player, not by the window -- the lines of the log where in the beat they were told, the
HP bars as the damage lands, and on the stage (``ui/fx_stage.py``) what is seen -- and when a beat was shown the
client is told so (``Client.presented``): its play queue shows the window what came behind the beat
(``session/play.py``).  A replay saved with beats is played again the same way.

Three small icon buttons are here, at the right of the window's toolbar (until the redesign of 2026-12-12 at its
field's top right corner) -- Animation and Sound, a click switching each,
and Speed, a click taking the next of 1, 2 and 4 times (one, two or three triangles) -- and the settings are kept
from one
visit to the next, on unless they were switched off.  A window without animations to play (the assets have none;
online the server sends no beats) shows the buttons greyed, with why, and leaves the choice as it is: what the
user wants is kept apart from what the window can play, and nothing is written until the user changes something.  Switched off, the window is what it is without animations: the client asks for
the events one by one again, and a beat being played is shown to its end at once.

The times are asked of a ``clock`` (milliseconds, as ``time.monotonic`` gives them) and the cues are fired by one
timer of the window every ``TICK``; the tests of this give a clock of their own.
"""
import heapq
import os
import time

from PyQt5.QtCore import QSettings, Qt, QTimer
from PyQt5.QtGui import QTextCursor

from data.moves import Moves
from lib.const import Color

from main import beats
from ui import fx_plan as plan
from ui import fx_sound
from ui import fx_stage
from ui import fx_store
from ui.battle_widgets import BUTTON, TOOLBAR, icon_button, set_icon, HP_INSET

SETTING = ('Pokemon_Battle_Env', 'animation')
TICK = 10                          # ms: how often the player looks whether a cue is due


def monotonic_ms():
    return time.monotonic() * 1000


def type_colour(move):
    """The colour of the type of the move ``move`` (its key in ``data/moves.py``) as (r, g, b), None when it has
    none here."""
    info = Moves.get(beats.move_key(move)) if move else None
    rgb = Color.get(str(info.get('type', '')).lower()) if info else None
    return tuple(int(c) for c in rgb.split(',')) if rgb else None


class Player(object):
    def __init__(self, ui, assets_root, settings=None, clock=None, store=None, sound=None):
        self.ui = ui
        self.store = store if store is not None else fx_store.Store(assets_root)
        self.sound = sound if sound is not None else fx_sound.Sound(self.store)
        self.clock = clock or monotonic_ms
        self.settings = settings if settings is not None else QSettings(*SETTING)
        self.on = False               # the animations as this window plays them: what is wanted and can be run here
        self.wanted = True            # the "Animation" box: whether the user wants them (what the settings keep)
        self.sound_on = True          # the "Sound" box
        self.usable = False           # the assets carry animations, and this is a battle against the computer
        self.armed = None             # what the client was last told (watch)
        self.stage = None             # made when the animations are first switched on
        self.playing = None           # the beat being played
        self.token = None             # which beat the cues that are due belong to
        self.speed = 1                # how fast the battle is played (the "Speed" button: 1, 2 or 4)
        self.last = None              # the last state of a battle the window was set to (the weather, the terrain)
        self._due = []                # the cues not fired yet: (when, order, beat, cue)
        self._order = 0
        self.anim_box = self.sound_box = self.speed_box = None
        self.timer = QTimer(ui)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.setInterval(TICK)
        self.timer.timeout.connect(self._tick)

    # ---- the icon buttons and their settings --------------------------------------------------------

    # where the three icon buttons stand: a row at the right of the window's toolbar, before the figure of the
    # menu (ui/battle_widgets.py TOOLBAR; the page's web/client.css .fx-toggles).  Until the redesign of
    # 2026-12-12 they stood at the field's top right corner, over its picture.
    TOGGLE = BUTTON                      # the side of one (28); its icon is 2 less (the border)
    TOGGLE_Y = (TOOLBAR[3] - BUTTON) // 2

    @staticmethod
    def toggles_at(width):
        """The left edges of the three in a toolbar ``width`` wide: 3 apart (the page's .fx-toggles), the last 6
        before the figure of the menu (a button's side, 14 from the toolbar's right edge: client_ui.init_ui)."""
        figure = width - 14 - BUTTON
        return [figure - 6 - BUTTON - (2 - i) * (BUTTON + 3) for i in range(3)]

    def bind(self):
        """The three icon buttons in the toolbar (Animation, Sound, Speed), as the settings left them."""
        ui = self.ui
        has = self.store.has()
        self.usable = has and not ui.online
        self.anim_box = icon_button('FxAnimation', 'sparkle', ui.toolbar, side=self.TOGGLE)
        self.anim_box.setCheckable(True)
        self.sound_box = icon_button('FxSound', 'sound', ui.toolbar, side=self.TOGGLE)
        self.sound_box.setCheckable(True)
        self.speed_box = icon_button('FxSpeed', 'speed1', ui.toolbar, side=self.TOGGLE)
        for box, x in zip((self.anim_box, self.sound_box, self.speed_box), self.toggles_at(ui.toolbar.width())):
            box.move(x, self.TOGGLE_Y)
        for widget in (self.anim_box, self.sound_box, self.speed_box):
            widget.setVisible(has)
        self.anim_box.toggled.connect(self.set)
        self.sound_box.toggled.connect(self.set_sound)
        self.speed_box.clicked.connect(self.cycle_speed)
        self.sound_on = self.settings.value('sound', True, type=bool)
        speed = self.settings.value('speed', 1, type=int)
        self.speed = speed if speed in plan.SPEEDS else 1
        self.wanted = self.settings.value('on', True, type=bool)       # as they were left: nothing is written again
        self._apply()                                                   # until the user changes something

    def _save(self):
        try:
            self.settings.setValue('on', self.wanted)
            self.settings.setValue('sound', self.sound_on)
            self.settings.setValue('speed', self.speed)
        except Exception:
            pass                                   # kept for this visit only

    def _tips(self):
        online = self.ui.online
        self.anim_box.setToolTip('Play the battle as it happens: every move, a Pokémon coming out or fainting.' if self.usable else
                                 'The animations are not played online: the game server sends the battle event by event.' if online else
                                 'The assets carry no animations (resource/assets/fx).')
        self.sound_box.setToolTip('The sounds that go with the animations.' if self.sound.available else
                                  'The sounds cannot be played on this machine (QtMultimedia is not available).')

    def _show(self):
        live = self.usable and self.on
        for box, checked, enabled in ((self.anim_box, self.on, self.usable),
                                      (self.sound_box, self.on and self.sound_on, live and self.sound.available)):
            box.blockSignals(True)
            box.setChecked(checked)
            box.setEnabled(enabled)
            box.blockSignals(False)
        set_icon(self.speed_box, 'speed%d' % self.speed)
        self.speed_box.setEnabled(live)
        self.speed_box.setToolTip('Speed %d×. Click for %d×. How fast the battle is played with its animations.'
                                  % (self.speed, self.next_speed()))

    def next_speed(self):
        """What a click on the Speed button plays the battle at."""
        return plan.SPEEDS[(plan.SPEEDS.index(self.speed) + 1) % len(plan.SPEEDS)]

    def cycle_speed(self, checked=False):
        """The Speed button was clicked: the next of the speeds (1, 2, 4, then 1 again)."""
        self.set_speed(self.next_speed())

    # ---- on, off, sound, speed -------------------------------------------------------------------------

    def set(self, on):
        """The Animation button: whether the user wants the battle animated.  What is wanted is kept apart from what
        is done with it here -- a window where the animations cannot run (online; the assets have none) shows the
        button greyed and leaves the choice as it is for a window where they can.  (The choice used to be stored as
        off by such a window, and the battles against the computer began without animations.)"""
        on = bool(on)
        if on == self.wanted:
            return
        self.wanted = on
        self._apply()
        self._save()

    def _apply(self):
        """The animations as what is wanted and what this window can play allow.  Off, the window is what it is
        without them: the client is told to take the events one by one again, and a beat being played is shown to
        its end at once."""
        on = self.wanted and self.usable
        if on != self.on:
            self.interrupt()
            self.on = on
            if on:
                if self.stage is None:
                    self._make_stage()
                self.stage.speed = self.speed
                self.stage.set_on(True)
                for side in ('my', 'foe'):
                    self.sprite(side, self._file_of(side))
                    self._drawn(side, self.stage.sides[side].sprite is not None)
                self.ui._fx_layout()
                if self.last is not None:
                    self._field(self.last)         # a battle on the go: the weather and the terrain it has
            elif self.stage is not None:
                self.stage.set_on(False)
                for side in ('my', 'foe'):
                    self._drawn(side, False)
                self.ui._fx_layout()
            if self.ui._battle_started and not self.ui._battle_over:
                self.arm()                          # a battle on the server, now
        self.sound.on = self.on and self.sound_on
        self._tips()
        self._show()
        self.plates()

    def plates(self):
        """Where the plates of the two Pokémon on the field stand: right over each of them while the battle is
        animated -- ``fx_plan.plate_tops`` of the top the stage found for it, in the window's coordinates --,
        and what a side has is kept where the window put it while its sprite is not read yet (or with the
        animations off, or a side that shows nothing).  (The page's Player._plates.)"""
        ui, stage = self.ui, self.stage
        for name in ('my', 'foe'):
            top = stage.sides[name].top if self.on and stage is not None else None
            if top is None:
                continue
            tops = plan.plate_tops(top)
            for group, i in (('Badges', 0), ('Caption', 1), ('MaxHP', 2), ('HP', 2), ('Pct', 2)):
                label = getattr(ui, name + 'Pivot' + group, None)
                if label is not None:               # a window without its plates (the stand-in of the tests) is not asked
                    # the HP bar stands 2 within its track (HP_INSET: the redesign of 2026-12-12), as it does while
                    # the animations are off and as the page's does (client.css .hp-bar)
                    label.move(label.x(), plan.js_round(stage.y() + tops[i]) + (HP_INSET if group == 'HP' else 0))

    def set_sound(self, on):
        """The Sound button: whether the sounds that go with the animations are played."""
        self.sound_on = bool(on)
        self.sound.on = self.on and self.sound_on
        self._save()
        self._show()

    def set_speed(self, speed):
        """How fast the battle is played (1, 2 or 4): the beat being played goes on as it began, the next ones
        faster.  The button is told to show the new speed."""
        self.speed = speed if speed in plan.SPEEDS else 1
        if self.stage is not None:
            self.stage.speed = self.speed
        self._save()
        self._show()

    def _make_stage(self):
        ui = self.ui
        stage = self.stage = fx_stage.Stage(ui.field, self.store, self.sound, self.clock)   # in the field's box
        stage.setGeometry(plan.FIELD_AT[0], plan.FIELD_AT[1], plan.FIELD_W, plan.FIELD_H)   # over the backdrop's box
        stage.fitted = self.plates
        stage.drawn = self._drawn
        stage.tips = {'my': ui.myPivot.toolTip, 'foe': ui.foePivot.toolTip}
        stage.set_backdrop(ui.bg.pixmap())
        stage.layout(plan.ZONES['on'])
        siblings = [child for child in ui.field.children() if hasattr(child, 'stackUnder')]
        above = siblings.index(ui.bg) + 1                         # over the backdrop, under all the rest
        if above < len(siblings):
            stage.stackUnder(siblings[above])

    def _file_of(self, side):
        """The sprite of one side as the window shows it: the file of its movie, '' for none."""
        movie = (self.ui.myPivot if side == 'my' else self.ui.foePivot).movie()
        name = os.path.basename((movie.fileName() if movie is not None else '') or '')
        return '' if name in ('', 'none.gif') else name

    def sprite(self, side, file):
        """The window shows another sprite on a side (``Client_UI.change_movie``): ``file`` under ``pkm/``, the
        player's own from ``back/``."""
        if self.stage is not None:
            self.stage.sprite(side, (('back/' if side == 'my' else '') + file) if file else '')

    def _drawn(self, side, yes):
        """The stage draws the Pokémon of ``side`` (its own label is not shown, and its movie does not run), or the
        window's label shows it again."""
        label = self.ui.myPivot if side == 'my' else self.ui.foePivot
        drawn = bool(self.on and yes)
        label.setVisible(not drawn)
        movie = label.movie()
        if movie is not None and movie.state() != movie.NotRunning:
            movie.setPaused(drawn)

    # ---- the battle ---------------------------------------------------------------------------------------

    def arm(self):
        """Tells the client, before a battle starts or while one is on, whether the window animates (it holds for
        the battles that follow)."""
        if self.ui.replay_only or self.armed == self.on:
            return
        self.armed = self.on
        self.ui.client.watch(self.on)

    def _field(self, state):
        """The window was set to a state of the battle: what stays on the field is the weather and the terrain it
        tells of (the state of a beat is that of its end, so they change as the beat is shown)."""
        env = (state or {}).get('env') or {}
        self.last = state or None
        if self.on and self.stage is not None:
            weather, terrain = env.get('weather') or {}, env.get('terrain') or {}
            self.stage.field(weather.get('name'), terrain.get('name'))

    def takes(self, msg):
        """A message of the battle (``Client_UI.add_log``).  True when it is a beat to animate: the window shows
        nothing of it itself -- the player shows its lines, updates the field as its HP changes, and tells the
        battle when it is done.  A message that is not a beat ends the beat being played first."""
        if not self.on or not msg or not msg.get('beat'):
            self.interrupt()
            if msg and self.on:
                self._field(msg.get('state'))       # a question, or animations off: the weather as it is
            return False
        self._take(msg['beat'], msg.get('state'), lambda: self.ui.client.presented())
        return True

    def replay(self, snap, done):
        """One snapshot of a replay: True when its beat is played (``done`` is called then); a replay saved without
        beats is shown as it always was, its weather and terrain on the field as they come."""
        if not self.on or not snap.get('beat'):
            self._field(snap.get('state'))
            return False
        self._take(snap['beat'], snap.get('state'), done, True)
        return True

    def interrupt(self, stay=False):
        """The beat being played is over now: what it had not shown yet is shown at once (its lines; the field is
        set to the state the battle had at its end), and the battle is not told of it.  The beat of a replay is gone
        on with (the window shows the next snapshot), so that nothing leaves a replay standing still: a message of
        the battle that comes while it is shown, the Animation button switched off.  Not so with ``stay``: the replay
        is being stopped, or another beat takes the place of this one."""
        playing = self.playing
        if playing is None:
            return
        self.playing, self.token = None, None
        self._cancel(playing)
        for cue in list(playing['rest']):
            cue['fn'](True)
        if self.stage is not None:
            self.stage.stop()
        self.ui.update(playing['state'], None)
        self._field(playing['state'])
        if playing.get('replay') and not stay:
            playing['done']()

    def reset(self):
        """Another battle (``Client_UI.flush_ui``): nothing is played, nothing stays on the field."""
        self.interrupt(True)
        self._field(None)

    def _take(self, beat, state, done, replay=False):
        self.interrupt(True)
        self.token = token = object()
        playing = self.playing = {'state': state, 'rest': [], 'token': token}
        if replay:
            playing['replay'] = True
            playing['done'] = done         # what shows the next snapshot of the replay (Client_UI._replay_after)
        self._plan(playing, beat, state, done)

    def _say(self, texts):
        # the window's log follows the lines itself, or waits for its reader (Client_UI._append_battle_log_line)
        for text in texts:
            self.ui._append_battle_log_line(text)

    def _later(self, playing, t, fn):
        """``fn(skip)`` when the beat is ``t`` milliseconds old (``skip`` when the beat is ended from outside: the
        lines are shown, the field is not set to a state in between)."""
        cue = {'fn': fn, 'when': self.clock() + t}
        playing['rest'].append(cue)
        self._order += 1
        heapq.heappush(self._due, (cue['when'], self._order, playing, cue))

    def _tick(self):
        now = self.clock()
        while self._due and self._due[0][0] <= now:
            _, _, playing, cue = heapq.heappop(self._due)
            if playing is self.playing and cue in playing['rest']:
                playing['rest'].remove(cue)
                cue['fn'](False)
        if not self._due:
            self.timer.stop()

    def _arm(self):
        if not self.timer.isActive():
            self.timer.start()

    def _cancel(self, playing):
        """The cues of a beat that is over are not fired."""
        self._due = [due for due in self._due if due[2] is not playing]

    def _plan(self, playing, beat, state, done):
        """The beat along its plan: a cue for each line of its time, one for its end; the clips of its steps are
        read before the first, that nothing is loaded while one is on."""
        clips = self.store.index.get('clips') or {}
        laid = plan.plan(beat, clips, self.speed)
        unapplied, faints = [], []
        for step in laid['steps']:
            part = step['part']
            if part.get('clip') and not str(part['clip']).startswith('fx:'):
                self.store.clip(part['clip'])
            for when in ('start', 'hit', 'end'):
                unapplied.extend(item for item in part.get(when) or [] if item[0] != 'log')    # the HP not shown yet, in order
            if part.get('kind') == 'faint' and part.get('user'):
                faints.append(part['user'])
        for cue in laid['cues']:
            self._later(playing, cue['t'], lambda skip, cue=cue: self._cue(playing, beat, cue, state, unapplied, faints, skip))
        self._later(playing, laid['length'], lambda skip: self._over(playing, done, skip))
        self._arm()

    def _cue(self, playing, beat, cue, state, unapplied, faints, skip):
        """One cue: its lines go into the log; the HP it tells of is taken off the field (the state of the beat is
        that of its end: what was not shown yet is put back); a step starts."""
        part = beat['parts'][cue['part']]
        texts, changed = [], False
        for item in cue['items']:
            if item[0] == 'log':
                texts.append(item[1])
            elif item in unapplied:
                unapplied.remove(item)
                changed = True
        self._say(texts)
        if skip:
            return
        if cue['phase'] == 'start':
            if part.get('kind') == 'sendout':                   # the one that came out
                shown = plan.state_at(state, unapplied, faints)
                self.ui.update(shown, None)
                self._field(shown)
            self._step(part)
        if changed:
            shown = plan.state_at(state, unapplied, faints)
            self.ui.update(shown, None)
            self._field(shown)
        if cue['phase'] == 'hit' and part.get('kind') == 'move':
            self._struck(cue, part)

    def _struck(self, cue, part):
        """A move lands: by the HP it is told to take (a fifth of the Pokémon's at least shakes the field, half of
        it or more has the camera go in), and the Pokémon struck shows in the move's colour."""
        if self.stage is None:
            return
        lost, name = 0.0, None
        for item in cue['items']:
            if item[0] == 'hp' and item[3] < 0:
                lost += -item[3]
                name = item[1]
        if not name or plan.power_of(lost) <= 0:
            return
        self.stage.struck(plan.power_of(lost), name, type_colour(part.get('move')))

    def _step(self, part):
        """A step of the beat starts: its clip (loaded once; a move whose clip cannot be had is drawn as one
        without) or what the window draws itself.  A step the battle tells of nobody (the weather) has no Pokémon
        to be drawn on: its clip is played on the field as a whole, and nothing of it is drawn."""
        if self.stage is None:
            return
        clips = self.store.index.get('clips') or {}
        id_ = part.get('clip')
        user = part['user'][0] if part.get('user') else None
        target = part['target'][0] if part.get('target') else None
        own = colour = None
        if isinstance(id_, str) and id_.startswith('fx:'):
            if not user:
                return
            own = id_
        elif not id_ or id_ not in clips:
            if not user:                                        # what the window draws itself is drawn on a Pokémon
                return
            if part.get('kind') == 'move':                      # a damaging move: a lunge and an impact in its type's colour
                colour = type_colour(part.get('move'))
                info = Moves.get(beats.move_key(part.get('move')))
                own = 'glow' if info is not None and info.get('category') == 'Status' else plan.HIT
            else:
                own = 'glow'                                    # a step with no clip in the assets
        if own:
            self.stage.play({'own': own, 'user': user, 'target': target, 'same': target is None or target == user,
                             'length': plan.seconds(part, clips) * 1000, 'color': colour})
            return
        clip = self.store.clip(id_)
        if clip is None:
            self._step(dict(part, clip=None))
            return
        self.stage.play({'clip': clip, 'user': user, 'target': target, 'same': target is None or target == user,
                         'length': clip.n * plan.FRAME})

    def _over(self, playing, done, skip):
        """The beat was shown to its end: the stage as it rests, and the battle (or the replay) goes on."""
        if skip:
            return
        if self.playing is playing:
            self.playing, self.token = None, None
        if self.stage is not None:
            self.stage.stop()
        if done is not None:
            done()

