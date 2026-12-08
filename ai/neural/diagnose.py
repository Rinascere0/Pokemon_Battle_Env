"""Diagnostics of the neural players: what a network gets wrong, where it leans on names, how fast it is.

The diagnostics of stage zero of the training plan.  From the repository root, on games recorded by
``ai/neural/collect.py``::

    python -m ai.neural.diagnose sample --data ai/games/smart_30000.jsonl --part val --limit 400 --out sample.npz
    python -m ai.neural.diagnose errors --sample sample.npz --net u30=ai/models/x.pt --out errors.json
    python -m ai.neural.diagnose permute --sample sample.npz --net u30=ai/models/x.pt --out permute.json
    python -m ai.neural.diagnose speed --sample sample.npz --net u30=ai/models/x.pt --out speed.json
    python -m ai.neural.diagnose manifest --corpus 30000=ai/games/smart_30000.jsonl --out manifest.json
    python -m ai.neural.diagnose check --data ai/games/smart_1000.jsonl --games 20
    python -m ai.neural.diagnose labels --games 100 --teams 1,2,3 --save teacher8.jsonl --out labels.json

* ``sample`` replays recorded games (in pools of short-lived processes) and keeps, for every decision, what
  the encoder makes of it and what the player did and thought: the arrays ``ai.neural.decisions`` trains on.
  ``--part val`` takes the games ``train.py`` holds out with the same seed, so a network is looked at on the
  games it was not trained on.
* ``errors`` splits the decisions by what the teacher did -- the lead, an attack, a switch it chose, the
  replacement after a faint, recovery, setting up, a Mega Evolution, a Z move ... -- and says per class how
  often the network does the same, how far its choice is from the teacher's best (in the teacher's scores),
  and where the regret is.
* ``permute`` renames the position at every decision (``ai.neural.permutation``: the bench, the other side's
  bench, the move slots) and measures how much the network's policy moves with the names.
* ``speed`` is the baseline: how long one decision of a checkpoint takes on this machine, alone and in a batch.
* ``manifest`` says what corpora hold of teams and of configurations (``ai.neural.identity``).
* ``check`` is the self-check of the renaming on recorded games: the long way and the short way must agree.
* ``labels`` plays games of the teacher at a fixed budget and asks it again at some decisions
  (``ai.neural.relabel``): how stable a label is.

Every command writes its results as JSON (``sample``: an ``.npz`` with a ``meta``); the numbers are read from
there, never off the screen.
"""
import argparse
import contextlib
import copy
import json
import os
import random
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))     # ai/neural/ sits two directories deep

KIND_NAMES = ('lead', 'turn', 'replacement', 'forced switch')
ROLES = ('attack', 'priority attack', 'pivot', 'recover', 'setup', 'protect', 'field', 'status', 'other move',
         'no move')
DECISION_CLASSES = ('lead',) + ROLES + tuple('mega ' + role for role in ROLES) \
    + tuple('z ' + role for role in ROLES) + ('switch', 'replacement', 'forced switch')
RENAMEINGS = (('bench', 'my bench'), ('foe_bench', "the other side's bench"),
              ('active_moves', "the active's move slots"), ('team_moves', "my team's move slots"),
              ('foe_moves', "the other side's move slots"), ('all', 'all of them'))
PROTECTS = ('protect', 'spikyshield', 'kingsshield', 'banefulbunker')


def _git_commit():
    try:
        import subprocess
        return subprocess.check_output(['git', '-C', ROOT, 'rev-parse', 'HEAD'], stderr=subprocess.DEVNULL,
                                       timeout=10).decode().strip()
    except Exception:
        return None


def _plain(value):
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, np.floating):
        return None if np.isnan(value) else float(value)
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, np.bool_):
        return bool(value)
    raise TypeError(type(value).__name__)


def save_json(path, data):
    """JSON written whole (through a temporary file); NaN reads as null."""
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as handle:
        json.dump(data, handle, indent=1, sort_keys=True, ensure_ascii=False, default=_plain)
    os.replace(tmp, path)


def load_sample(path):
    """The arrays of a sample and its ``meta``."""
    with np.load(path, allow_pickle=False) as data:
        arrays = dict((name, data[name]) for name in data.files if name != 'meta')
        meta = json.loads(str(data['meta'])) if 'meta' in data.files else {}
    return arrays, meta


# ---------------------------------------------------------------- what the teacher did
_ROLES, _BY_NAME = {}, None


def _moves_by_name():
    """The move table by the name a team sheet uses (``ai.neural.encode`` looks the same names up)."""
    global _BY_NAME
    if _BY_NAME is None:
        from data.moves import Moves
        _BY_NAME = {}
        for key in sorted(Moves):
            name = (Moves[key].get('name') or '').strip()
            if name and name not in _BY_NAME:
                _BY_NAME[name] = Moves[key]
    return _BY_NAME


