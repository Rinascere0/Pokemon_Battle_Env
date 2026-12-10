"""Atomic epoch-boundary recovery and content-addressed replay stores."""
import contextlib
import hashlib
import json
import os
import random
import struct
import tempfile
import time
from pathlib import Path

LAYOUT = 1                # what a replay store on disk looks like (Store): a store of another layout is not opened
ROOM = 15                 # characters the header of a field's file keeps for its number of rows
POLL = 5.0                # s between two looks at a store that another process is building


def atomic_write(path, writer):
    """Publish only a completely written file; preserve the previous file on failure."""
    path = os.path.abspath(str(path))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=os.path.basename(path) + '.', dir=os.path.dirname(path))
    try:
        with os.fdopen(fd, 'wb') as stream:
            writer(stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def save_json(path, value):
    atomic_write(path, lambda stream: stream.write(json.dumps(value, indent=2).encode('utf-8')))


def sha256(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        for chunk in iter(lambda: stream.read(4 * 1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def identity(args, root):
    """Bind recovery to data, numerical settings, and all replay/training source files."""
    import torch
    ignored = {'data', 'out', 'resume', 'resume_training', 'warm_start', 'cache_dir', 'stop_after'}
    settings = {k: v for k, v in vars(args).items() if k not in ignored}
    settings['threads'] = args.threads or min(8, os.cpu_count() or 1)
    source = {}
    for folder in ('ai', 'main', 'lib', 'data', 'team'):
        for path in sorted((Path(root) / folder).rglob('*')):
            if path.is_file() and (path.suffix == '.py' or folder == 'team') and '__pycache__' not in path.parts:
                source[str(path.relative_to(root))] = sha256(path)
    begun = args.resume or getattr(args, 'warm_start', '')     # the checkpoint the weights began from, either way
    return dict(settings=settings, data=[sha256(p) for p in args.data], source=source,
                torch_version=str(torch.__version__), warm_start=sha256(begun) if begun else None)


def store_key(binding, games, teachers, kinds, encoder):
    """What a replay store is known by: the data, the source, how many of the games, what is learned from them and
    the encoder -- everything but the split.  The trainings of one file share a store, whatever their seed."""
    replay = dict(layout=LAYOUT, data=binding['data'], source=binding['source'], games=games, teachers=teachers,
                  kinds=kinds, dim=encoder.dim, n_ids=encoder.n_ids)
    return hashlib.sha256(json.dumps(replay, sort_keys=True).encode('utf-8')).hexdigest()


def _alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _chunks(games, chunk):
    """``[(first, size)]``: the games ``0 .. games - 1`` in runs of ``chunk``; one empty run for no game."""
    return [(first, min(chunk, games - first)) for first in range(0, max(games, 1), chunk)]


class _Field:
    """The ``.npy`` file of one field, written a chunk of rows at a time: its header keeps room for the number of
    rows, which is written in when the file is closed.  What ``numpy.load`` reads then is an ordinary ``.npy``."""

    def __init__(self, path, array):
        import numpy as np
        self.rows, self.shape, self.dtype = 0, tuple(array.shape[1:]), array.dtype
        text = "{'descr': '%s', 'fortran_order': False, 'shape': (%s,%s), }" % (
            np.lib.format.dtype_to_descr(array.dtype), ' ' * ROOM, ''.join(' %d,' % n for n in self.shape))
        text += ' ' * (64 - (10 + len(text) + 1) % 64) + '\n'
        self.stream = open(path, 'wb')
        self.stream.write(b'\x93NUMPY\x01\x00' + struct.pack('<H', len(text)) + text.encode('ascii'))
        self.at = 10 + text.index("'shape': (") + len("'shape': (")

    def write(self, array):
        if array.dtype != self.dtype or tuple(array.shape[1:]) != self.shape:
            raise ValueError('a chunk of %s %s is not %s %s' % (array.dtype, array.shape[1:], self.dtype, self.shape))
        self.stream.write(array.tobytes(order='C'))
        self.rows += len(array)

    def close(self):
        self.stream.flush()
        self.stream.seek(self.at)
        self.stream.write(('%%%dd' % ROOM % self.rows).encode('ascii'))
        self.stream.flush()
        os.fsync(self.stream.fileno())
        self.stream.close()


class Store:
    """The decisions of every game of one file on disk, read through the page cache: a training maps the files
    instead of holding a copy of the arrays, so every training of the file reads the same pages -- the data is in
    memory once, whatever the number of trainings -- and the kernel may give those pages up when memory is wanted
    elsewhere.  ``part`` gives a training the rows of its games.

    <folder>/<field>.npy    a field of ``ai.neural.decisions``, one row a decision; ``game`` counts the games of the file
    <folder>/offsets.npy    int64: the row every game begins at, then the row after the last
    <folder>/games.json     per game: its sides, its winner and its outcome
    <folder>/meta.json      the layout, the fields, the counts, when it was built
    """

    def __init__(self, folder):
        self.folder = str(folder)

    @classmethod
    def build(cls, folder, games, builder, chunk=400):
        """A store of the games ``0 .. games - 1`` written into the new folder ``folder``: ``builder(first, size)``
        replays games ``first .. first + size - 1`` and answers a ``Decisions`` of them, their rows in that order.
        A chunk of games is in memory at a time, never the file.  Returns the number of decisions."""
        import numpy as np
        from ai.neural.decisions import FIELDS
        if chunk < 1 or games < 0:
            raise ValueError('chunks of %d games for %d games' % (chunk, games))
        os.makedirs(folder)
        writers, offsets, sides, rows = None, [0], [], 0
        for first, size in _chunks(games, chunk):
            part = builder(first, size)
            counted = np.bincount(part.game, minlength=size) if len(part) else np.zeros(size, dtype=np.int64)
            if len(part.games) != size or len(counted) != size or int(counted.sum()) != len(part):
                raise ValueError('the builder answered %d decisions in %d games for games %d to %d' % (
                    len(part), len(part.games), first, first + size - 1))
            arrays = dict((field, getattr(part, field)) for field in FIELDS)
            arrays['game'] = arrays['game'] + first      # the games are counted over the file, not over the chunk
            if writers is None:
                writers = dict((field, _Field(os.path.join(folder, field + '.npy'), arrays[field])) for field in FIELDS)
            for field in FIELDS:
                writers[field].write(arrays[field])
            offsets += (offsets[-1] + np.cumsum(counted)).tolist()
            sides += [tuple(game) for game in part.games]
            rows += len(part)
        for field in FIELDS:
            writers[field].close()
        with open(os.path.join(folder, 'offsets.npy'), 'wb') as stream:
            np.save(stream, np.asarray(offsets, dtype=np.int64))
        save_json(os.path.join(folder, 'games.json'), [list(game) for game in sides])
        save_json(os.path.join(folder, 'meta.json'), dict(layout=LAYOUT, fields=list(FIELDS), games=len(sides), decisions=rows,
                                                          built=time.strftime('%Y-%m-%d %H:%M:%S')))
        return rows

    @classmethod
    def open(cls, folder, warm=True):
        """The store in ``folder``, its files mapped; with ``warm`` their pages are read into the page cache first."""
        import numpy as np
        from ai.neural.decisions import FIELDS
        folder = str(folder)
        meta = json.loads(Path(folder, 'meta.json').read_text(encoding='utf-8'))
        if meta.get('layout') != LAYOUT or tuple(meta.get('fields', ())) != FIELDS:
            raise ValueError('%s is not a replay store of layout %d' % (folder, LAYOUT))
        store = cls(folder)
        for field in FIELDS:
            store.__dict__[field] = np.asarray(np.load(os.path.join(folder, field + '.npy'), mmap_mode='r'))
        store.offsets = np.load(os.path.join(folder, 'offsets.npy'))
        store.games = [tuple(game) for game in json.loads(Path(folder, 'games.json').read_text(encoding='utf-8'))]
        if (len(store.games) != meta['games'] or len(store.offsets) != meta['games'] + 1 or int(store.offsets[-1]) != meta['decisions']
                or any(len(getattr(store, field)) != meta['decisions'] for field in FIELDS)):
            raise ValueError('%s does not hold what its meta.json says' % folder)
        if warm:
            store.warm()
        return store

    def column(self, name, index=slice(None)):
        """Rows ``index`` of the field ``name``, read from the files (a copy, as with any fancy indexing)."""
        return getattr(self, name)[index]

    def part(self, games):
        """The games ``games`` (their numbers in the file), game after game in that order: a ``Decisions`` that
        takes its rows from the store -- what ``Decisions.from_records`` gives for those games alone, down to the
        game numbers, which count the games of the part."""
        import numpy as np
        from ai.neural.decisions import Decisions, rows_of
        games = np.asarray(games, dtype=np.int64)
        if len(games) and (games.min() < 0 or games.max() >= len(self.games)):
            raise IndexError('the games of this store are numbered 0 to %d' % (len(self.games) - 1))
        lengths = self.offsets[games + 1] - self.offsets[games]
        return Decisions.view(self, [self.games[g] for g in games], rows_of(self.offsets[games], lengths),
                              np.repeat(np.arange(len(games), dtype=np.int32), lengths))

    def warm(self):
        """Reads the files through once, so that their pages are in the page cache: the rows a training takes then
        come from memory, not from the disk a page at a time.  Returns the seconds it took."""
        from ai.neural.decisions import FIELDS
        began = time.time()
        for field in FIELDS:
            with open(os.path.join(self.folder, field + '.npy'), 'rb') as stream:
                while stream.read(32 * 1024 * 1024):
                    pass
        return time.time() - began


def _holder(lock):
    """The pid written in ``lock``, or None when it cannot be read."""
    try:
        return int(Path(lock).read_text(encoding='ascii').strip())
    except (OSError, ValueError):
        return None


def cached_store(folder, key, games, builder, chunk=400):
    """The store ``key`` under ``folder``; on a miss ``builder`` builds it there (``Store.build``) and it is
    published by one rename, so an interrupted build never becomes a store.  A training that finds the store being
    built by a process that lives waits for it; the lock of one that died is taken over.  Returns ``(store, built)``."""
    import shutil
    place = os.path.join(folder, key)
    unreadable, said = 0, False
    while True:
        if os.path.isdir(place):
            store = Store.open(place)
            print('replay store hit: %s (%d decisions in %d games)' % (place, len(store.action), len(store.games)), flush=True)
            return store, False
        os.makedirs(folder, exist_ok=True)
        lock = place + '.lock'
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            break
        except FileExistsError:
            holder = _holder(lock)
        if holder is None:
            unreadable += 1                   # just made, not written yet: looked at again; gone for good after three looks
            if unreadable < 3:
                time.sleep(POLL)
                continue
        elif _alive(holder):
            if not said:
                print('replay store being built by pid %d: waiting for it' % holder, flush=True)
                said = True
            time.sleep(POLL)
            continue
        with contextlib.suppress(OSError):
            os.unlink(lock)                   # left behind by a process that is gone
    with os.fdopen(fd, 'w') as stream:
        stream.write(str(os.getpid()))
    building = place + '.building'
    if os.path.isdir(building):
        shutil.rmtree(building)               # what a build that was cut left
    began, rows = time.time(), 0
    try:
        rows = Store.build(building, games, builder, chunk)
        del builder                # what it held to build with (a training's games) is let go of before the store is opened
        try:
            os.rename(building, place)
        except OSError:
            if not os.path.isdir(place):
                raise
            shutil.rmtree(building)           # another process finished first: its store stands
    finally:
        with contextlib.suppress(OSError):
            os.unlink(lock)
        if os.path.isdir(building):
            shutil.rmtree(building)
    print('replay store saved: %s (%d decisions in %d games, made in %.0fs)' % (place, rows, games, time.time() - began),
          flush=True)
    return Store.open(place, warm=False), True


def random_state(rng):
    import numpy as np
    import torch
    return dict(local=rng.getstate(), python=random.getstate(), numpy=np.random.get_state(),
                torch=torch.get_rng_state(),
                cuda=torch.cuda.get_rng_state_all() if torch.cuda.is_initialized() else None)


def restore_random(state, rng):
    import numpy as np
    import torch
    rng.setstate(state['local'])
    random.setstate(state['python'])
    np.random.set_state(state['numpy'])
    torch.set_rng_state(state['torch'].cpu())
    if state['cuda'] is not None:
        torch.cuda.set_rng_state_all([value.cpu() for value in state['cuda']])
