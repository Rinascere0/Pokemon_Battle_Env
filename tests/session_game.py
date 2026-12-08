"""One game as the real one is played, with the session driving it: what ``tools/equivalence.play_threaded`` is for the
threaded game.

The seats are the tool's scripted ones (``tools.equivalence._ScriptedPlayer``): to the session each is a person's seat
-- it is told by its signal, as ``UI_Player`` is -- and what its client does (answering what the record has, giving
up) is done from a thread of its own through the session (``submit``, ``surrender``), as a client's thread would.  The
order in which the answers arrive is the record's: a seat waits until the other seat handed in as many answers as the
record has before its own ask (``wait``, ``arrived``, as in the threaded game).

``shell`` makes the game the tests play on: a ``Game(mode='online')`` (no players of its own, no thread) with two
scripted seats.  ``play_sessioned`` plays games by the points of records, as ``play_threaded`` does.
"""
import contextlib
import os
import threading
import time

import tools.equivalence as E

ASKS = (1, 2, 4)                  # Signal.Move, Signal.Switch, Signal.Switch_in_turn: a client is asked for something
LIMIT = 300                       # seconds the games of one call may take


def quiet(fn, *args, **kwargs):
    """The engine prints a lot; keep it out of the test output."""
    with open(os.devnull, 'w') as sink, contextlib.redirect_stdout(sink):
        return fn(*args, **kwargs)


def scripted(text, seed=1):
    """A maker of a scripted seat that will play the team sheet ``text`` (``game_of``)."""
    return lambda sink: E._scripted_class()([], [], text, seed, sink)


def game_of(makers, server=None):
    """``(game, players, sink)``: a ``Game(mode='online')`` (no players of its own, no thread started) whose two
    seats are made by ``makers`` -- each is called with the server the game tells its result to -- and that server
    (``_MessageSink``: every message a seat is sent is kept there too, when the session's subscribers pass it on;
    ``server`` gives one of a kind of its own)."""
    from main.game import Game
    game = Game(game_id=0, mode='online')
    game.game_nums = 1
    game.log.latency = 0
    game.players.clear()
    sink = E._MessageSink() if server is None else server
    game.set_server(sink)
    players = []
    for pid, make in enumerate(makers):
        player = make(sink)
        player.set_game(game, pid, game.env, game.log)
        game.players.append(player)
        players.append(player)
    return game, players, sink


def shell(texts, seed=1, seat=None, server=None):
    """``(game, players, sink)``: a game whose two seats are scripted ones (``_ScriptedPlayer``, or ``seat``, a
    subclass) that will play the team sheets ``texts``: with an empty script, a person's seat to the session."""
    return game_of([lambda sink, text=text: (E._scripted_class() if seat is None else seat)([], [], text, seed, sink)
                    for text in texts], server)


def animated(game):
    """``game`` as a window that switched the animations on has it (``play_threaded(animate=True)``): its log keeps a
    director, and the battle is not kept waiting for a beat to be shown."""
    from main import beats
    clips = beats.catalog(os.path.join(E.ROOT, 'resource', 'assets', 'fx', 'index.json'))
    if not clips.get('clips'):
        raise E.RecordError('the assets hold no animations (resource/assets/fx/index.json): a battle cannot be '
                            'recorded as a seat that animates it takes it (git submodule update --init resource/assets)')
    game.watch(clips)
    game.log._wait = lambda beats, seconds: None
    return game


def _final(outcome, events, fault):
    """How the session's game ended, in the shape of the tool's ``final`` (``play_threaded``)."""
    if outcome is None:                                 # the session did not come to this game: a client failed
        return {'events': events, 'outcome': 'not played', 'winner': None, 'rounds': None, 'aborted_by': None,
                'illegal': 0, 'error': str(fault[1]) if fault else None, 'error_type': type(fault[1]).__name__ if fault
                else None, 'frames': None, 'crashed_pid': fault[0] if fault else None, 'at': None}
    final = {'events': events, 'outcome': 'decided', 'winner': outcome.winner, 'rounds': outcome.rounds,
             'aborted_by': None, 'illegal': 0, 'error': None, 'error_type': None, 'frames': None,
             'crashed_pid': None, 'at': None}
    if fault is not None:
        pid, exc = fault
        final.update(outcome='aborted', error=str(exc), error_type=type(exc).__name__, crashed_pid=pid)
        final['aborted_by'] = pid
    elif outcome.kind == 'crash':
        final['outcome'] = 'crash'
        final['error'], final['error_type'], final['frames'] = E._error_parts(outcome.error)
    elif outcome.kind == 'aborted':
        final.update(outcome='aborted', aborted_by=outcome.by, crashed_pid=outcome.by)
    elif outcome.kind == 'cancelled':
        final.update(outcome='no-loser', winner=None)
    elif outcome.winner is None:
        final['outcome'] = 'no-loser'
    return final