def move_role(name):
    """What a move is for, from the move table: ``attack``, ``priority attack``, ``pivot`` (the user leaves
    after), ``recover``, ``setup`` (raises its own stats), ``protect``, ``field`` (hazards, screens, weather,
    a phazing), ``status`` (a status it inflicts), ``other move``; ``no move`` for a name the table lacks."""
    if name not in _ROLES:
        move = _moves_by_name().get(name)
        if move is None:
            _ROLES[name] = 'no move'
            return 'no move'
        raised = [value for table in (move.get('boosts'), (move.get('self') or {}).get('boosts')) if table
                  for value in table.values() if value > 0]
        if move.get('basePower'):
            role = 'pivot' if move.get('selfSwitch') else \
                'priority attack' if (move.get('priority') or 0) > 0 else 'attack'
        elif move.get('heal') or move.get('slotCondition') == 'Wish':
            role = 'recover'
        elif raised or move.get('selfBoost'):
            role = 'setup'
        elif move.get('stall') or move.get('volatileStatus') in PROTECTS:
            role = 'protect'
        elif move.get('sideCondition') or move.get('weather') or move.get('terrain') or move.get('pseudoWeather') \
                or move.get('forceSwitch') or move.get('slotCondition'):
            role = 'field'
        elif move.get('status'):
            role = 'status'
        else:
            role = 'other move'
        _ROLES[name] = role
    return _ROLES[name]


def pivots(x):
    """``(mine, foe, struggle)``: for every decision the place of the Pokemon each side has on the field, read
    off the features (``-1``: none, at the lead), and whether no move of the player's active is usable (its
    action 0 is Struggle then: ``ai.neural.permutation.struggling``)."""
    from ai.neural.permutation import MON, OFF_USABLE
    blocks = np.asarray(x)[:, :12 * MON].reshape(-1, 12, MON)
    on = blocks[:, :, 85] > 0.5
    mine = np.where(on[:, :6].any(axis=1), np.argmax(on[:, :6], axis=1), -1)
    foe = np.where(on[:, 6:].any(axis=1), np.argmax(on[:, 6:], axis=1), -1)
    usable = blocks[np.arange(len(mine)), np.maximum(mine, 0), OFF_USABLE:OFF_USABLE + 4].max(axis=1)
    return mine, foe, (mine >= 0) & (usable <= 0.5)


def decision_classes(x, ids, kind, action):
    """``(classes, mine, foe)``: what was done at every decision by the action ids ``action``, as
    ``DECISION_CLASSES`` names (a Mega Evolution and a Z move by the move they evolve or power up; ``no move``
    is Struggle)."""
    from ai.neural.encode import tables
    from ai.neural.env import SWITCH
    mine, foe, struggle = pivots(x)
    out = np.empty(len(action), dtype=object)
    for row in range(len(action)):
        code, aid = int(kind[row]), int(action[row])
        if code == 0:
            out[row] = 'lead'
        elif code == 2:
            out[row] = 'replacement'
        elif code == 3:
            out[row] = 'forced switch'
        elif aid >= SWITCH:
            out[row] = 'switch'
        else:
            name = None if mine[row] < 0 or (aid < 4 and struggle[row]) else \
                tables().move[int(ids[row, 7 * int(mine[row]) + 3 + aid % 4])][0]
            role = move_role(name) if name else 'no move'
            out[row] = role if aid < 4 else ('mega ' if aid < 8 else 'z ') + role
    return out, mine, foe


# ---------------------------------------------------------------- policies and regret
def policy(net, x, ids, mask, batch=2048):
    """``float32[N, 18]``: the policy of ``net`` (softmax over the legal actions) on every row."""
    import torch
    out = np.empty((len(x), 18), dtype=np.float32)
    with torch.no_grad():
        for start in range(0, len(x), batch):
            logits = net(np.asarray(x[start:start + batch]), ids[start:start + batch], mask[start:start + batch])[0]
            out[start:start + batch] = torch.softmax(logits, -1).numpy()
    return out


def regret_of(q, pick, near=0.1):
    """``(regret, listed, some, tie)`` of the actions ``pick`` under the teacher's scores ``q`` (NaN where it gave
    none).  ``regret``: how far the picked action is from the best scored one; off the list of scored
    candidates it is the whole spread of the scores, at the least (as ``train.py`` counts it).  ``tie``: the
    teacher itself had two candidates within ``near`` of each other."""
    rated = ~np.isnan(q)
    some = rated.any(axis=1)
    best = np.where(rated, q, -np.inf).max(axis=1)
    second = np.sort(np.where(rated, q, -np.inf), axis=1)[:, -2]
    taken = q[np.arange(len(q)), pick]
    low = np.where(rated, q, np.inf).min(axis=1)
    regret = np.where(some, np.where(np.isnan(taken), best - low, best - taken), 0.0)
    return regret, some & ~np.isnan(taken), some, some & (second > -np.inf) & (best - second <= near)


def summarize(q, kind, action, pick, classes, legal):
    """Per class of decision (and ``turn``, ``all``): how often ``pick`` is ``action``; on the decisions the
    teacher scored, the regret of ``pick``.  ``legal``: how many actions were legal at each decision; those
    with one are counted apart (nothing to choose, they would make the agreement look better)."""
    regret, listed, some, tie = regret_of(q, pick)
    hit, single = pick == action, legal == 1
    total_regret = float(regret.sum())
    out = {}
    for name in DECISION_CLASSES + ('turn', 'all'):
        rows = (kind == 1) if name == 'turn' else np.ones(len(action), dtype=bool) if name == 'all' \
            else classes == name
        n = int(rows.sum())
        if not n:
            continue
        scored = rows & some
        count = int(scored.sum())
        out[name] = {
            'n': n, 'share': n / len(action), 'single': int((rows & single).sum()),
            'hit': float(hit[rows].mean()),
            'hit_free': float(hit[rows & ~single].mean()) if (rows & ~single).any() else None,
            'scored': count,
            'hit_scored': float(hit[scored].mean()) if count else None,
            'listed': float(listed[scored].mean()) if count else None,
            'near': float((regret[scored] <= 0.1).mean()) if count else None,
            'costly': float((regret[scored] > 0.5).mean()) if count else None,
            'regret': float(regret[scored].mean()) if count else None,
            'regret_sum': float(regret[scored].sum()),
            'regret_share': float(regret[scored].sum() / total_regret) if total_regret > 0 else 0.0,
            'teacher_tie': float(tie[scored].mean()) if count else None,
        }
    return out


