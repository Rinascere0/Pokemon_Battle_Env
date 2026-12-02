"""Headless AI vs AI arena: fast and reproducible benchmark of player classes.

The real ``Game`` loop sleeps / polls between threads (seconds per turn); this
runner plays on ``ai.neural.env.BattleEnv``, the engine's one synchronous loop
(no threads, no sleeping), so a battle takes well under a second and thousands
of games can be played in parallel.

Usage (from the repository root)::

    python ai/arena.py --a SmartPlayer --b AlphaPlayer --games 100
    python ai/arena.py --a SmartPlayer --b AlphaPlayer --games 2 --workers 1 --log 2
    python ai/arena.py --a SmartPlayer --b AlphaPlayer --games 100 --save losses --waste 6
    python ai/arena.py --game-seed 12345 --teams 3,17 --workers 1     # replay one game

``--mirror`` (default) plays every team pair from both sides, which cancels out
team strength.  Besides the win rate the arena reports "wasted turns" per side
(moves that failed or had no effect): the kind of behaviour that makes an AI
look dumb even when it wins.

Without ``--teams`` both teams of a game are random presets of one tier: drawn
afresh for every game when the presets span several tiers.
"""
import argparse
import contextlib
import importlib
import os
import random
import re
import sys
import time
import types

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
# The repository root goes first and this directory goes: run by its path, a script gets its
# own directory first, and no module of ai/ may stand in for what the engine imports.
sys.path[:] = [ROOT] + [path for path in sys.path
                        if os.path.normcase(os.path.abspath(path or os.getcwd())) != os.path.normcase(HERE)]

from ai.neural.env import DECIDED, TURN, BattleEnv, SwitchType   # noqa: E402

WAIT, START, END = 0, 1, 2
MAX_ROUNDS = 300
_USE = re.compile(r"^(\w+) 's .* used (.*)!$")
_WASTE = ('already', "won't go", 'is already full')


def engine_parts():
    from lib.const import ActionType, SwitchType
    from lib.read_team import list_preset_team_ids, read_team_by_id
    from main.game import Game
    return ActionType, SwitchType, Game, read_team_by_id, list_preset_team_ids


def usable_team_ids():
    """Presets the engine can actually build and that belong to a tier (a broken one would crash
    the game; one of no tier would meet no team of its tier in a random pair)."""
    from lib.read_team import preset_tier
    _, _, _, read_team_by_id, list_ids = engine_parts()
    ok = []
    for i in list_ids():
        if preset_tier(i) is None:
            print('skipping preset team %s: it belongs to no tier' % i)
            continue
        try:
            with contextlib.redirect_stdout(None):
                read_team_by_id(i)
            ok.append(i)
        except Exception as e:
            print('skipping preset team %s: %s' % (i, e))
    return ok


def load_player(spec, seed=None, team_id=0, samples=None):
    """Build a player from a spec such as ``SmartPlayer`` or ``main.player:AlphaPlayer``.

    ``GeniusPlayer@gambler`` is the reading AI with another character
    (``ai/genius_ai/temperament.py``), ``GeniusPlayer@shallow`` without its second look.
    """
    from main.player import RandomPlayer, AlphaPlayer, BetaPlayer, SmartPlayer, GeniusPlayer
    known = {'RandomPlayer': RandomPlayer, 'AlphaPlayer': AlphaPlayer, 'BetaPlayer': BetaPlayer,
             'SmartPlayer': SmartPlayer, 'GeniusPlayer': GeniusPlayer}
    shallow = spec.endswith('@shallow')
    if shallow:                               # GeniusPlayer without its second look (for benchmarks)
        spec = spec[:-len('@shallow')]
    at = spec.find('@')
    style = spec[at + 1:] if at >= 0 else None   # the character of a GeniusPlayer
    if at >= 0:
        spec = spec[:at]
    if ':' in spec:
        mod, name = spec.split(':')
        cls = getattr(importlib.import_module(mod), name)
    else:
        cls = known[spec]
    if cls is GeniusPlayer:
        from ai.genius_ai.brain import GeniusAI
        player = cls(ai=GeniusAI(samples=samples, seed=seed, deep=False if shallow else None, style=style))
    elif cls is SmartPlayer:
        from ai.smart_ai.brain import SmartAI
        player = cls(ai=SmartAI(samples=samples, seed=seed))
    else:
        player = cls()
    if team_id:
        _, _, _, read_team_by_id, _ = engine_parts()

        def set_team(self):
            self.load_team(read_team_by_id(team_id))
            for pkm in self.pkms:
                pkm.calc_stat(self.env)
        player.set_team = types.MethodType(set_team, player)
    return player


