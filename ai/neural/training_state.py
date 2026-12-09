"""Atomic epoch-boundary recovery and content-addressed replay caches."""
import hashlib
import json
import os
import random
import tempfile
from pathlib import Path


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


def cache_key(binding, indices, teachers, kinds, encoder):
    replay = dict(data=binding['data'], source=binding['source'], indices=indices,
                  teachers=teachers, kinds=kinds, dim=encoder.dim, n_ids=encoder.n_ids)
    return hashlib.sha256(json.dumps(replay, sort_keys=True).encode('utf-8')).hexdigest()


def cached_build(folder, key, builder):
    """A cache miss builds normally. Interrupted writes never become visible cache entries."""
    import numpy as np
    from ai.neural.decisions import Decisions, FIELDS
    if not folder:
        return builder()
    path = os.path.join(folder, key + '.npz')
    if os.path.isfile(path):
        with np.load(path, allow_pickle=False) as saved:
            arrays = {name: saved[name] for name in FIELDS}
            games = json.loads(str(saved['games']))
        print('replay cache hit: %s' % path, flush=True)
        return Decisions(arrays, games)
    part = builder()
    arrays = {name: getattr(part, name) for name in FIELDS}
    arrays['games'] = np.array(json.dumps(part.games))
    atomic_write(path, lambda stream: np.savez(stream, **arrays))
    print('replay cache saved: %s' % path, flush=True)
    return part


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