# ---------------------------------------------------------------- sample
def _split(n, seed, val):
    """``(held out, trained)``: the games ``ai.neural.train`` holds out with ``seed`` and ``--val``."""
    order = random.Random(seed).sample(range(n), n)
    held = int(round(n * val))
    return order[:held], order[held:]


def _decisions_of(job):
    """A worker: the decisions of some recorded games as arrays (those of ``ai.neural.decisions``, and
    ``record``: the number of its game in the data).  With ``own`` (``own_not``) only the sides holding one
    of (none of) those teams are kept."""
    from ai.neural.decisions import Decisions, FIELDS
    records, numbers, own, own_not = job
    started = time.time()
    with open(os.devnull, 'w') as sink, contextlib.redirect_stdout(sink):
        part = Decisions.from_records(records)
    arrays = dict((name, getattr(part, name)) for name in FIELDS)
    at = dict((number, k) for k, number in enumerate(numbers))      # a game's number in the data -> in this job
    arrays['record'] = np.asarray(numbers, dtype=np.int64)[arrays['game']]
    keep = np.ones(len(part), dtype=bool)
    for pid in (0, 1):
        for number in numbers:
            team = records[at[number]]['teams'][pid]
            rows = (arrays['seat'] == pid) & (arrays['record'] == number)
            if own is not None and team not in own:
                keep &= ~rows
            if own_not is not None and team in own_not:
                keep &= ~rows
    arrays = dict((name, value[keep]) for name, value in arrays.items())
    arrays['seconds'] = np.float64(time.time() - started)
    return arrays


def _int_list(text):
    return None if not text else frozenset(int(x) for x in text.split(',') if x.strip())


def cmd_sample(args):
    from ai.neural import encode
    from ai.neural.env import DECIDED, TIMEOUT
    from ai.neural.record import load_records
    files = dict((path, (os.path.getsize(path), os.path.getmtime(path))) for path in args.data)
    records = [r for r in load_records(*args.data) if r.get('outcome') in (DECIDED, TIMEOUT)]
    if args.games:
        records = records[:args.games]
    held, trained = _split(len(records), args.seed, args.val)
    pool = {'val': held, 'train': trained, 'all': list(range(len(records)))}[args.part]
    any_of = _int_list(args.any_of)
    if any_of is not None:
        pool = [i for i in pool if any(team in any_of for team in records[i]['teams'])]
    chosen = sorted(random.Random(args.pick).sample(pool, min(args.limit, len(pool))))
    own, own_not = _int_list(args.own), _int_list(args.own_not)
    jobs = [([records[i] for i in chosen[start:start + args.chunk]], chosen[start:start + args.chunk], own, own_not)
            for start in range(0, len(chosen), args.chunk)]
    started = time.time()
    parts = _run(_decisions_of, jobs, args.workers, args.batch)
    used = [part for part in parts if len(part['action'])]
    if not used:
        raise SystemExit('no decisions came out of the %d games' % len(chosen))
    arrays = dict((name, np.concatenate([part[name] for part in used])) for name in used[0] if name != 'seconds')
    seconds = float(sum(part['seconds'] for part in parts))
    meta = {'data': files, 'games_in_data': len(records), 'seed': args.seed, 'val': args.val, 'part': args.part,
            'limit': args.limit, 'pick': args.pick, 'games': len(chosen), 'game_numbers': chosen,
            'any_of': sorted(any_of) if any_of is not None else None, 'own': sorted(own) if own is not None else None,
            'own_not': sorted(own_not) if own_not is not None else None, 'decisions': int(len(arrays['action'])),
            'mapping': encode.MAPPING, 'dim': encode.Encoder.DIM, 'n_ids': encode.Encoder.N_IDS,
            'commit': _git_commit(), 'made': time.strftime('%Y-%m-%d %H:%M:%S'),
            'replay_seconds': seconds, 'wall_seconds': time.time() - started, 'workers': args.workers,
            'python': sys.version.split()[0]}
    tmp = args.out + '.tmp.npz'
    np.savez_compressed(tmp, meta=np.array(json.dumps(meta)), **arrays)
    os.replace(tmp, args.out)
    print('%s: %d games, %d decisions, replayed in %.0f core-seconds (%.0f decisions per core-second), %.0f s wall'
          % (args.out, len(chosen), len(arrays['action']), seconds, len(arrays['action']) / max(seconds, 1e-9),
             time.time() - started))


def _run(function, jobs, workers, batch_size):
    """``function`` on every job, in pools of short-lived processes (a new pool every ``batch_size`` jobs)."""
    if workers <= 1:
        return [function(job) for job in jobs]
    import multiprocessing
    out = []
    for start in range(0, len(jobs), batch_size):
        batch = jobs[start:start + batch_size]
        with multiprocessing.get_context('spawn').Pool(min(workers, len(batch))) as pool:
            pending = [pool.apply_async(function, (job,)) for job in batch]
            deadline = time.monotonic() + 3600 * 6
            while any(not handle.ready() for handle in pending):
                if time.monotonic() > deadline:
                    raise RuntimeError('a batch of jobs did not come back in six hours')
                time.sleep(0.2)
            out += [handle.get() for handle in pending]
        print('  %d of %d jobs' % (len(out), len(jobs)), flush=True)
    return out


