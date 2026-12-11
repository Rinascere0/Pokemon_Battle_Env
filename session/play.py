"""The play queue of a seat: what the game tells the seat of a battle, kept as it was told and shown one by one at
the seat's pace (stage 4 of the refactor, batch 4j).

Until batch 4j the thread of the engine waited for the seats: ``BattleLog.add`` slept between the lines, and with a
seat that animated the battle it waited until the seat had shown a beat.  The pace is the seat's own now.  The
engine's thread tells the seat each message as the game makes it (``Game.send_log``, ``send_beat``, ``update``) and
goes on: the session plays a step in one go.  What the seat is told goes into its ``PlayQueue`` as it comes -- a
copy of the message as it was at that moment, for the engine goes on and changes the state -- and the queue shows it
at the seat's pace:

* a line, the state as it was told with it: shown, and the next one ``latency`` later (0.2 s, as the pauses were);
* a beat (``main/beats.py``): shown, and the next one when the seat says it was shown (``shown``), or after the
  beat's own length and a moment more (the director's ``grace``) -- as long as the battle waited for it;
* an ask: shown in its turn, so the seat's input opens only when what came before it was shown -- and then the
  queue is free: what the seat is told next (its answer's step) is shown as it comes.  An ask is the last thing a
  seat is told until it answers -- unless the game was given up, aborted or ended while the ask waited in the
  queue.  So when something is queued behind an ask, the two are shown together: the window's buttons light and
  lock in one event, and nobody is asked for an answer to a battle that is over.

The queue holds at most ``limit`` entries.  A step brings a seat a dozen messages at most (the records of
``tests/equivalence_ui_samples.json``: 12 lines, or 4 beats); past the limit, what waits is shown together -- every
line, in its order, the animations skipped -- and an ask is never dropped: nothing that a seat is told is lost.

The queue does not wait anywhere itself: where and when its entries are shown is the host's.  ``show(snapshots)``
shows them where the seat is shown things (the thread of a window; the thread that writes to a page), and
``later(seconds, run)`` calls ``run()`` there after ``seconds``.  A window with an event loop gives it the timer of
its own (``main/client.py``); where none runs, ``Ticker`` is a thread that calls what is due (``main/web_server.py``).
Any thread may ``put``; what was asked of ``later`` runs once, on the host's thread.

    queue = PlayQueue(show, later)                     # one for a seat
    queue.put(copy.deepcopy(message), beat=seconds, asked=bool(message.get('action_required')))
    queue.shown()                                      # the seat has shown the beat it was given

"""
import collections
import threading
import time
import traceback

LATENCY = 0.2          # seconds: how long a line is on show before the next comes (a game's ``BattleLog.latency``)
GRACE = 1.0            # seconds past a beat's own length that a seat may take to say it was shown (``main/beats.GRACE``)
LIMIT = 64             # entries a queue holds at most (beyond it what waits is shown together: ``put``)


