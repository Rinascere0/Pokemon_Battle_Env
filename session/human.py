"""The seat of a person and the mailbox through which it talks to the session.

The session drives a game on one thread (``session/session.py``).  A person's seat has no thread of its own there:
what the person's client is (a window, a page) writes to the mailbox from its thread -- an answer, a wish to give the
battle up, a cancel -- and the session reads it on its own, in the order it arrived.

An answer counts for the request it names and for nothing else.  A person's client hands the number of the ask it is
answering in with the click (``Person.asked`` when the seat is told), so a late answer (to the ask before), a second
answer to one ask, and a click while the seat is asked for nothing are neither taken nor kept for the next ask.  The
window of the threaded game (until batch 4e of the refactor deleted it) kept an action set before the ask for
the next ask (former PENDING_ISSUES 95); the battles on this machine hand their answers in here since
batch 4c of the refactor, and a server's clients since batch 4g: the online protocol, version 2 (``net/protocol.py``),
carries the number of the ask in its ``request`` frames and its ``answer`` frames name it back.  Until then a server's
seats were ``Unnumbered``, which kept what came early or twice for the next ask.

Since batch 4j the engine does not wait for a seat to be shown the battle: an ask is queued behind what the seat
was told before it (``session/play.py``).  An answer counts from the moment the seat was *shown* the ask
(``Mailbox.shown``), not from the moment the session asked -- a seat that is shown its battle as it comes, and a
computer's seat, are taken as shown with the ask (``Mailbox.asking``).
"""
import collections
import threading

ANSWER, GIVE_UP, CANCEL = 'answer', 'give_up', 'cancel'


class Mailbox(object):
    """What the seats' side hands the session, in the order it arrives, and which request each seat is asked.

    Any thread writes (``answer``, ``give_up``, ``cancel``, ``shown``); the session's thread alone reads the rest.
    What arrives is ``(ANSWER, seat, action)``, ``(GIVE_UP, seat)`` or ``(CANCEL,)``; ``take`` hands it over oldest
    first, each entry once.
    """

    def __init__(self):
        self._condition = threading.Condition()
        self._arrived = collections.deque()     # what came and was not taken yet, oldest first
        self._asked = {}                        # seat -> the number of the request it is asked now
        self._shown = set()                     # the seats that were shown the request they are asked now
        self._answered = set()                  # the seats that answered the request they are asked now
        self._cancelled = False

    # ---------------------------------------------------------------- the seats' side: any thread
    def answer(self, seat, request_id, action):
        """Seat ``seat`` hands ``action`` in as its answer to the request number ``request_id``.  True when it is taken:
        the request the seat is asked now is that one, the seat was shown it, and this is the seat's first answer to
        it.  Anything else is neither taken nor kept: a late answer, a second one, one for a seat that is asked for
        nothing, one that comes before the seat was shown the ask."""
        with self._condition:
            if (self._cancelled or seat not in self._asked or seat not in self._shown or seat in self._answered
                    or self._asked[seat] != request_id):
                return False
            self._answered.add(seat)
            self._arrived.append((ANSWER, seat, action))
            self._condition.notify_all()
            return True

    def give_up(self, seat):
        """Seat ``seat`` gives the battle up: the session sees to it where it looks next.  False once cancelled."""
        with self._condition:
            if self._cancelled:
                return False
            self._arrived.append((GIVE_UP, seat))
            self._condition.notify_all()
            return True

    def cancel(self):
        """The session is to stop: whatever it waits for ends.  True when this call did it, False when it was cancelled
        already."""
        with self._condition:
            if self._cancelled:
                return False
            self._cancelled = True
            self._arrived.append((CANCEL,))
            self._condition.notify_all()
            return True

    # ---------------------------------------------------------------- the session's thread
    def asking(self, request, shown=None):
        """The seats of ``request`` are asked from now: their answers to it count, until it is answered or set aside.
        ``shown`` names the seats that were shown the ask with it (a computer's; a seat that is told its messages, not
        played them); the other asked seats count from the moment they are shown it (``shown``, called by whoever
        plays the seat's messages to it).  Without ``shown`` every asked seat is."""
        with self._condition:
            for seat in request.seats:
                self._asked[seat] = request.id
            self._answered.difference_update(request.seats)
            if shown is None:
                self._shown.update(request.seats)
            else:
                self._shown.difference_update(request.seats)
                self._shown.update(seat for seat in shown if seat in request.seats)

    def shown(self, seat):
        """Seat ``seat`` was shown the request it is asked now: its answer to it counts from here.  Nothing comes of
        it for a seat that is asked for nothing (the End of the battle is told like an ask, and ends one)."""
        with self._condition:
            if seat in self._asked:
                self._shown.add(seat)

    def set_aside(self, request):
        """``request`` is over (answered, or the game ended while it was waited for): nothing counts for it any more --
        an answer to it that arrived and was not looked at is dropped with it."""
        with self._condition:
            for seat in request.seats:
                if self._asked.get(seat) == request.id:
                    del self._asked[seat]
            self._answered.difference_update(request.seats)
            self._shown.difference_update(request.seats)
            self._arrived = collections.deque(entry for entry in self._arrived
                                              if not (entry[0] == ANSWER and entry[1] in request.seats))

    def take(self):
        """What arrived since the last take, oldest first; it is the session's from then on."""
        with self._condition:
            taken, self._arrived = list(self._arrived), collections.deque()
            return taken

    def wait(self, timeout=None):
        """Wait until something arrives (``take`` takes it).  True then, or when the session is cancelled; False when
        ``timeout`` ran out first."""
        with self._condition:
            if not self._arrived and not self._cancelled:
                self._condition.wait(timeout)
            return bool(self._arrived) or self._cancelled

    def current(self, seat):
        """The number of the request seat ``seat`` is asked now and was shown; None while it is asked for nothing or
        was not shown the ask yet (``shown``)."""
        with self._condition:
            return self._asked.get(seat) if seat in self._shown else None

    def answered(self, seat):
        """Whether seat ``seat`` answered the request it is asked now; False while it is asked for nothing."""
        with self._condition:
            return seat in self._answered


class Person(object):
    """A person's seat among a session's ``agents``.  Its answers come in through the session (``answer``, ``give_up``),
    from the thread of its client: the session asks nobody's thread.  The session binds it to its seat when it is made;
    one ``Person`` sits at one seat of one session."""

    def __init__(self):
        self.seat = None
        self._session = None

    @property
    def asked(self):
        """The number of the request this seat is asked now and was shown; None while it is asked for nothing and
        until the ask was played to it (``Mailbox.current``).  A client keeps it
        from the moment the seat is shown the ask and hands it back with its answer (``Session.request_of``)."""
        return self._session.request_of(self.seat)

    def answer(self, action):
        """Hand ``action`` in for the request the seat is asked now: True when it was taken (that request's first answer
        of the seat), False when the seat is asked for nothing, was not shown the ask yet, or answered already."""
        return self._session.submit(self.seat, self.asked, action)

    def give_up(self):
        """Give the battle up (``Session.surrender``)."""
        return self._session.surrender(self.seat)

    def _bind(self, session, seat):
        if self._session is not None:
            raise RuntimeError('a Person sits at one seat of one session')
        self._session, self.seat = session, seat

    def __repr__(self):
        return 'Person(seat %r)' % (self.seat,)
