"""The neural players of Pokemon_Battle_Env, the ``ai`` directory of the repository:
a training environment, an observation encoder, the network and its player.

``env``      ``BattleEnv``: the real engine as a synchronous, reproducible environment
``encode``   ``Game.get_state`` to feature vectors for the networks

``record``, ``data``, ``model`` and ``player`` build on those two; ``collect.py``
and ``train.py`` are the command lines, and ``games/`` and ``models/`` hold what
they make.  ``docs/ai/DNN_AI.md`` says how to use it all, ``README.md`` what goes
where, and ``docs/plans/DNN_AI_PLAN.md`` explains the design.
"""
from ai.env import (ABORTED, CRASH, DECIDED, IN_TURN, LEAD, MEGA, MOVE, N_ACTIONS, REPLACE, SWITCH, TIMEOUT,
                        TURN, Z_MOVE, Aborted, BattleEnv, EnvPlayer, EventLog, IllegalAction, action_id,
                        builtin_action, builtin_in_turn, engine_action, engine_scope, player_scope, replay,
                        replay_with, scripted)
from ai.encode import Encoder, Memory, tables, mask_from_state

__all__ = ['ABORTED', 'CRASH', 'DECIDED', 'IN_TURN', 'LEAD', 'MEGA', 'MOVE', 'N_ACTIONS', 'REPLACE', 'SWITCH',
           'TIMEOUT', 'TURN', 'Z_MOVE', 'Aborted', 'BattleEnv', 'Encoder', 'EnvPlayer', 'EventLog', 'IllegalAction',
           'Memory', 'action_id', 'builtin_action', 'builtin_in_turn', 'engine_action', 'engine_scope',
           'mask_from_state', 'player_scope', 'replay', 'replay_with', 'scripted', 'tables']