# ---------------------------------------------------------------- errors and permutations
def _rows(arrays, limit, seed):
    """``limit`` decisions of the sample drawn at random (all of them without a limit)."""
    if not limit or limit >= len(arrays['action']):
        return arrays
    drawn = np.sort(random.Random(seed).sample(range(len(arrays['action'])), limit))
    return dict((name, value[drawn]) for name, value in arrays.items())


def _nets(pairs):
    """``{name: (net, meta, path)}`` of ``name=<checkpoint>``."""
    from ai.neural.model import Net
    nets = {}
    for pair in pairs:
        name, _, path = pair.partition('=')
        if not path or not os.path.isfile(path):
            raise SystemExit('--net takes name=<checkpoint>: %r' % pair)
        nets[name] = Net.load(path) + (path,)
    return nets


def cmd_errors(args):
    import torch
    torch.set_num_threads(args.threads)
    arrays, meta = load_sample(args.sample)
    meta = dict(meta, rows_used=int(len(_rows(arrays, args.rows, args.seed)['action'])))
    arrays = _rows(arrays, args.rows, args.seed)
    classes, _, _ = decision_classes(arrays['x'], arrays['ids'], arrays['kind'], arrays['action'])
    legal = arrays['mask'].sum(axis=1)
    result = {'sample': args.sample, 'sample_meta': meta, 'commit': _git_commit(), 'models': {}}
    for name, (net, trained, path) in _nets(args.net).items():
        started = time.time()
        pick = policy(net, arrays['x'], arrays['ids'], arrays['mask']).argmax(axis=1)
        picked, _, _ = decision_classes(arrays['x'], arrays['ids'], arrays['kind'], pick)
        table = summarize(arrays['q'], arrays['kind'], arrays['action'], pick, classes, legal)
        instead = {}                  # per class of the teacher's action: what the network did instead, most first
        for cls in DECISION_CLASSES:
            counts = {}
            for other in picked[(classes == cls) & (pick != arrays['action'])]:
                counts[other] = counts.get(other, 0) + 1
            if counts:
                instead[cls] = sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:6]
        lead = classes == 'lead'
        result['models'][name] = {
            'checkpoint': path, 'parameters': net.parameters_count(),
            'trained': dict((key, trained.get(key)) for key in ('train_games', 'val_games', 'decisions', 'epoch',
                                                                 'mapping')) if trained else trained,
            'seconds': time.time() - started,
            'illegal_picks': int((~arrays['mask'][np.arange(len(pick)), pick]).sum()),
            'classes': table, 'instead_of': instead,
            'lead_places': {'teacher': np.bincount(arrays['action'][lead], minlength=6).tolist(),
                            'network': np.bincount(pick[lead], minlength=6).tolist()},
        }
        print('%s: %d decisions in %.0f s; agrees with the teacher on %.1f%%' % (
            name, len(pick), time.time() - started, 100 * float((pick == arrays['action']).mean())), flush=True)
    save_json(args.out, result)
    print(args.out)


def draw(rng, key, code, mine, foe):
    """A renaming of the kind ``key`` (``RENAMEINGS``) for a decision of kind ``code`` (0 lead, 1 turn,
    2 replacement, 3 a switch forced inside a turn) at the places ``mine`` and ``foe`` of the two actives."""
    bench = list(range(6)) if mine < 0 or code in (0, 2) else [place for place in range(6) if place != mine]
    other = list(range(6)) if foe < 0 else [place for place in range(6) if place != foe]
    if key == 'bench':
        return _relabel().draw(rng, bench=bench)
    if key == 'foe_bench':
        return _relabel().draw(rng, foe_bench=other)
    if key == 'active_moves':
        return _relabel().draw(rng, moves=(mine,) if mine >= 0 else ())
    if key == 'team_moves':
        return _relabel().draw(rng, moves=range(6))
    if key == 'foe_moves':
        return _relabel().draw(rng, foe_moves=range(6))
    return _relabel().draw(rng, bench=bench, foe_bench=other, moves=range(6), foe_moves=range(6))


def _relabel():
    from ai.neural.permutation import Relabel
    return Relabel