class _ArenaBattle(BattleEnv):
    """``BattleEnv`` as the arena has always played a battle; the overrides say what is its own."""

    def __init__(self, players):
        game = engine_parts()[2](game_id=0, mode='test')   # as the arena opened a battle: the computer players
        game.log.latency = 0                               # it builds are dropped below
        game.log.print_log = False
        game.players.clear()
        BattleEnv.__init__(self, players, MAX_ROUNDS, strict=True, game=game, log=game.log)
        game.env.outlet = None         # the engine reports as every Game does: print, which play_one throws away
        self.ask = None                # how the arena's game asks a seat (SyncGame sets it)

    def reset(self, teams, seed=0):
        BattleEnv.reset(self, teams, seed)
        self.game.env.rng = None       # no generator of its own: the battle draws from Env.default_rng, as
                                       # every Game does (the tests of the engine pin it)

    def _call_switch(self, player):
        if self._in_turn is None and self.ask is not None:
            # the engine forces a switch outside a step (a test drives a turn by hand): the seat chooses,
            # as the arena's game always asked it
            self._in_turn = self.ask
            try:
                return BattleEnv._call_switch(self, player)
            finally:
                self._in_turn = None
        return BattleEnv._call_switch(self, player)

    def _deal(self, teams):
        # Both teams are the match's (``load_player`` gave each seat its own).  A seat that picks
        # its team itself plays in the tier dealt to the game first, as in ``Game.mainloop``.
        if any('set_team' not in vars(player) for player in self.players):
            self.game.give_tier()
        for player in self.players:
            player.set_team()

    def _refused(self, pid):
        pass                          # nothing is switched and the turn goes on: the arena always played it so

    def _goes_on(self):
        return self.game.status != END     # a seat that handed in nothing ended the game inside the turn

    def _drain(self):
        pass                          # the text log keeps no events to hand out


