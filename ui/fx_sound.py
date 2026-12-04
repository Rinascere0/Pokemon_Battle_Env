"""The sounds of the clips on the desktop window.

``QSoundEffect`` (QtMultimedia) plays them.  It reads WAV files only, in Qt 5, and has no pitch to play them
at: of the assets' 1,277 sounds the 145 ``.ogg`` ones and the one ``.mp3`` are silent here, and the pitch a
timing asks for is not followed (the page follows both: ``docs/WEB_CLIENT.md`` section 4).  Where
``QtMultimedia`` cannot be imported -- a machine without a sound system, as the one this was written on --
nothing is played and ``available`` says so: the "Sound" box is greyed, with why.
"""
try:
    from PyQt5.QtCore import QUrl
    from PyQt5.QtMultimedia import QSoundEffect
except Exception:                   # ImportError: libpulse-mainloop-glib.so.0 cannot be found, and the like
    QUrl, QSoundEffect = None, None

SOUNDS_KEPT = 64


class Sound(object):
    available = QSoundEffect is not None

    def __init__(self, store):
        self.store = store
        self.on = True               # the "Sound" box
        self._effects = {}           # file: QSoundEffect, or None when it cannot be played
        self._kept = []

    def play(self, file, volume=None, pitch=None):
        """The sound ``file`` of the catalog (``se/…``) at ``volume`` per cent (as the page: 0.6 of it)."""
        if not self.on or QSoundEffect is None or not file or not file.lower().endswith('.wav'):
            return
        if file not in self._effects:
            self._effects[file] = self._make(file)
            self._kept.append(file)
            while len(self._kept) > SOUNDS_KEPT:
                self._effects.pop(self._kept.pop(0), None)
        effect = self._effects[file]
        if effect is None:
            return
        try:
            effect.setVolume((100 if volume is None else volume) / 100 * 0.6)
            effect.play()
        except Exception:
            pass                     # no sound system to play it on: the window goes on without it

    def _make(self, file):
        path = self.store.sound_file(file)
        if path is None:
            return None
        try:
            effect = QSoundEffect()
            effect.setSource(QUrl.fromLocalFile(path))
            return effect
        except Exception:
            return None

    def forget(self):
        """Let go of the sounds that were made (another set of assets, a window that closes)."""
        self._effects, self._kept = {}, []
