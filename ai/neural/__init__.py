"""The neural player of Pokemon_Battle_Env (``ai.neural``): a training environment,
an observation encoder, the network and its training.

``env``      ``BattleEnv``: the real engine as a synchronous, reproducible environment
``encode``   ``Game.get_state`` to feature vectors for the networks

``record``, ``decisions``, ``model`` and ``player`` build on those two;
``collect.py`` and ``train.py`` are the command lines, and ``ai/games`` and
``ai/models`` hold what they make.  ``docs/ai/DNN_AI.md`` says how to use it all,
``ai/README.md`` what goes where, and ``docs/plans/DNN_AI_PLAN.md`` explains the design.
"""
from ai.neural.env import (ABORTED, CRASH, DECIDED, IN_TURN, LEAD, MEGA, MOVE, N_ACTIONS, REPLACE, SWITCH, TIMEOUT,
                        TURN, Z_MOVE, Aborted, BattleEnv, EnvPlayer, EventLog, IllegalAction, action_id,
                        builtin_action, builtin_in_turn, engine_action, replay,
                        replay_with, scripted)

_ENCODE = ('Encoder', 'Memory', 'tables', 'mask_from_state')


def __getattr__(name):
    """``Encoder``, ``Memory``, ``tables`` and ``mask_from_state`` are those of ``ai.neural.encode``,
    which needs numpy.  They are imported when they are first asked for: ``ai.neural.env`` costs no
    numpy, so that a battle on ``BattleEnv`` (the arena plays one) costs none either."""
    if name in _ENCODE:
        from ai.neural import encode
        return getattr(encode, name)
    raise AttributeError('module %r has no attribute %r' % (__name__, name))


def __dir__():
    return sorted(set(globals()) | set(_ENCODE))


__all__ = ['ABORTED', 'CRASH', 'DECIDED', 'IN_TURN', 'LEAD', 'MEGA', 'MOVE', 'N_ACTIONS', 'REPLACE', 'SWITCH',
           'TIMEOUT', 'TURN', 'Z_MOVE', 'Aborted', 'BattleEnv', 'Encoder', 'EnvPlayer', 'EventLog', 'IllegalAction',
           'Memory', 'action_id', 'builtin_action', 'builtin_in_turn', 'engine_action',
           'mask_from_state', 'replay', 'replay_with', 'scripted', 'tables']