class SyncGame:
    """One battle for the arena, played on ``BattleEnv``: the engine's one synchronous loop, with what
    the arena keeps around it.

    The battle is the arena's own as it always was:

    * opened by ``Game(mode='test')``: the two computer players it builds are dropped;
    * the seats deal and load their own teams (``Game.give_tier`` only when a seat picks its own);
    * every draw comes from the module's ``random`` (``Env.default_rng``: the battle has no generator of
      its own), which ``play_one`` seeds;
    * written up in the real ``BattleLog``, without its latency and without it printing;
    * nothing else of a ``BattleEnv``: the engine reports where a ``Game``'s does (``print``, which
      ``play_one`` throws away), and when the engine forces a switch outside a step (a test drives a
      turn by hand) the seat chooses, as the arena's game always asked it;
    * a seat that hands in nothing for a switch the engine forces inside a turn is passed
      over, the turn is played to its end and the battle is over;
    * a battle decided in its last allowed round counts as a timeout.

    Kept here: how long each seat thought and how often it was asked (``think``, ``calls``),
    the reports of the strategy AIs (``decisions``: ``(round, pid, report)`` of every turn
    decision), and who aborted the battle or crashed (``aborted_by``, ``crashed_pid``).
    ``battle`` is the ``BattleEnv`` and ``g`` the ``Game``.
    """

    def __init__(self, players):
        self.battle = _ArenaBattle(players)
        self.battle.ask = self._forced_choice
        self.g = self.battle.game
        self.decisions = []
        self.think = [0.0, 0.0]
        self.calls = [0, 0]
        self.aborted_by = None
        self.crashed_pid = None

    def _ask(self, player, fn):
        t0 = time.perf_counter()
        try:
            return fn()
        except Exception:
            self.crashed_pid = player.pid
            raise
        finally:
            self.think[player.pid] += time.perf_counter() - t0
            self.calls[player.pid] += 1

    def _record(self, player):
        ai = getattr(player, 'ai', None)
        report = getattr(ai, 'last_report', None) if ai is not None else None
        if report is not None:
            self.decisions.append((self.g.Round, player.pid, report))

    def start(self, leads=None):
        """Deal the teams and open round 1.  ``leads`` are the engine actions of the two seats; the
        seats are asked for them when none are given."""
        self.battle.reset(None, 0)
        if leads is None:
            self._decide()
        else:
            self.battle.step(dict(enumerate(leads)))

    def run(self):
        """The whole battle: ``ok``, ``aborted`` or ``timeout``.  An exception is left to the caller."""
        self.start()
        return self.play()

    def play(self):
        """From the decision point the battle is at to its end: ``ok``, ``aborted`` or ``timeout``."""
        while not self.battle.done:
            if not self._decide():
                break
        battle = self.battle
        if battle.outcome == DECIDED and battle.round > battle.max_rounds:
            return 'timeout'         # decided in its last allowed round: the arena has always counted it so
        return 'ok' if battle.outcome == DECIDED else battle.outcome

    def _decide(self):
        """Ask every seat that has to act now and play on.  False when a seat handed in nothing: the
        battle is aborted then."""
        battle, players = self.battle, self.battle.players
        actions = {}
        for pid in battle.to_act:
            player = players[pid]
            ask = player.gen_valid_action if battle.kind == TURN else (
                lambda: player.gen_valid_switch(SwitchType.End_turn))
            action = self._ask(player, ask)
            if battle.game.end or action is None:     # the seat handed in nothing: Game.mainloop stops there too
                self.aborted_by = pid
                battle.abort(pid)
                return False
            actions[pid] = action
            if battle.kind == TURN:
                self._record(player)
        battle.step(actions, in_turn=self._forced_choice)
        return True

    def _forced_choice(self, battle, pid):
        """A switch the engine forces inside a turn: the seat's own choice, timed like any other."""
        player = battle.players[pid]
        return self._ask(player, lambda: player.gen_valid_switch(SwitchType.In_turn))

def log_stats(text, names):
    """Per side counters of wasted turns in one battle log.

    ``failed`` / ``noeffect`` only count the line right after a "used" line, so
    that a status the foe's Toxic Spikes inflict on a switch-in (or a target that
    "was already trapped") is not mistaken for a wasted move.
    """
    keys = ('failed', 'noeffect', 'switch', 'missed', 'fainted')
    stats = [{k: 0 for k in keys} for _ in names]
    mover = None            # side whose "used ..." line came last
    fresh = False           # the line being read directly follows that "used" line
    for line in text.split('\n'):
        m = _USE.match(line)
        if m:
            mover = names.index(m.group(1)) if m.group(1) in names else None
            fresh = True
            continue
        if mover is None:
            continue
        st = stats[mover]
        other = names[1 - mover]
        if fresh:
            fresh = False
            if line == 'But it failed!':
                st['failed'] += 1
            elif any(w in line for w in _WASTE):
                st['noeffect'] += 1
        if line.startswith('%s withdrew' % names[mover]):
            st['switch'] += 1
        elif line.startswith('%s ' % other) and line.endswith('avoided the attack!'):
            st['missed'] += 1
        for side, name in enumerate(names):      # KOs are attributed to the owner, not the last user
            if line.startswith('%s ' % name) and line.endswith('fainted!'):
                stats[side]['fainted'] += 1
    return [stats[i][k] for i in range(len(names)) for k in keys]


