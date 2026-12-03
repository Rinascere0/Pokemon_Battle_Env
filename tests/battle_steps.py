"""The battle loops of the tests end on their own.

A test that plays a battle to its end used to read ``while not env.done``.  Under a battle that never
ends -- a flow that keeps a request pending however it is answered, a defect in the engine -- such a loop
turns until the runner's time limit, and every test after it in the module is never run.

``for _ in requests(env):`` steps a ``BattleEnv`` while its battle goes on, and ``for _ in asking(flow):``
answers the requests of a ``TurnFlow`` while it waits for one.  When the battle is still going after
``LIMIT`` requests, the loop fails the test and says what the battle was doing.  The bound is about six
times the longest battle measured (311 requests: the 300 rounds that are the environment's limit, and the
replacements after faints; ``tests/test_battle_steps.py`` keeps a battle of that kind under the bound).
Reaching the bound is a failure, never the end of a loop that then passes.

    for _ in requests(env):                                   # was: while not env.done:
        env.step({pid: env.random_action(pid, rng) for pid in env.to_act})

A loop that steps several battles in turn takes the count from the generator by hand: ``next(step)``
fails the same way once that battle went on too long (``IsolationTests`` in ``tests/test_rl_env.py``).

What the bound cannot end: a battle that turns inside the environment's own loop (``BattleEnv._go_on``
while the battle neither waits for a request, nor is over, nor opens its next round).  The step never
returns then, and no loop of a test is reached: that is pending issue 113.
"""
import collections

LIMIT = 2000
TAIL = 200             # requests of the trace the failure speaks of
EVENTS = 50            # events of the last step the failure names


def requests(env, limit=LIMIT):
    """Yields once for each request of the battle of ``env`` (a ``BattleEnv``) while it goes on."""
    return _while(lambda: not env.done, lambda: getattr(getattr(env, 'game', None), 'Round', None),
                  lambda used, since: _say(env, used, since), limit)


def asking(flow, limit=LIMIT):
    """Yields once for each request ``flow`` (a ``TurnFlow``) waits for."""
    return _while(lambda: flow.pending is not None, lambda: getattr(getattr(flow, 'game', None), 'Round', None),
                  lambda used, since: _say_flow(flow, used, since), limit)


def _while(goes_on, where, say, limit):
    """The loop behind both: ``limit`` yields at most while ``goes_on()``, then the failure ``say`` writes.

    ``where()`` is where the battle is (its round); ``say`` hears for how many requests it has been there.
    """
    used = since = 0
    place = where()
    while goes_on():
        if used == limit:
            raise AssertionError(say(used, used - since))
        yield used
        used += 1
        if where() != place:
            place, since = where(), used


def _round(number, for_):
    return 'round %s, where it has been for the last %d requests' % (number, for_)


def _pending(kind, seats):
    return 'a %s request to seats %s is pending' % (kind, tuple(seats))


def _say(env, used, since):
    trace = env.trace[-TAIL:]
    kinds = collections.Counter(kind for kind, _ in trace)
    told = collections.Counter('%s' % (event[1],) for event in env.events[-EVENTS:] if len(event) > 1)
    return 'the battle is not over after %d requests: round %s of at most %s, where it has been for the last %d requests; %s; ' \
           'the last %d requests were %s; the last step told %d events%s' % (
               used, env.game.Round, getattr(env, 'max_rounds', '?'), since, _pending(env.kind, env.to_act), len(trace),
               ', '.join('%s %d' % (kind, n) for kind, n in kinds.items()) or 'none', len(env.events),
               ' (%s)' % ', '.join('%s %d' % item for item in told.items()) if told else '')


def _say_flow(flow, used, since):
    return 'the battle still waits after %d requests: %s; %s' % (
        used, _round(getattr(getattr(flow, 'game', None), 'Round', None), since),
        _pending(flow.pending.kind, flow.pending.seats))