def cmd_permute(args):
    import torch
    torch.set_num_threads(args.threads)
    arrays, meta = load_sample(args.sample)
    meta = dict(meta, rows_used=int(len(_rows(arrays, args.rows, args.seed)['action'])))
    arrays = _rows(arrays, args.rows, args.seed)
    kind, x, ids, mask = arrays['kind'], arrays['x'], arrays['ids'], arrays['mask']
    mine, foe, struggle = pivots(x)
    some = (~np.isnan(arrays['q'])).any(axis=1)            # the decisions the teacher scored
    result = {'sample': args.sample, 'sample_meta': meta, 'commit': _git_commit(), 'repeats': args.repeats,
              'models': {}}
    for name, (net, trained, path) in _nets(args.net).items():
        started = time.time()
        base = policy(net, x, ids, mask)
        best, top = base.argmax(axis=1), base.max(axis=1)
        base_regret = regret_of(arrays['q'], best)[0]
        out = {}
        for key, title in RENAMEINGS:
            if key not in args.kinds.split(','):
                continue
            rows = {'active_moves': np.flatnonzero(kind == 1)}.get(key, np.arange(len(kind)))
            rng = random.Random(args.seed)
            tv = np.zeros((args.repeats, len(rows)))
            same = np.ones(len(rows), dtype=bool)
            new_regret = np.zeros((args.repeats, len(rows)))
            for repeat in range(args.repeats):
                for start in range(0, len(rows), args.chunk):
                    where = rows[start:start + args.chunk]
                    relabels = [draw(rng, key, int(kind[i]), int(mine[i]), int(foe[i])) for i in where]
                    used = [k for k, relabel in enumerate(relabels) if not relabel.identity]
                    if not used:
                        continue
                    take = np.array(used)
                    at = where[take]
                    column = np.stack([relabels[k].index() for k in used])
                    ren_x = np.asarray(x[at])[np.arange(len(at))[:, None], column]
                    ren_ids = ids[at][np.arange(len(at))[:, None], np.stack([relabels[k].id_index() for k in used])]
                    ren_mask = np.stack([_relabel_mask(mask[i], relabels[k], int(mine[i]), bool(struggle[i]))
                                         for k, i in zip(used, at)])
                    probs = policy(net, ren_x, ren_ids, ren_mask)
                    back = np.stack([_restore(probs[j], relabels[k], int(mine[i]), bool(struggle[i]))
                                     for j, (k, i) in enumerate(zip(used, at))])
                    tv[repeat, start + take] = 0.5 * np.abs(back - base[at]).sum(axis=1)
                    agree = back.argmax(axis=1) == best[at]
                    same[start + take] &= agree
                    new_regret[repeat, start + take] = regret_of(arrays['q'][at], back.argmax(axis=1))[0]
            moved = tv.max(axis=0) > 1e-6
            clear = moved & (top[rows] >= 0.8)
            scored = some[rows] & moved
            by_kind = {}
            for code, title_kind in enumerate(KIND_NAMES):
                sel = (kind[rows] == code) & moved
                if sel.any():
                    by_kind[title_kind] = {'n': int(sel.sum()), 'flip': float((~same[sel]).mean()),
                                           'tv': float(tv[:, sel].mean()),
                                           'tv_p90': float(np.percentile(tv[:, sel], 90))}
            if moved.any():
                out[key] = {
                    'title': title, 'n': int(len(rows)), 'renamed': int(moved.sum()),
                    'flip': float((~same[moved]).mean()), 'tv': float(tv[:, moved].mean()),
                    'tv_p90': float(np.percentile(tv[:, moved], 90)),
                    'flip_clear': float((~same[clear]).mean()) if clear.any() else None, 'clear': int(clear.sum()),
                    'regret_base': float(base_regret[rows][scored].mean()) if scored.any() else None,
                    'regret_renamed': float(new_regret[:, scored].mean()) if scored.any() else None,
                    'near_base': float((base_regret[rows][scored] <= 0.1).mean()) if scored.any() else None,
                    'near_renamed': float((new_regret[:, scored] <= 0.1).mean()) if scored.any() else None,
                    'by_kind': by_kind,
                }
                print('  %s, %s: %d decisions renamed; the best action moves on %.1f%% of them (mean TV %.3f)'
                      % (name, title, int(moved.sum()), 100 * out[key]['flip'], out[key]['tv']), flush=True)
        result['models'][name] = {'checkpoint': path, 'parameters': net.parameters_count(),
                                  'seconds': time.time() - started, 'renamings': out}
    save_json(args.out, result)
    print(args.out)


def _relabel_mask(mask, relabel, pivot, struggle):
    from ai.neural.permutation import relabel_mask
    return relabel_mask(mask, relabel, pivot, struggle)


def _restore(values, relabel, pivot, struggle):
    from ai.neural.permutation import restore
    return restore(values, relabel, pivot, struggle)


# ---------------------------------------------------------------- speed, manifest, check
def cmd_speed(args):
    import torch
    arrays, meta = load_sample(args.sample)
    x, ids, mask = arrays['x'], arrays['ids'], arrays['mask']
    result = {'sample': args.sample, 'commit': _git_commit(), 'torch': torch.__version__,
              'python': sys.version.split()[0], 'cpu_count': os.cpu_count(), 'load_avg': list(os.getloadavg()),
              'models': {}}
    for name, (net, trained, path) in _nets(args.net).items():
        torch.set_num_threads(1)
        n = min(args.decisions, len(x))
        logits, value, q = net(x[:512], ids[:512], mask[:512])
        with torch.no_grad():
            for i in range(200):                                   # warm
                net.choose(x[i % n], ids[i % n], mask[i % n])
            started = time.perf_counter()
            for i in range(n):
                net.choose(x[i], ids[i], mask[i])
            single = (time.perf_counter() - started) / n
            batches = {}
            for threads in (1, 4, 8, 16):
                torch.set_num_threads(threads)
                for _ in range(3):
                    net(x[:args.batch], ids[:args.batch], mask[:args.batch])
                times = []
                for start in range(args.batch, 9 * args.batch, args.batch):
                    t0 = time.perf_counter()
                    net(x[start:start + args.batch], ids[start:start + args.batch], mask[start:start + args.batch])
                    times.append(time.perf_counter() - t0)
                batches[str(threads)] = args.batch / float(np.median(times))
        torch.set_num_threads(args.threads)
        result['models'][name] = {
            'checkpoint': path, 'bytes': os.path.getsize(path), 'parameters': net.parameters_count(),
            'config': net.config, 'trained': dict((key, trained.get(key)) for key in
                                                   ('train_games', 'decisions', 'epoch', 'mapping')) if trained else trained,
            'finite': bool(torch.isfinite(logits).all() and torch.isfinite(value).all() and torch.isfinite(q).all()),
            'illegal_masked': bool(((logits < -1e8) | torch.as_tensor(mask[:512])).all()),   # every illegal action is off
            'single_seconds': single, 'decisions': n, 'batch': args.batch, 'batch_per_second': batches,
        }
        print('%s: %d parameters; one decision %.0f us (one thread); %s decisions/s in batches of %d' % (
            name, net.parameters_count(), 1e6 * single,
            ', '.join('%s threads %.0f' % (k, v) for k, v in batches.items()), args.batch), flush=True)
    save_json(args.out, result)
    print(args.out)


