"""Self-play trajectories: games played through ``BattleEnv`` as training data for PPO.

``play_games(job)`` plays a batch of battles and returns, for every decision of
the seats that learn, what the seat saw and chose, plus the advantages and
returns of reinforcement learning:

    x        float16 [N, dim]  the features of the observation (``ai.neural.encode``)
    ids      int64   [N, 86]   what is on the field, for the embedding tables
    mask     bool    [N, 18]   the legal actions
    action   int64   [N]       what the seat did (drawn from its policy)
    logp     float32 [N]       the log probability the policy gave that action
    value    float32 [N]       what the value head expected then, in -1..1
    reward   float32 [N]       the reward of the step: the shaping of the plan
                               (``docs/plans/DNN_AI_PLAN.md`` 5.3) and, on the
                               last decision, the outcome of the game
    adv      float32 [N]       the advantage, by GAE
    ret      float32 [N]       the return the value head is taught
    kind     int8    [N]       0 lead, 1 turn, 2 replacement, 3 switch forced in a turn
    step     int16   [N]       how many decisions the seat had taken before

A job is a dict:

    seats    ('net', path) or ('alpha', None), one per side; a ``net`` seat is
             driven by the network of that checkpoint, an ``alpha`` seat by the
             built-in ``AlphaPlayer``
    learn    which seats write trajectories (a mirror game: both; against an
             opponent of another network or a built-in: the learner only)
    games    how many battles to play (an even number plays best: they come in pairs)
    teams    the preset team ids to draw from (``usable_team_ids``); both teams of
             a battle are presets of one tier
    seed     the first pair's seed; a pair of battles plays with ``seed + pair``
             from either side (the plan's 7: one pair of teams and one engine
             seed, played twice with the seats swapped)
    temperature  the softmax temperature the nets draw their actions at (1.0)
    max_rounds   the turn cap of a training battle (150; the plan's 5.3)
    gamma, lam   the discount and the GAE decay
    win, loss, timeout   the terminal rewards (+1, -1, slightly below 0)

Only battles that ended ``decided`` or ``timeout`` return trajectories; a crash
or an abort is reported in ``games`` and drops out of the data.
"""
import random

import numpy as np
import torch

from main.player import AlphaPlayer

from ai.neural.encode import Encoder, Memory
from ai.neural.env import (BattleEnv, EnvPlayer, N_ACTIONS, LEAD, TURN, REPLACE, IN_TURN,
                           DECIDED, TIMEOUT, Aborted, since, builtin_action, builtin_in_turn)
from ai.neural.model import Net
from lib.read_team import pool_of_one_tier

KIND_CODE = {LEAD: 0, TURN: 1, REPLACE: 2, IN_TURN: 3}
FIELDS = ('x', 'ids', 'mask', 'action', 'logp', 'value', 'reward', 'adv', 'ret', 'kind', 'step')

_DEFAULTS = dict(temperature=1.0, max_rounds=150, gamma=0.995, lam=0.95,
                 win=1.0, loss=-1.0, timeout=-0.1)


class Nets:
    """The networks of a worker, loaded once and kept: a batch of games reuses theirs."""

    def __init__(self, device='cpu'):
        self.device = device
        self.nets = {}

    def of(self, path):
        if path not in self.nets:
            self.nets[path] = Net.load(path, device=self.device)[0]
        return self.nets[path]


def gae(rewards, values, gamma, lam):
    """Advantages and returns of one seat's trajectory by GAE; the game is the
    trajectory's end, so the value of what comes after it counts as 0."""
    advantage = np.zeros(len(rewards), dtype=np.float32)
    running, next_value = 0.0, 0.0
    for t in range(len(rewards) - 1, -1, -1):
        running = rewards[t] + gamma * next_value - values[t] + gamma * lam * running
        advantage[t] = running
        next_value = values[t]
    return advantage, advantage + values