def play_one(job):
    """Worker entry point: one battle.  Returns a small result dict."""
    spec_a, spec_b, seed, team_a, team_b, samples = job
    random.seed(seed)
    try:
        pa = load_player(spec_a, seed, team_a, samples)
        pb = load_player(spec_b, seed + 1, team_b, samples)
    except Exception as e:                       # unparsable preset team etc.
        return {'winner': None, 'reason': 'setup-error: %s' % e, 'rounds': 0, 'think': [0, 0],
                'calls': [0, 0], 'errors': [0, 0], 'log': '', 'trace': [], 'seed': seed,
                'teams': [team_a, team_b], 'sides': [spec_a, spec_b], 'stats': [0] * 10}
    game = SyncGame([pa, pb])
    with open(os.devnull, 'w') as sink, contextlib.redirect_stdout(sink):
        try:
            reason = game.run()
        except Exception:
            import traceback
            reason = 'crash: %s' % traceback.format_exc().strip().splitlines()[-1]
    loser = game.g.log.loser
    winner = None if (loser is None or reason.startswith('crash')) else (1 if loser == pa.name else 0)
    return {
        'winner': winner, 'reason': reason, 'rounds': game.g.Round, 'think': game.think,
        'calls': game.calls,
        'errors': [getattr(getattr(p, 'ai', None), 'errors', 0) for p in (pa, pb)],
        'log': game.g.log_text, 'trace': game.decisions,
        'seed': seed, 'teams': [team_a, team_b], 'sides': [spec_a, spec_b],
        'stats': log_stats(game.g.log_text, [pa.name, pb.name]),
        'aborted_by': game.aborted_by, 'crashed_pid': game.crashed_pid, 'names': [pa.name, pb.name],
    }


def _quiet_stdout():
    """Engine code prints a lot; pool workers throw those prints away."""
    sys.stdout = open(os.devnull, 'w')


def game_text(r):
    """Battle log with the smart AI's reasoning noted under each round."""
    out = ['=' * 78,
           'Game seed %s  teams %s  |  %s (team %s) vs %s (team %s)  ->  %s'
           % (r['seed'], r['teams'], r['sides'][0], r['teams'][0], r['sides'][1], r['teams'][1],
              'side%d (%s) wins' % (r['winner'], r['sides'][r['winner']]) if r['winner'] is not None
              else r['reason']), '=' * 78]
    notes = {}
    for rnd, pid, report in r['trace']:
        notes.setdefault(rnd, []).append('      [side%d %s] %.3f  (foe reply probs %s)\n        %s' % (
            pid, r['sides'][pid], report['value'], report['probs'],
            ' | '.join('%s %.3f' % (label, score) for score, label in report['options'][:6])))
    for line in r['log'].split('\n'):
        out.append(line)
        if line.startswith('Round '):
            out.extend(notes.get(int(line.split()[1]), ()))
    return '\n'.join(out)