def cmd_manifest(args):
    from ai.neural.identity import Known
    from ai.neural.record import load_records
    result = {'commit': _git_commit(), 'corpora': {}, 'teams_in_common': {}}
    sets = {}
    for pair in args.corpus:
        name, _, path = pair.partition('=')
        records = load_records(path)
        known, uses = Known(), {}
        for record in records:
            for team in record['teams']:
                known.add(team)
                uses[team] = uses.get(team, 0) + 1
        sets[name] = known
        result['corpora'][name] = {
            'path': path, 'games': len(records), 'teams': len(known), 'team_uses': sum(uses.values()),
            'configurations': len(known.holders), 'species': len(known.species),
            'uses_of_team': {'least': min(uses.values()), 'most': max(uses.values())} if uses else None,
            'written_in_several_orders': sum(len(orders) > 1 for orders in known.teams.values()),
        }
        print('%s: %d games, %d teams, %d configurations, %d species' % (
            name, len(records), len(known), len(known.holders), len(known.species)), flush=True)
    for a in sets:
        for b in sets:
            if a < b:
                result['teams_in_common']['%s & %s' % (a, b)] = len(set(sets[a].teams) & set(sets[b].teams))
                result['teams_in_common']['%s configs & %s' % (a, b)] = len(set(sets[a].holders) & set(sets[b].holders))
    save_json(args.out, result)
    print(args.out)


def cmd_check(args):
    """The self-check of the renaming on recorded games: the long way and the short way must agree.  Prints
    PASS or FAIL per expectation; exits 1 on a FAIL."""
    from ai.neural.encode import Encoder, Memory
    from ai.neural.env import since
    from ai.neural.permutation import relabel_ids, relabel_mask, relabel_x, relabelled, struggling
    from ai.neural.env import DECIDED, IN_TURN, TIMEOUT
    from ai.neural.record import KIND_CODE, load_records, replay_labels
    encoder = Encoder()
    records = [r for r in load_records(*args.data) if r.get('outcome') in (DECIDED, TIMEOUT)][:args.games]
    rng = random.Random(args.seed)
    count = dict(games=0, decisions=0, drawn=0, features=0, ids=0, mask=0, undone=0)
    for record in records:
        memories, cursor = [Memory(0), Memory(1)], (0, 0)

        def visit(env, pid, kind, label):
            nonlocal cursor
            events, cursor = since(env.log, cursor)
            if events:
                for memory in memories:
                    memory.feed(events)
            snapshot = copy.deepcopy(memories[pid])
            state = env.state(pid)
            x, ids = encoder.encode(state, memories[pid])
            count['decisions'] += 1
            for _ in range(args.repeats):
                relabel = draw(rng, 'all', KIND_CODE[kind], state['my_team']['pivot'], state['foe_team']['pivot'])
                if relabel.identity:
                    continue
                count['drawn'] += 1
                other, other_ids, other_mask = relabelled(state, snapshot, relabel, encoder, kind == IN_TURN)
                pivot = state['my_team']['pivot']
                count['features'] += not np.array_equal(other, relabel_x(x, relabel))
                count['ids'] += not np.array_equal(other_ids, relabel_ids(ids, relabel))
                out_of_moves = struggling(state)
                count['mask'] += not np.array_equal(other_mask, relabel_mask(env.action_mask(pid), relabel, pivot,
                                                                            out_of_moves))
                back = relabel.inverse()
                count['undone'] += not (np.array_equal(relabel_x(other, back), x)
                                        and np.array_equal(relabel_ids(other_ids, back), ids)
                                        and np.array_equal(relabel_mask(other_mask, back, relabel.mine[pivot],
                                                                        out_of_moves), env.action_mask(pid)))
        with open(os.devnull, 'w') as sink, contextlib.redirect_stdout(sink):
            replay_labels(record, visit)
        count['games'] += 1
    expectations = [('games replayed: %d' % count['games'], count['games'] == len(records)),
                    ('decision points: %d' % count['decisions'], count['decisions'] > 0),
                    ('relabelings drawn: %d' % count['drawn'], count['drawn'] >= count['decisions']),
                    ('features that differ, long way against short way: %d' % count['features'], count['features'] == 0),
                    ('ids that differ: %d' % count['ids'], count['ids'] == 0),
                    ('masks that differ, against the engine\'s own: %d' % count['mask'], count['mask'] == 0),
                    ('relabelings whose inverse does not restore: %d' % count['undone'], count['undone'] == 0)]
    for text, ok in expectations:
        print('%s: %s' % ('PASS' if ok else 'FAIL', text))
    sys.exit(0 if all(ok for _, ok in expectations) else 1)