def play_sessioned(games, animate=False, server=None):
    """``games``: ``[(recorded, job), ...]``, played one after the other on the same seats by one session -- the
    threaded game plays one of them a time (``tools/equivalence.play_threaded``).  Each ``recorded`` is a game
    recorded with the ``env`` driver or the points of one the threaded game played (``script`` and ``wait`` are made
    from its points by ``_script_of``; a third item ``script`` replaces what is made), and ``job`` its teams and its
    seed: the engine's generator is seeded with it, so that this is the same battle with the same random stream.

    Returns ``{'points', 'trees', 'others', 'final', 'streams', 'messages', 'ended'}`` of the last game as
    ``play_threaded`` does, and ``'games'``: that of every game; ``'outcomes'``: the session's, ``'win_loss'``: its
    record.

    With ``animate`` the seats are clients that animate the battle (what ``play_threaded(animate=True)`` is).
    ``server`` is what the game tells its result to (``game_of``).
    """
    from ai.neural.env import engine_action
    from session import Person, Session
    script, wait, deals, counts = [[], []], [[], []], [], []
    for game in games:
        recorded, job = game[0], game[1]
        own = E._script_of(recorded)
        if len(game) > 2:
            own = (game[2], own[1])
        before = [len(script[1]), len(script[0])]        # the other seat's answers before this game
        for pid in (0, 1):
            script[pid].extend(own[0][pid])
            wait[pid].extend(number + before[pid] for number in own[1][pid])
        deals.append((list(job['teams']), job['seed']))
        counts.append([len(own[0][0]), len(own[0][1])])
    first = [[0], [0]]                                  # seat -> the number of its asks before each game
    for count in counts:
        for pid in (0, 1):
            first[pid].append(first[pid][-1] + count[pid])

    class Seat(E._scripted_class()):
        """The tool's scripted seat; its team is that of the game being dealt."""

        dealt = 0

        dealt = 0

        def set_team(self):
            teams, seed = deals[min(self.dealt, len(deals) - 1)]
            self.text, self.seed = teams[self.pid], seed
            self.dealt += 1
            E._scripted_class().set_team(self)

    game, players, sink = shell(deals[0][0], seat=Seat, server=server)
    for pid in (0, 1):
        player = players[pid]
        player.script, player.wait = list(script[pid]), list(wait[pid])
    if animate:
        animated(game)
    session = Session(game, [Person(), Person()], games=len(games))
    tap = E.EventTap(game.log, lambda raw, log=game.log: log.log_text[-1] if log.log_text else None)
    tap.install()
    recs = [E._GamePoints(game, tap) for _ in games]
    for player in players:
        player.rec = recs[0]
    finals = [None] * (len(games) - 1) + [[]]
    arrived = [0, 0]
    for player in players:
        player.arrived = arrived

    gate = threading.Condition()                        # what a seat was told and its client did not look at yet
    told = [None, None]
    done = [False]

    def hear(pid, msg):
        sink.take(pid, msg)
        if msg.get('action_required') in ASKS:
            with gate:
                told[pid] = (msg['action_required'], session.request_of(pid))
                gate.notify_all()

    def flush(before):
        """The events told since the last point: those of the end of the game before, for its ``final``."""
        if before and finals[before - 1] is None:
            finals[before - 1] = tap.take()

    def client(pid):
        """The seat's client: what ``_ScriptedPlayer.mainloop`` and ``_answer`` do, through the session."""
        seat, other = players[pid], 1 - pid
        try:
            while True:
                with gate:
                    while told[pid] is None and not done[0]:
                        gate.wait()
                    if told[pid] is None:
                        return
                    sign, request_id = told[pid]
                    told[pid] = None
                deadline = time.time() + 30
                while arrived[other] < seat.wait[seat.asks]:
                    if done[0]:
                        return                         # the battle is over meanwhile (the other side gave up)
                    if time.time() > deadline:
                        raise E._Fault('asked for a %s before seat %d handed in what the record has before it'
                                       % (kind, other))
                    time.sleep(0.0005)
                number = next(i for i in range(len(games)) if first[pid][i] <= seat.asks < first[pid][i + 1])
                # a seat's first ask of a game is for the lead (``game.Round`` is not zeroed between the games of one
                # session, as between those of ``Game.mainloop``: it does not say which ask this is)
                kind = ('turn' if sign == 1 else 'in_turn' if sign == 4
                        else 'lead' if seat.asks == first[pid][number] else 'switch')
                rec = recs[number]
                with gate:                             # one point at a time: the events told since belong to the first
                    flush(number)
                    i = rec.visit(pid, kind)
                try:
                    if seat.asks >= len(seat.script):
                        raise E._Fault('asked for a %s, and the script of the seat is at its end' % kind)
                    want, aid = seat.script[seat.asks]
                    if want != kind:
                        raise E._Fault('asked for a %s, the script of the seat has a %s here' % (kind, want))
                    seat.asks += 1
                    if aid == E.SURRENDER:
                        rec.points[i]['action'] = E.SURRENDER
                        sink.note(pid, 'forfeit')       # the forfeit button: the client asks, and hands nothing in
                        if not session.surrender(pid):
                            raise E._Fault('asked to give up, and the session would not take it')
                    elif aid is None:
                        raise E._Fault('the script has the seat hand in nothing: a person cannot')
                    else:
                        rec.points[i]['action'] = aid
                        sink.handed(pid, aid)           # what its client wrote: the move by its number
                        if not _is_taken(seat, kind, aid):
                            raise E._Fault('the engine does not take action %d here' % aid)
                        if not session.submit(pid, request_id, engine_action(aid)):
                            raise E._Fault('the answer was not taken for the request the seat was asked')
                        arrived[pid] += 1
                finally:
                    rec.seal(i)
        except Exception as exc:                        # the game is told it is over; the point of it is kept
            seat.fault = exc
            session.cancel()

    for pid in (0, 1):
        session.subscribe(lambda msg, pid=pid: hear(pid, msg), seat=pid)
    threads = [threading.Thread(target=client, args=(pid,), name='seat %d' % pid) for pid in (0, 1)]
    for thread in threads:
        thread.daemon = True
        thread.start()
    with open(os.devnull, 'w') as sink_file, contextlib.redirect_stdout(sink_file):
        session.start()
        if not session.join(LIMIT):
            session.cancel()
            raise E.RecordError('the session did not end within %d s' % LIMIT)
    with gate:
        done[0] = True
        gate.notify_all()
    for thread in threads:
        thread.join(30)
    finals[-1] = tap.take()
    faults = [(player.pid, player.fault) for player in players if player.fault is not None]
    played = []
    for number, rec in enumerate(recs):
        outcome = session.outcomes[number] if number < len(session.outcomes) else None
        played.append({'points': rec.points, 'trees': rec.trees, 'others': rec.others,
                       'final': _final(outcome, finals[number], faults[0] if faults else None)})
    last = dict(played[-1])
    last.update(streams=sink.streams, messages=sink.messages, ended=sink.ended, games=played,
                outcomes=list(session.outcomes), win_loss=list(session.win_loss),
                faults=[(pid, str(exc)) for pid, exc in faults])
    return last


