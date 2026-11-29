"""The PPO update of a self-play round (``docs/plans/DNN_AI_PLAN.md`` 7).

``update`` takes the trajectories of ``ai.neural.rollout`` and teaches the
network to stand by what it did where it did better and to stray from it where
it did worse:

* the policy is taught by the clipped surrogate of the advantages;
* the value head by the squared error to the returns, squashed into the -1..1
  its ``tanh`` output lives in;
* an entropy bonus keeps the policy from collapsing onto one move.

The q head is not taught here: self-play has no teacher's scores.
"""
import numpy as np
import torch
from torch.nn import functional as F

LOGIT_OFF = -1e9


def minibatches(n, size, rng):
    """Ranges of row numbers, shuffled: the round's decisions in batches of ``size``."""
    order = np.arange(n, dtype=np.int64)     # torch indexes with longs, and on Windows an int is 32 bits
    rng.shuffle(order)
    for start in range(0, n, size):
        yield np.sort(order[start:start + size])


def update(net, batch, optimizer, epochs=3, batch_size=1024, clip=0.2, value_coef=0.5,
           entropy_coef=0.01, rng=None):
    """A few epochs over the trajectories; returns what the losses were, for the log.

    ``batch`` is the trajectories of a round joined into flat arrays (``x``,
    ``ids``, ``mask``, ``action``, ``logp``, ``adv``, ``ret``); the advantages
    are normalised over all of them, as PPO usually is.
    """
    rng = rng or np.random
    device = next(net.parameters()).device
    advantage = batch['adv'].astype(np.float32)
    advantage = (advantage - advantage.mean()) / (advantage.std() + 1e-8)
    data = {'x': torch.from_numpy(batch['x'].astype(np.float32)).to(device),
            'ids': torch.from_numpy(batch['ids']).to(device),
            'mask': torch.from_numpy(batch['mask']).to(device),
            'action': torch.from_numpy(batch['action'].astype(np.int64)).to(device),
            'logp': torch.from_numpy(batch['logp'].astype(np.float32)).to(device),
            'adv': torch.from_numpy(advantage).to(device),
            'ret': torch.from_numpy(np.clip(batch['ret'], -1.0, 1.0).astype(np.float32)).to(device)}
    stats = {'n': 0, 'policy': 0.0, 'value': 0.0, 'entropy': 0.0, 'kl': 0.0, 'clipped': 0.0}
    for _ in range(epochs):
        for rows in minibatches(len(data['action']), batch_size, rng):
            index = torch.from_numpy(rows).to(device)
            logits, value, _ = net(data['x'][index], data['ids'][index], data['mask'][index])
            logp = torch.log_softmax(logits, -1)
            chosen = logp.gather(1, data['action'][index][:, None]).squeeze(1)
            ratio = torch.exp(chosen - data['logp'][index])
            advantage_here = data['adv'][index]
            surrogate = advantage_here * ratio
            clipped = advantage_here * torch.clamp(ratio, 1.0 - clip, 1.0 + clip)
            policy_loss = -torch.min(surrogate, clipped).mean()
            value_loss = F.mse_loss(value, data['ret'][index])
            probabilities = torch.softmax(logits, -1)
            entropy = -(probabilities * logp * (logits > LOGIT_OFF / 2)).sum(-1).mean()
            loss = policy_loss + value_coef * value_loss - entropy_coef * entropy
            optimizer.zero_grad()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(net.parameters(), 1.0)
            optimizer.step()
            with torch.no_grad():
                stats['n'] += len(rows)
                stats['policy'] += float(policy_loss) * len(rows)
                stats['value'] += float(value_loss) * len(rows)
                stats['entropy'] += float(entropy) * len(rows)
                stats['kl'] += float((chosen - data['logp'][index]).mean()) * len(rows)
                stats['clipped'] += float((torch.abs(ratio - 1.0) > clip).float().mean()) * len(rows)
    n = max(stats['n'], 1)
    return {name: stats[name] / n for name in ('policy', 'value', 'entropy', 'kl', 'clipped')}