def play_games(job, encoder=None, nets=None):
    """A batch of battles (see the module): ``{'trajectories': [...], 'games': [...]}``.

    ``trajectories`` holds one array dict per learned seat of every finished
    battle; ``games`` one meta dict per battle, finished or not.
    """
    settings = dict(_DEFAULTS)
    settings.update(job)
    encoder = encoder or Encoder()
    nets = nets or Nets()
    rng = random.Random(settings['seed'] ^ 0x5EED)
    trajectories, games = [], []
    for pair in range((settings['games'] + 1) // 2):
        seed = settings['seed'] + pair
        a, b = rng.sample(list(pool_of_one_tier(rng, settings['teams'])), 2)   # both of one tier
        for index, teams in enumerate(((a, b), (b, a))):
            if index == 1 and 2 * pair + 1 >= settings['games']:
                break                              # an odd number of games: the last pair plays once
            result = play_one({'seats': settings['seats'], 'learn': settings['learn'],
                               'teams': teams, 'seed': seed,
                               'temperature': settings['temperature'], 'max_rounds': settings['max_rounds'],
                               'gamma': settings['gamma'], 'lam': settings['lam'],
                               'win': settings['win'], 'loss': settings['loss'],
                               'timeout': settings['timeout']},
                              encoder=encoder, nets=nets)
            trajectories += result['trajectories']
            games += result['games']
    return {'trajectories': trajectories, 'games': games}


def play_one(job, encoder=None, nets=None):
    """One battle: the trajectories of the seats that learn, and how it went."""
    settings = dict(_DEFAULTS)
    settings.update(job)
    encoder = encoder or Encoder()
    nets = nets or Nets()
    seats, learn = settings['seats'], settings['learn']
    random.seed(settings['seed'])                  # the built-in players draw from the module's generator
    players = []
    for seat in seats:
        if seat[0] == 'net':
            players.append(EnvPlayer())
        elif seat[0] == 'alpha':
            players.append(AlphaPlayer())
        else:
            raise ValueError('a seat is (net, path) or (alpha, None), not %r' % (seat,))
    env = BattleEnv(players, settings['max_rounds']).reset(settings['teams'], settings['seed'])
    memories = [Memory(0), Memory(1)]
    taken = [0, 0]
    rows = dict((name, [[] for _ in range(2)]) for name in FIELDS)
    phi = [[], []]
    cursor = (0, 0)

    def catch_up():
        """What the engine logged since the last decision, into both memories."""
        nonlocal cursor
        events, cursor = since(env.log, cursor)
        if events:
            for memory in memories:
                memory.feed(events)

    def decide(pid, forced=False):
        """A net seat acts from its policy; what it saw, did and expected is noted."""
        catch_up()
        kind = IN_TURN if forced else env.kind
        mask = env.action_mask(pid)
        x, ids = encoder.encode(env.state(pid), memories[pid])
        with torch.no_grad():
            logits, value, _ = nets.of(seats[pid][1]).forward(x[None], ids[None], mask[None])
        scaled = logits[0] / settings['temperature']
        probabilities = torch_softmax(scaled)
        action = int(random.choices(range(N_ACTIONS), probabilities)[0])
        logp = float(np.log(max(probabilities[action], 1e-12)))
        phi[pid].append(env.potential(pid) - env.potential(1 - pid))
        rows['x'][pid].append(x.astype(np.float16))
        rows['ids'][pid].append(ids.astype(np.int64))
        rows['mask'][pid].append(mask)
        rows['action'][pid].append(action)
        rows['logp'][pid].append(logp)
        rows['value'][pid].append(float(value[0]))
        rows['kind'][pid].append(KIND_CODE[kind])
        rows['step'][pid].append(taken[pid])
        taken[pid] += 1
        return action

    def answer(pid):
        """Who acts now: a net seat decides, a built-in is asked the engine's way."""
        return decide(pid) if seats[pid][0] == 'net' else builtin_action(env, players[pid])

    def in_turn(e, pid):
        return decide(pid, forced=True) if seats[pid][0] == 'net' else builtin_in_turn(e, pid)

    while not env.done:
        actions = {}
        try:
            for pid in env.to_act:
                actions[pid] = answer(pid)
        except Aborted as exc:
            env.abort(exc.pid)
            break
        env.step(actions, in_turn=in_turn)

    meta = {'seats': [seat[0] for seat in seats], 'teams': list(settings['teams']),
            'seed': settings['seed'], 'winner': env.winner, 'outcome': env.outcome,
            'rounds': env.round, 'illegal': env.illegal, 'error': env.error}
    if env.outcome not in (DECIDED, TIMEOUT):
        return {'trajectories': [], 'games': [meta]}

    final = [env.potential(0) - env.potential(1)] * 2
    trajectories = []
    for pid in range(2):
        if not learn[pid] or not rows['action'][pid]:
            continue
        rewards = seat_rewards(phi[pid], final[pid], settings, env, pid)
        advantage, ret = gae(rewards, np.array(rows['value'][pid], dtype=np.float32),
                             settings['gamma'], settings['lam'])
        arrays = {
            'x': np.stack(rows['x'][pid]),
            'ids': np.stack(rows['ids'][pid]),
            'mask': np.stack(rows['mask'][pid]),
            'action': np.array(rows['action'][pid], dtype=np.int64),
            'logp': np.array(rows['logp'][pid], dtype=np.float32),
            'value': np.array(rows['value'][pid], dtype=np.float32),
            'reward': rewards,
            'adv': advantage.astype(np.float32),
            'ret': ret.astype(np.float32),
            'kind': np.array(rows['kind'][pid], dtype=np.int8),
            'step': np.array(rows['step'][pid], dtype=np.int16),
        }
        trajectories.append(arrays)
    return {'trajectories': trajectories, 'games': [meta]}


def seat_rewards(phi, final_phi, settings, env, pid):
    """The rewards of one seat's decisions: the shaping between the potentials of
    the plan (5.3), and on the last one the terminal reward of the outcome."""
    phi = phi + [final_phi]
    rewards = np.array([settings['gamma'] * phi[t + 1] - phi[t] for t in range(len(phi) - 1)],
                       dtype=np.float32)
    if env.winner == pid:
        rewards[-1] += settings['win']
    elif env.winner == 1 - pid:
        rewards[-1] += settings['loss']
    else:
        rewards[-1] += settings['timeout']
    return rewards


def torch_softmax(logits):
    """A numpy softmax of one row of torch logits (temperature applied by the caller)."""
    weights = np.exp((logits - logits.max()).numpy())
    return weights / weights.sum()


def count_games(games):
    """One line on how a batch of battles went: outcomes, length, crashes."""
    outcomes = {}
    for game in games:
        outcomes[game['outcome']] = outcomes.get(game['outcome'], 0) + 1
    rounds = [game['rounds'] for game in games if game['outcome'] in (DECIDED, TIMEOUT)]
    return '%d games, outcomes %s%s' % (
        len(games), outcomes,
        '' if not rounds else ', mean length %.1f rounds' % (sum(rounds) / float(len(rounds))))