def _is_taken(seat, kind, aid):
    """Whether the seat's own check takes the action ``aid`` (asked of a copy: the session is handed the move by its
    number, as a client hands it in)."""
    from ai.neural.env import engine_action
    action = engine_action(aid)
    return seat.check_valid_action(action) if kind == 'turn' else seat.check_valid_switch(action)


def play_sample(sample, jobs, animate=False):
    """One sample of what the clients are sent (``tests/equivalence_ui_samples.json``), played by the session:
    ``tools.equivalence.play_ui_sample`` with ``play_sessioned`` where that has ``play_threaded``.  Every game is
    recorded through ``BattleEnv`` (which gives the actions) and played by the session with them, and held to the
    other one (``_held_to``); a game of a sample is a session of its own, as a game of the threaded game was a game
    of its own, and ``['rematch']`` marks where the next begins.

    Returns ``{'games', 'streams', 'live'}`` as ``play_ui_sample`` does.
    """
    records, live, streams = [], [], [[], []]
    for number, game in enumerate(sample['games']):
        job = jobs[game['job']]
        give_up = game.get('give_up')
        recorded = quiet(E.record_game, 'env', job)
        if recorded['final'].get('outcome') != 'decided':
            raise E.RecordError('the scenario %s ends as %s: a sample is made of a battle that is decided'
                                % (game.get('scenario'), recorded['final'].get('outcome')))
        played = play_sessioned([(recorded, job)], animate) if give_up is None else play_sessioned(
            [(recorded, job, _giving_up(recorded, give_up))], animate)
        fault = E._held_to(recorded, played, give_up is not None)
        if fault is not None:
            raise E.RecordError('the scenario %s: the session does not play the game BattleEnv played (%s)'
                                % (game.get('scenario'), fault))
        records.append({'points': played['points'], 'final': played['final']})
        live.append({'points': played['points'], 'trees': played['trees'], 'others': played['others'],
                     'final': played['final']})
        for pid in (0, 1):
            if number:
                streams[pid].append(['rematch'])
            streams[pid].extend(played['streams'][pid])
    E._again(streams, sample.get('again'))
    return {'games': records, 'streams': streams, 'live': live}


def _giving_up(recorded, give_up):
    """The script of ``recorded`` with the seat ``give_up[0]`` giving up at its first move of round ``give_up[1]``."""
    script, _ = E._script_of(recorded)
    E._give_up(script, recorded, give_up)
    return script