class PlayQueue(object):
    """What the game told a seat, in the order it was told, shown at the seat's pace.

    ``show(snapshots)``: the seat shows them, one after the other, as one thing (a list: more than one where entries
    were shown together).  ``later(seconds, run)``: ``run()`` is called after ``seconds``, on the thread that shows.
    Both are the host's; the queue asks for one ``later`` at a time and runs only the last it asked for.
    """

    def __init__(self, show, later, latency=LATENCY, limit=LIMIT, grace=GRACE):
        self._show, self._later = show, later
        self.latency, self.limit, self.grace = latency, limit, grace
        self._lock = threading.Lock()
        self._held = collections.deque()      # the entries not shown yet, oldest first: [snapshots, beat, asked, pace]
        self._current = None                   # the entry shown last; nothing is shown before its time is over
        self._token = 0                        # of what was asked of ``later`` last: what was asked for before it is not run
        self._pending = False                  # something was asked of ``later`` and has not run yet
        self._beats = True                     # a beat is waited for until the seat says it was shown (``beats``)
        self._closed = False

    # ---- the game's side: any thread ---------------------------------------------------------------------

    def put(self, snapshot, beat=None, asked=False, pace=None):
        """The game told the seat ``snapshot`` -- a copy of the message as it was at that moment, made by the host
        (the state holds lists of the engine's own, which the engine goes on to change).  ``beat``: how long the seat
        takes to show it, in seconds, when it is a beat (the next one waits for ``shown`` up to that and the grace).
        ``asked``: the message asks the seat something (it stands on its own: it is never shown together with others,
        and what comes behind it is shown with it).  ``pace``: seconds before the next entry is shown, ``None`` for
        the queue's latency.  False when the queue is closed: nothing more is shown of it."""
        with self._lock:
            if self._closed:
                return False
            self._held.append([[snapshot], beat, asked, pace])
            if len(self._held) > self.limit:
                self._together()
            run = self._due()
        if run is not None:
            self._later(0, run)
        return True

    def _together(self):
        """(The lock is held.)  The queue is over its limit: the most that wait in a row without an ask among them
        are made one entry -- their lines in their order, no animation waited for, the pace of the last.  An ask is
        left on its own; where nothing can be put together (asks one behind the other) the queue stays over the
        limit, for nothing a seat is told is dropped."""
        held, best, start = list(self._held), (0, 0), None
        for at, entry in enumerate(held):
            if entry[2]:
                start = None
                continue
            if start is None:
                start = at
            if at - start + 1 >= best[0]:
                best = (at - start + 1, start)
        count, start = best
        if count < 2:
            return
        together = [[snapshot for entry in held[start:start + count] for snapshot in entry[0]], None, False,
                    held[start + count - 1][3]]
        self._held = collections.deque(held[:start] + [together] + held[start + count:])

    def _due(self):
        """(The lock is held.)  The queue has nothing on show and something held: the first entry is to be shown.
        What is to run on the host's thread through ``later``, or None when an entry is on show or on its way."""
        if self._current is not None or self._pending or not self._held or self._closed:
            return None
        return self._asked()

    def _asked(self):
        """(The lock is held.)  ``_run`` is to be called on the host's thread; what was asked for before is not run.
        What is returned carries the token of this ask (``token``): a clock of a test's skips what is no longer asked for."""
        self._pending = True
        self._token += 1
        token = self._token

        def run():
            self._run(token)
        run.token = token
        return run

    # ---- the seat's side: the host's thread ---------------------------------------------------------------

    def _run(self, token):
        """What was asked of ``later``: the entry on show is done with (its time is over, or it was a beat the seat
        said it showed), and the next one is shown.  A line or a beat keeps the queue for its time, and then this is
        asked for again; an ask with nothing behind it does not -- nothing follows an ask but the seat's answer, and
        what is told then is shown as it comes."""
        with self._lock:
            if token != self._token or self._closed:
                return                         # asked for before the queue was drained, cleared or closed
            self._pending, self._current = False, None
            if not self._held:
                return
            entry = self._held.popleft()
            self._current = entry
            if entry[1] is not None and self._beats:
                seconds = entry[1] + self.grace         # the seat says it showed it (``shown``) before that, or not
            elif entry[2]:
                seconds = 0 if self._held else None      # an ask: the game went on to its end, or it waits for an answer
            else:
                seconds = self.latency if entry[3] is None else entry[3]
            run = self._asked() if seconds is not None else None
        try:
            self._show(entry[0])
        finally:
            if run is not None:
                self._later(seconds, run)
            else:
                with self._lock:
                    free = self._current is entry       # not drained, cleared or closed while it was shown
                    if free:
                        self._current = None
                        run = self._due()
                if run is not None:
                    self._later(0, run)

    def shown(self):
        """The seat has shown the beat it was given (``Client.presented`` when the window's player is done with it):
        what is queued behind it is shown at once.  Nothing comes of it for an entry that is not waited for."""
        with self._lock:
            if self._current is None or self._current[1] is None or not self._beats:
                return
            self._pending, self._current = False, None
            run = self._due()
        if run is not None:
            self._later(0, run)

    def beats(self, on):
        """The seat animates the battle from now on, or does not: a beat on show is not waited for any more (the
        window cut it short when its animations were switched off, and will not say it showed it)."""
        with self._lock:
            self._beats = bool(on)
            if self._beats or self._current is None or self._current[1] is None:
                return
            self._pending, self._current = False, None
            run = self._due()
        if run is not None:
            self._later(0, run)

    def drain(self):
        """What is held is shown now, as one thing, and the entry on show is done with: a beat is not waited for.
        When the game is given up, aborted or cancelled (``Session._wind_up``): the rest of the step is shown at
        once, then how the game ended.  Nothing is left out."""
        with self._lock:
            if self._closed or not self._held:
                return
            held = list(self._held)
            self._held = collections.deque([[[snapshot for entry in held for snapshot in entry[0]], None, False,
                                              held[-1][3]]])
            self._token += 1
            self._pending, self._current = False, None
            run = self._due()
        if run is not None:
            self._later(0, run)

    def clear(self):
        """Another battle (the window's ``flush_ui``): nothing of the one before is shown.  The queue takes entries
        again."""
        with self._lock:
            self._token += 1
            self._pending, self._current = False, None
            self._held.clear()

    def close(self):
        """Nobody shows this seat's battle any more (the window closed, the page went away): nothing more is shown
        and nothing more is taken."""
        with self._lock:
            self._closed = True
            self._token += 1
            self._pending, self._current = False, None
            self._held.clear()

    # ---- what a test or a host may ask --------------------------------------------------------------------

    @property
    def waiting(self):
        """How many entries are held, not shown yet (entries shown together count as one)."""
        with self._lock:
            return len(self._held)

    @property
    def on_show(self):
        """The snapshots of the entry on show (a list), None when none is."""
        with self._lock:
            return None if self._current is None else list(self._current[0])

    @property
    def closed(self):
        return self._closed

    @property
    def token(self):
        """Of what was asked of ``later`` last: a function asked for with another was asked for before the queue
        moved on (``shown``, ``drain``, ``beats``, ``clear``, ``close``) and is not run when its time comes."""
        with self._lock:
            return self._token