# ---------------------------------------------------------------- the teacher asked again
def compare_labels(main, other):
    """Two answers to one decision (``{action id: score}``): whether they name the same best candidate, how far
    the scores are apart, and what each best costs under the other's scores."""
    best, theirs = max(main, key=main.get), max(other, key=other.get)
    common = sorted(set(main) & set(other))
    gaps = [abs(main[aid] - other[aid]) for aid in common]
    return {'same_best': best == theirs,
            'gap': float(np.mean(gaps)) if gaps else None,          # how far the scores are apart, on average
            # what the best of one answer costs under the other's scores (off its list: the whole spread, at the least)
            'regret_here': (other[theirs] - other[best]) if best in other else other[theirs] - min(other.values()),
            'regret_there': (main[best] - main[theirs]) if theirs in main else main[best] - min(main.values()),
            'both_near': (other[theirs] - other.get(best, min(other.values())) <= 0.1
                          or main[best] - main.get(theirs, min(main.values())) <= 0.1)}


def summarize_labels(notes, samples, again):
    """What the answers again say: over the decisions asked again, the determinism check, the shifted answers
    at the budget of the game, the answers at the larger budget, and what the teacher's own near ties are."""
    out = {'decisions': len(notes), 'budget': samples, 'again': again, 'errors': 0}
    sets, times = {'same_sequence': [], 'shifted': []}, {'main': [], 'same_sequence': [], 'shifted': []}
    for budget in again:
        sets['larger_%d' % budget], times['larger_%d' % budget] = [], []
    candidates, near, ties, top_gap = [], [], [], []
    for note in notes:
        main = dict((aid, score) for aid, score in note['main']['options'] or [])
        if not main:
            continue
        best = max(main.values())
        ranked = sorted(main.values(), reverse=True)
        candidates.append(len(main))
        near.append(sum(value >= best - 0.1 for value in main.values()))
        ties.append(sum(value >= best - 0.004 for value in main.values()))
        top_gap.append(ranked[0] - ranked[1] if len(ranked) > 1 else None)
        if note['main'].get('time') is not None:
            times['main'].append(note['main']['time'])
        for answer in note['again']:
            if 'error' in answer or not answer.get('options'):
                out['errors'] += 1
                continue
            other = dict((aid, score) for aid, score in answer['options'])
            group = 'same_sequence' if answer['shift'] == 0.0 and answer['samples'] == samples else \
                'shifted' if answer['samples'] == samples else 'larger_%d' % answer['samples']
            sets[group].append(compare_labels(main, other))
            times[group].append(answer['time'] if answer.get('time') is not None else answer['seconds'])

    def tell(name):
        rows = sets[name]
        if not rows:
            return None
        gaps = [row['gap'] for row in rows if row['gap'] is not None]
        return {'answers': len(rows), 'same_best': float(np.mean([row['same_best'] for row in rows])),
                'both_near': float(np.mean([row['both_near'] for row in rows])),
                'gap_mean': float(np.mean(gaps)) if gaps else None,
                'gap_p90': float(np.percentile(gaps, 90)) if gaps else None,
                'regret_here_mean': float(np.mean([row['regret_here'] for row in rows])),
                'regret_here_over_0.1': float(np.mean([row['regret_here'] > 0.1 for row in rows])),
                'regret_here_over_0.5': float(np.mean([row['regret_here'] > 0.5 for row in rows])),
                'seconds_mean': float(np.mean(times[name])) if times[name] else None,
                'seconds_p90': float(np.percentile(times[name], 90)) if times[name] else None}
    out.update((name, tell(name)) for name in sets)
    gaps = [gap for gap in top_gap if gap is not None]
    out['teacher'] = {
        'candidates_mean': float(np.mean(candidates)) if candidates else None,
        'near_0.1_mean': float(np.mean(near)) if near else None,
        'near_0.004_mean': float(np.mean(ties)) if ties else None,
        'top_gap_median': float(np.median(gaps)) if gaps else None,
        'top_gap_le_0.1': float(np.mean([gap <= 0.1 for gap in gaps])) if gaps else None,
        'top_gap_le_0.004': float(np.mean([gap <= 0.004 for gap in gaps])) if gaps else None,
        'seconds_mean': float(np.mean(times['main'])) if times['main'] else None,
        'seconds_p90': float(np.percentile(times['main'], 90)) if times['main'] else None,
    }
    return out


