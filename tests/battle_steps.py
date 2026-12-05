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

A round of the engine's own ``Game``, for the tests of the engine
---------------------------------------------------------------
``round_of(game, actions)`` plays one round of a ``Game`` the way ``Game.mainloop`` would (through
``TurnFlow``: a request at a time) and answers on the spot what the flow asks inside the round.

    n = len(g.log.log_text)
    round_of(g, [_move_action(g.players[0], 'Volt Switch'), _move_action(g.players[1], 'Calm Mind')])
    lines = [line.strip() for line in g.log.log_text[n:] if line.strip()]           # what the round told
"""
import collections

from engine.turn import IN_TURN, TurnFlow
from lib.const import ActionType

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


def _first_living(player):
    """The place of the first Pokemon of ``player`` that is alive and not the one on the field; None when
    the active one is all the side has left."""
    return next((i for i, living in enumerate(player.alive) if living and i != player.pivot), None)


def round_of(game, actions, serve=None, send_in=None):
    """One round of ``game``, the engine's ``Game`` of a battle at rest between two of its rounds
    (``Game.mainloop`` not running), played as the flow plays a round.

    ``actions`` is the action of each seat, seat 0 first, as a seat hands it in (a Z move is converted
    by the flow).  A round is what the flow makes of them: the turn, every switch the engine forces
    inside it, the end of the turn (``Env.step``, ``finish_turn``: the flow's own, not written again
    here) and what comes in for what fainted.  The test answers on the spot what the flow asks:
    ``serve(player)`` is the place in the team of the Pokemon that comes in for a switch inside the
    turn (None: nobody switches); ``send_in(player)`` the place of the one that comes in for a
    fainted Pokemon.  Without the functions the first Pokemon alive on the bench comes in; None from
    ``serve`` is a switch declined (a side whose active Pokemon is all it has left is never asked).
    The round over, the flow stops and asks for nothing (``stop_between_rounds``): the next round is
    the next call's.

    Returns the flow: ``done`` says whether a side lost; its ``players`` and ``env`` are the game's own.
    """
    players = list(game.players)
    flow = TurnFlow(game, game.env, players)
    flow.stop_between_rounds = True
    flow.resume()
    flow.submit(dict(zip((player.pid for player in players), actions)))
    for _ in asking(flow):
        request = flow.pending
        answer = serve if request.kind == IN_TURN else send_in
        answers = {}
        for pid in request.seats:
            player = flow.players[pid]
            place = _first_living(player) if answer is None else answer(player)
            if place is not None:
                answers[pid] = {'type': ActionType.Switch, 'item': place}
        if answers:
            flow.submit(answers, request.id)
        else:
            flow.served()                  # nobody switches: a switch inside the turn, declined
    return flow