class Ticker(object):
    """``later`` for a play queue where no event loop of a window runs: a thread of its own that calls what is due.
    It is started by the first thing asked for and ends with ``close``; what is asked for after that is dropped.  A
    thread of the session's may ask while the thread is showing an entry: one lock is not held over the other.
    """

    def __init__(self, name='play-queue'):
        self._name = name
        self._condition = threading.Condition()
        self._jobs = []                        # (when, order, run): what was asked for and not called yet
        self._order = 0
        self._thread = None
        self._closed = False

    def later(self, seconds, run):
        """``run()`` after ``seconds``, on the thread of the ticker."""
        with self._condition:
            if self._closed:
                return
            self._order += 1
            self._jobs.append((time.monotonic() + seconds, self._order, run))
            if self._thread is None:
                self._thread = threading.Thread(target=self._loop, name=self._name, daemon=True)
                self._thread.start()
            self._condition.notify_all()

    def _loop(self):
        while True:
            with self._condition:
                while not self._closed and not self._jobs:
                    self._condition.wait()
                if self._closed:
                    return
                left = min(job[0] for job in self._jobs) - time.monotonic()
                if left > 0:
                    self._condition.wait(left)
                    continue
                now = time.monotonic()
                due = sorted(job for job in self._jobs if job[0] <= now)
                for job in due:
                    self._jobs.remove(job)
            for _, _, run in due:
                try:
                    run()
                except Exception:              # said, and the thread goes on: a seat is not left standing still
                    traceback.print_exc()

    def close(self, timeout=2.0):
        """Nothing more is called; the thread ends.  Waited for unless it is the one that closes."""
        with self._condition:
            self._closed = True
            self._jobs = []
            thread = self._thread
            self._condition.notify_all()
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout)

    @property
    def alive(self):
        thread = self._thread
        return thread is not None and thread.is_alive()