def waste_contexts(r, name):
    """Moves of ``name`` that failed or had no effect: Counter plus one log example each."""
    import collections
    counter = collections.Counter()
    seen = {}
    lines = r['log'].split('\n')
    for i, line in enumerate(lines):
        m = _USE.match(line)
        if not m or m.group(1) != name or i + 1 >= len(lines):
            continue
        nxt = lines[i + 1]
        kind = 'failed' if nxt == 'But it failed!' else (
            'no effect' if any(w in nxt for w in _WASTE) else None)
        if kind:
            key = (kind, m.group(2), nxt.strip())
            counter[key] += 1
            if key not in seen:
                seen[key] = '\n'.join(lines[max(0, i - 7):i + 2])
    return counter, seen


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--a', default='SmartPlayer', help='player class of side A')
    ap.add_argument('--b', default='AlphaPlayer', help='player class of side B')
    ap.add_argument('--games', type=int, default=100, help='number of team pairs')
    ap.add_argument('--workers', type=int, default=max(1, min(15, (os.cpu_count() or 2) - 1)))
    ap.add_argument('--samples', type=int, default=None, help='simulation samples per action pair')
    ap.add_argument('--no-mirror', action='store_true', help='do not swap sides / teams')
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--log', type=int, default=0, help='print the battle log of the first N games')
    ap.add_argument('--teams', default='', help='fixed team ids "a,b" (overrides random teams)')
    ap.add_argument('--game-seed', type=int, default=None,
                    help='replay one exact game: its seed (and --teams) as printed by --log / --save')
    ap.add_argument('--show-draws', type=int, default=6, help='list this many undecided games')
    ap.add_argument('--save', default='', help='directory: save the log of every game side A lost')
    ap.add_argument('--waste', type=int, default=0,
                    help='show this many kinds of side A moves that failed / had no effect')
    args = ap.parse_args()

    ids = usable_team_ids()
    jobs = []
    rng = random.Random(args.seed)
    from lib.read_team import pool_of_one_tier
    for k in range(args.games):
        if args.teams:
            ta, tb = [int(x) for x in args.teams.split(',')]
        else:
            pool = pool_of_one_tier(rng, ids)              # both teams of one tier
            ta, tb = rng.choice(pool), rng.choice(pool)
        seed = args.game_seed if args.game_seed is not None else rng.randrange(1 << 30)
        jobs.append((args.a, args.b, seed, ta, tb, args.samples))
        if not args.no_mirror and args.game_seed is None:
            jobs.append((args.b, args.a, rng.randrange(1 << 30), tb, ta, args.samples))
        if args.game_seed is not None:
            break

    t0 = time.time()
    # a worker that dies must not make the arena wait for its game for ever
    from ai.league import run_jobs
    results = run_jobs(jobs, args.workers)
    dt = time.time() - t0

    a_name, b_name = args.a.split(':')[-1], args.b.split(':')[-1]
    wins = [0, 0]
    draws = {}
    odd = []
    rounds = lost = 0
    wasted = {}
    per = [[0.0, 0, 0, [0] * 5, 0] for _ in range(2)]      # think time, calls, errors, waste, games
    for r in results:
        if r['winner'] is None:
            key = 'setup-error' if r['reason'].startswith('setup') else r['reason'].split(':')[0]
            draws[key] = draws.get(key, 0) + 1
            odd.append('  seed %s teams %s: %s%s%s' % (
                r['seed'], r['teams'], r['reason'],
                ' (side %d crashed)' % r['crashed_pid'] if r['crashed_pid'] is not None else '',
                ' (side %d made an invalid move)' % r['aborted_by'] if r['aborted_by'] is not None else ''))
        else:
            wins[0 if r['sides'][r['winner']] == args.a else 1] += 1
            rounds += r['rounds']
            if r['sides'][r['winner']] != args.a:
                lost += 1
                if args.save:
                    if not os.path.isdir(args.save):
                        os.makedirs(args.save)
                    with open(os.path.join(args.save, 'loss_%03d.txt' % lost), 'w', encoding='utf-8') as f:
                        f.write(game_text(r) + '\n')
        for i, spec in enumerate(r['sides']):
            p = per[0 if spec == args.a else 1]
            p[0] += r['think'][i]
            p[1] += r['calls'][i]
            p[2] += r['errors'][i]
            p[4] += 1
            for k in range(5):
                p[3][k] += r['stats'][i * 5 + k]
            if spec == args.a and args.waste:
                counter, seen = waste_contexts(r, r['names'][i])
                for key, n in counter.items():
                    total, example = wasted.get(key, (0, None))
                    wasted[key] = (total + n, example or (r['seed'], seen[key]))
        if (args.log or args.game_seed is not None) and r['log']:
            print(game_text(r))
            args.log -= 1
    decided = wins[0] + wins[1]
    n = len(results)
    print('\n%s vs %s: %d games (%d team pairs, %s) in %.0fs, %d workers'
          % (a_name, b_name, n, args.games, 'both sides' if not args.no_mirror else 'one side',
             dt, args.workers))
    for name, w, p in ((a_name, wins[0], per[0]), (b_name, wins[1], per[1])):
        games = p[4] or 1
        print('  %-14s wins %4d (%5.1f%% of decided) | per game: failed moves %.2f, no-effect moves %.2f, '
              'switches %.2f, KOs suffered %.1f | %.0f ms/decision'
              % (name, w, 100.0 * w / decided if decided else 0.0, p[3][0] / games, p[3][1] / games,
                 p[3][2] / games, p[3][4] / games, 1000.0 * p[0] / p[1] if p[1] else 0.0))
    print('  undecided: %s | avg rounds of decided games: %.1f | AI internal errors: %d'
          % (draws or 'none', rounds / decided if decided else 0.0, per[0][2] + per[1][2]))
    for line in odd[:args.show_draws]:
        print(line)
    if args.save and lost:
        print('  saved %d lost games to %s' % (lost, os.path.abspath(args.save)))
    for shown, ((kind, move, msg), (total, (seed, text))) in enumerate(
            sorted(wasted.items(), key=lambda kv: -kv[1][0])):
        if shown >= args.waste:
            break
        print('\n  [%s x%d] %s -> %s   (seed %s)\n%s' % (kind, total, move, msg, seed, text))


if __name__ == '__main__':
    main()
