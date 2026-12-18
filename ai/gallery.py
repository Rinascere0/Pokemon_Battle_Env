"""The archived networks: the checkpoints kept in the submodule ``ai/models`` (Rinascere0/PBE_models), named by its
``models.json`` (2026-12-11).

A name such as ``newx16_s3`` stands for one checkpoint wherever the path of a checkpoint is taken: ``NetPlayer`` takes
it (so do the variable ``POKE_RL_MODEL`` and the seat ``net:<name>`` of ``ai.neural.record``), and the computer level
``net-<name>`` of ``session.game.build_ai`` names one; the level ``net`` plays a network of the default series, one drawn
for every game.  A path is still a path.  Nothing is imported here but the standard library, and nothing is read until
it is asked for: a clone without the submodule answers that the networks are not here (``available()`` is False), the
level ``net`` is not on offer there, and a name asked for raises ``ValueError`` saying why.  What the archive holds is
in its README and in ``docs/ai/DNN_AI.md``.
"""
import json
import os

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'models')      # the submodule
MANIFEST = 'models.json'
NOT_HERE = 'the archived networks are not here (git submodule update --init ai/models)'


def manifest():
    """What ``models.json`` says, ``None`` when the archived networks are not here: no submodule checked out, or a file
    that does not list models."""
    try:
        with open(os.path.join(ROOT, MANIFEST), encoding='utf-8') as stream:
            found = json.load(stream)
    except (OSError, ValueError):
        return None
    return found if isinstance(found, dict) and isinstance(found.get('models'), list) else None


def available():
    """Whether the archived networks are here."""
    return manifest() is not None


def names():
    """``[(name, file)]`` of the archived networks, by name; nothing when they are not here."""
    found = manifest()
    return sorted((model['name'], model['file']) for model in found['models']) if found else []


def path(name):
    """The path of the checkpoint of the archived network ``name``.

    ``ValueError`` when the networks are not here or none has that name; the message says which.
    """
    for known, file in names():
        if known == name:
            return os.path.join(ROOT, file)
    raise ValueError('there is no archived network named %r: %s' % (
        name, NOT_HERE if not available() else 'the names are %s' % ', '.join(known for known, _file in names())))


def default():
    """The names of the default series, those the level ``net`` draws one of; ``ValueError`` when they are not here."""
    found = manifest()
    if not found:
        raise ValueError(NOT_HERE)
    return sorted(model['name'] for model in found['models']
                  if model['series'] == found['default']['series'] and model['seed'] in found['default']['seeds'])


def seeds(series):
    """The seeds the archive holds of ``series``, sorted; ``ValueError`` when the networks are not here."""
    found = manifest()
    if not found:
        raise ValueError(NOT_HERE)
    return sorted(model['seed'] for model in found['models'] if model['series'] == series)


def checkpoint_of(text):
    """``text`` where the path of a checkpoint is taken: a path stays what it is, a name of an archived network becomes
    its path (``ValueError`` when there is none).  What names an existing file, what has a directory separator in it
    and what ends like a checkpoint (``.pt``) is a path, whatever the archive holds."""
    text = str(text)
    if os.path.isfile(text) or os.sep in text or (os.altsep and os.altsep in text) or text.endswith('.pt'):
        return text
    return path(text)