def cmd_labels(args):
    """Games of two strategy AIs at a fixed budget, the teacher asked again at some decisions."""
    from ai.neural.collect import make_jobs
    from ai.arena import usable_team_ids
    from ai.neural.relabel import labelled_quietly
    ids = [int(x) for x in args.teams.split(',') if x.strip()] or usable_team_ids()
    budgets = tuple(int(x) for x in args.again.split(',') if x.strip())
    jobs = [job + (args.samples, args.rate, args.repeats, budgets, args.draw + 7919 * k)
            for k, job in enumerate(make_jobs(['SmartPlayer', 'SmartPlayer'], args.games, ids, args.seed, args.samples))]
    started = time.time()
    parts = _run(labelled_quietly, jobs, args.workers, args.batch)
    notes, think, calls, outcomes = [], [0.0, 0.0], [0, 0], {}
    with open(args.save, 'w', encoding='utf-8') as handle:
        for number, record in enumerate(parts):
            outcomes[record['outcome']] = outcomes.get(record['outcome'], 0) + 1
            for pid in (0, 1):
                think[pid] += record['think'][pid]
                calls[pid] += record['calls'][pid]
            for note in record.pop('again'):
                notes.append(dict(note, game=number))
            handle.write(json.dumps([number, record]) + '\n')
    with open(args.out + '.jsonl', 'w', encoding='utf-8') as handle:
        for note in notes:
            handle.write(json.dumps(note) + '\n')
    summary = dict(summarize_labels(notes, args.samples, budgets), games=len(parts), outcomes=outcomes,
                   seconds_per_decision=float(sum(think) / max(1, sum(calls))),
                   decisions=sum(calls), wall_seconds=time.time() - started, workers=args.workers,
                   teams=ids, seed=args.seed, draw=args.draw, rate=args.rate, repeats=args.repeats, again=list(budgets),
                   commit=_git_commit())
    save_json(args.out, summary)
    print('%s: %d games (%s), %d decisions, %.2f s per decision of a strategy AI at %d samples; asked again at '
          '%d decisions' % (args.out, len(parts), outcomes, sum(calls), summary['seconds_per_decision'], args.samples,
                            len(notes)))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='command', required=True)
    one = sub.add_parser('sample', help='replay recorded games and keep their decisions as arrays')
    one.add_argument('--data', nargs='+', required=True)
    one.add_argument('--out', required=True)
    one.add_argument('--seed', type=int, default=0, help='the training seed whose split is used')
    one.add_argument('--val', type=float, default=0.1)
    one.add_argument('--part', choices=('val', 'train', 'all'), default='val')
    one.add_argument('--games', type=int, default=0, help='only the first N games of the data, as train.py --games')
    one.add_argument('--limit', type=int, default=400, help='how many games to take')
    one.add_argument('--pick', type=int, default=20261208, help='the seed of the draw of the games')
    one.add_argument('--any-of', default='', help='preset ids: only games in which one of these teams plays')
    one.add_argument('--own', default='', help='preset ids: only the sides holding one of these teams')
    one.add_argument('--own-not', default='', help='preset ids: only the sides holding none of these teams')
    one.add_argument('--workers', type=int, default=min(32, (os.cpu_count() or 2) - 1))
    one.add_argument('--chunk', type=int, default=8, help='games per job')
    one.add_argument('--batch', type=int, default=64, help='jobs per process pool')
    one.set_defaults(function=cmd_sample)

    one = sub.add_parser('errors', help='what the network does instead of the teacher, by class of decision')
    one.add_argument('--sample', required=True)
    one.add_argument('--net', action='append', required=True, help='name=<checkpoint>')
    one.add_argument('--out', required=True)
    one.add_argument('--rows', type=int, default=0, help='only this many decisions of the sample, drawn at random')
    one.add_argument('--seed', type=int, default=1, help='the seed of that draw')
    one.add_argument('--threads', type=int, default=16)
    one.set_defaults(function=cmd_errors)

    one = sub.add_parser('permute', help='how much the policy moves when the position is renamed')
    one.add_argument('--sample', required=True)
    one.add_argument('--net', action='append', required=True, help='name=<checkpoint>')
    one.add_argument('--out', required=True)
    one.add_argument('--kinds', default=','.join(key for key, _ in RENAMEINGS))
    one.add_argument('--repeats', type=int, default=4)
    one.add_argument('--rows', type=int, default=0, help='only this many decisions of the sample, drawn at random')
    one.add_argument('--seed', type=int, default=1, help='the seed of that draw')
    one.add_argument('--chunk', type=int, default=512)
    one.add_argument('--threads', type=int, default=16)
    one.set_defaults(function=cmd_permute)

    one = sub.add_parser('speed', help='how long a decision takes')
    one.add_argument('--sample', required=True)
    one.add_argument('--net', action='append', required=True, help='name=<checkpoint>')
    one.add_argument('--out', required=True)
    one.add_argument('--decisions', type=int, default=2000)
    one.add_argument('--batch', type=int, default=512)
    one.add_argument('--threads', type=int, default=16)
    one.set_defaults(function=cmd_speed)

    one = sub.add_parser('manifest', help='what corpora hold of teams')
    one.add_argument('--corpus', action='append', required=True, help='name=<file>')
    one.add_argument('--out', required=True)
    one.set_defaults(function=cmd_manifest)

    one = sub.add_parser('check', help='self-check of the renaming on recorded games')
    one.add_argument('--data', nargs='+', required=True)
    one.add_argument('--games', type=int, default=20)
    one.add_argument('--repeats', type=int, default=6)
    one.add_argument('--seed', type=int, default=1)
    one.set_defaults(function=cmd_check)

    one = sub.add_parser('labels', help='games of the teacher at a fixed budget, asked again at some decisions')
    one.add_argument('--games', type=int, default=100, help='team pairs to play')
    one.add_argument('--teams', default='', help='preset ids (default: every preset the arena uses)')
    one.add_argument('--seed', type=int, default=1, help='the seed of the schedule')
    one.add_argument('--samples', type=int, default=8, help='simulation samples per action pair (the budget)')
    one.add_argument('--rate', type=float, default=0.2, help='the share of turn decisions asked again')
    one.add_argument('--repeats', type=int, default=4, help='how many shifted copies answer')
    one.add_argument('--again', default='32', help='comma separated budgets of further copies, the sequence unshifted')
    one.add_argument('--draw', type=int, default=20261208)
    one.add_argument('--save', required=True, help='the games, JSON lines (a corpus of the teacher at this budget)')
    one.add_argument('--out', required=True, help='the summary (JSON); the answers again go to <out>.jsonl')
    one.add_argument('--workers', type=int, default=min(32, (os.cpu_count() or 2) - 1))
    one.add_argument('--batch', type=int, default=64, help='games per process pool')
    one.set_defaults(function=cmd_labels)
    args = ap.parse_args()
    args.function(args)


if __name__ == '__main__':
    main()
