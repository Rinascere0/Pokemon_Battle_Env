"""``NetPlayer``: a ``Player`` that decides with a trained network.

It goes wherever a built-in player goes, because it asks for nothing but what
every player gets: the observation of ``Game.get_state`` and the public events
of the log.  So the arena and the league can judge it without knowing about it::

    python ai/arena.py --a ai.neural.player:NetPlayer --b RandomPlayer --games 100
    python ai/league.py --players ai.neural.player:NetPlayer,SmartPlayer --games 12

with the checkpoint named by the environment variable ``POKE_RL_MODEL``
(what ``ai/neural/train.py --out`` wrote), or ``net:<checkpoint>`` as a seat of
``ai/neural/collect.py``.  Where a checkpoint is asked for, the name of an
archived network does as well (``newx16_s3``: ``ai/gallery.py``).
"""
import os
import random
import time

import torch


from engine.ids import ActionType, SwitchType

from ai import gallery
from ai.neural.encode import Encoder, Memory, mask_from_state
from ai.neural.env import SWITCH, engine_action, since
from ai.neural.model import Net
from main.player import Player


class NetPlayer(Player):
    """A player whose every decision is the policy of a network.

    ``temperature`` 0 takes the action the policy rates best; above that it
    draws from the policy (a player that never varies can be read, and two of
    them can stall a game).  ``seed`` is the draw of that.
    """

    MODEL_VARIABLE = 'POKE_RL_MODEL'      # the checkpoint to load when none is given
    THREADS = 1                           # torch threads per process: players run many to a core

    def __init__(self, checkpoint=None, temperature=0.0, seed=None, net=None):
        super(NetPlayer, self).__init__()
        if net is None:
            path = checkpoint or os.environ.get(self.MODEL_VARIABLE)
            if not path:
                raise RuntimeError('NetPlayer needs a checkpoint: give one or set %s' % self.MODEL_VARIABLE)
            path = gallery.checkpoint_of(path)       # a path, or the name of an archived network
            net, self.meta = Net.load(path)
        else:
            path, self.meta = None, {}
        self.checkpoint = path                       # what was loaded; None when the network was given
        torch.set_num_threads(self.THREADS)
        self.net = net
        self.encoder = Encoder()
        self.temperature = temperature
        self.rng = random.Random(seed)
        self.think, self.calls = 0.0, 0
        self.memory, self.seen = Memory(0), (0, 0)

    @classmethod
    def load(cls, checkpoint, seed=None):
        return cls(checkpoint=checkpoint, seed=seed)

    def set_game(self, game, pid, env, log, name=None):
        super(NetPlayer, self).set_game(game, pid, env, log, name)
        self.forget()

    def set_team(self):
        """A preset team of the tier the game dealt, when the game has the player pick one (the
        arena and the environment load the teams of the match themselves)."""
        for attempt in range(6):
            try:
                team = self.random_preset_team()   # a preset that does not parse: just take another one
                break
            except Exception:
                if attempt == 5:
                    raise
        self.load_team(team)
        for pkm in self.pkms:
            pkm.calc_stat(self.env)

    def load_team(self, team):
        super(NetPlayer, self).load_team(team)
        self.forget()

    def forget(self):
        """A new battle: nothing remembered, nothing of the log read."""
        self.memory = Memory(self.pid)
        self.seen = (0, 0)

    def _catch_up(self):
        """Take note of the public events logged since the last decision.

        ``BattleEnv`` keeps them turn by turn (``ai.neural.env.since``); the real
        ``BattleLog`` keeps a list, which the game clears turn by turn when it
        prints: what was cleared is gone, and the memory goes on from there.
        """
        log = self.log
        raw = getattr(log, 'log', None)
        if raw is not None:                               # BattleLog
            if len(raw) < self.seen[1]:
                self.seen = (0, 0)
            events = raw[self.seen[1]:]
            self.seen = (0, len(raw))
        else:                                             # EventLog
            events, self.seen = since(log, self.seen)
        if events:
            self._keep(events)

    def _keep(self, events):
        """Take note of the public events read since the last decision: the memory of the encoder is fed them."""
        self.memory.feed(events)

    def decide(self, in_turn=False):
        """The action id the network takes now (``in_turn``: a switch the engine forces inside a turn)."""
        started = time.perf_counter()
        try:
            self._catch_up()
            state = self.get_state()
            x, ids = self.encoder.encode(state, self.memory)
            return self.net.choose(x, ids, mask_from_state(state, in_turn), self.temperature, self.rng)
        finally:
            self.think += time.perf_counter() - started
            self.calls += 1

    def gen_action(self):
        return engine_action(self.decide())

    def gen_switch(self, switch_type):
        """The Pokemon to send in: the lead, the one after a faint, or one the engine forces inside a turn."""
        return {'type': ActionType.Switch,
                'item': self.decide(in_turn=switch_type == SwitchType.In_turn) - SWITCH}
