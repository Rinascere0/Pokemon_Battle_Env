"""The network of a neural player: what it sees, a trunk, and three heads.

* ``policy``  18 logits, one per action, masked down to the legal ones;
* ``value``   how the battle goes for the player from here: +1 a win, -1 a loss;
* ``q``       how good each action is by the scores the strategy AIs give
              their candidates (a fraction of a Pokemon), squashed to -1..1
              as ``ai/neural/train.py`` teaches it.

What it sees is ``ai.neural.encode``: the plain features ``x`` and the numbers
``ids`` of the species, moves, items and abilities on the field, each looked up
in a small embedding table.  The history of the battle is in the features (the
memory of ``ai.neural.encode``), so this is a plain feed-forward network: a player
needs no state between its decisions beyond that memory.
"""
import random

import torch
from torch import nn
from torch.nn import functional as F

from ai.neural.encode import tables
from ai.neural.env import N_ACTIONS

PER_MON = 7                                   # ids per Pokemon: species, ability, item, four moves
LOGIT_OFF = -1e9                              # what an illegal action gets


def _block(width):
    """A residual block: the input plus a two-layer perceptron of its normalised self."""
    return nn.ModuleList([nn.LayerNorm(width), nn.Linear(width, width), nn.Linear(width, width)])


class Net(nn.Module):
    """``forward(x, ids, mask)`` gives ``(logits, value, q)`` of a batch of observations."""

    def __init__(self, dim, n_ids, sizes, hidden=512, blocks=3, emb=(16, 16, 8, 8)):
        """
        ``sizes``: how many ids the four tables have, the unknown 0 included:
        ``(species, moves, items, abilities)``.  ``emb``: the widths of their embeddings.
        """
        super(Net, self).__init__()
        n_species, n_moves, n_items, n_abilities = sizes
        if n_ids != 12 * PER_MON + 2:
            raise ValueError('%d ids: expected 12 Pokemon of %d ids and the last two moves' % (n_ids, PER_MON))
        self.config = dict(dim=dim, n_ids=n_ids, sizes=list(sizes), hidden=hidden, blocks=blocks, emb=list(emb))
        self.mons = 12
        self.species = nn.Embedding(n_species, emb[0], padding_idx=0)
        self.ability = nn.Embedding(n_abilities, emb[3], padding_idx=0)
        self.item = nn.Embedding(n_items, emb[2], padding_idx=0)
        self.move = nn.Embedding(n_moves, emb[1], padding_idx=0)
        seen = dim + self.mons * (emb[0] + emb[3] + emb[2] + 4 * emb[1]) + 2 * emb[1]
        self.inp = nn.Linear(seen, hidden)
        self.trunk = nn.ModuleList(_block(hidden) for _ in range(blocks))
        self.norm = nn.LayerNorm(hidden)            # the trunk's output, at a scale the heads can count on
        self.policy = nn.Linear(hidden, N_ACTIONS)
        self.value = nn.Linear(hidden, 1)
        self.q = nn.Linear(hidden, N_ACTIONS)
        heads = {id(self.policy), id(self.value), id(self.q)}
        # He's weights for what feeds a ReLU.  The heads keep PyTorch's small ones: on what comes
        # out of the trunk normalised, an untrained network is then undecided -- a value well
        # inside -1..1, q and the logits near 0.  (With He's weights there the value head began
        # saturated for many a position, and a saturated tanh gets no gradient back.)
        for layer in self.modules():
            if isinstance(layer, nn.Linear) and id(layer) not in heads:
                nn.init.kaiming_normal_(layer.weight, nonlinearity='relu')
                nn.init.zeros_(layer.bias)
        for table in (self.species, self.ability, self.item, self.move):
            nn.init.normal_(table.weight, std=0.05)              # small next to the plain features
            with torch.no_grad():
                table.weight[0].zero_()

    @classmethod
    def from_tables(cls, encoder, **kwargs):
        """A network for the observations ``encoder`` makes of the data the tables hold."""
        t = tables()
        sizes = (len(t.species) + 1, len(set(t.moves.values())) + 1, len(t.items) + 1, len(t.abilities) + 1)
        return cls(encoder.dim, encoder.n_ids, sizes, **kwargs)

    def forward(self, x, ids, mask):
        """``(logits, value, q)`` of a batch: logits ``[B, 18]`` with illegal actions at ``LOGIT_OFF``,
        value ``[B]`` in -1..1, q ``[B, 18]``.  Numpy arrays are taken as they are."""
        x = torch.as_tensor(x, dtype=torch.float32)
        ids = torch.as_tensor(ids, dtype=torch.long)
        mask = torch.as_tensor(mask, dtype=torch.bool)
        mons = ids[:, :self.mons * PER_MON].view(-1, self.mons, PER_MON)
        embedded = torch.cat([self.species(mons[..., 0]), self.ability(mons[..., 1]),
                              self.item(mons[..., 2]), self.move(mons[..., 3:]).flatten(2)], dim=-1)
        last = self.move(ids[:, self.mons * PER_MON:])
        h = self.inp(torch.cat([x, embedded.flatten(1), last.flatten(1)], dim=-1))
        h = F.relu(h)
        for layer_norm, first, second in self.trunk:
            h = h + second(F.relu(first(layer_norm(h))))
        h = self.norm(h)
        return (self.policy(h).masked_fill(~mask, LOGIT_OFF),
                torch.tanh(self.value(h)).squeeze(-1), self.q(h))

    @torch.no_grad()
    def choose(self, x, ids, mask, temperature=0.0, rng=None):
        """The action to take in one observation: the best by the policy, or one drawn from the
        policy at a ``temperature`` above zero (``rng``: a ``random.Random``)."""
        logits = self.forward(x[None], ids[None], mask[None])[0][0]
        if temperature <= 0.0:
            return int(torch.argmax(logits))
        weights = torch.softmax(logits / temperature, -1).cpu().numpy()
        return (rng if rng is not None else random).choices(range(N_ACTIONS), weights)[0]

    def parameters_count(self):
        return sum(p.numel() for p in self.parameters())

    def save(self, path, meta=None):
        """The weights with what is needed to build the network again, and ``meta`` (how it was trained)."""
        torch.save({'config': self.config, 'state': self.state_dict(), 'meta': meta or {}}, path)

    @classmethod
    def load(cls, path, device='cpu'):
        """``(network, meta)`` of a checkpoint written by ``save``; ready to play, no training."""
        blob = torch.load(path, map_location=device)
        net = cls(**blob['config'])
        net.load_state_dict(blob['state'])
        net.to(device).eval()
        return net, blob.get('meta') or {}


def device_of(name='auto'):
    """``'cuda'`` when there is one and ``name`` is ``'auto'``."""
    if name == 'auto':
        return 'cuda' if torch.cuda.is_available() else 'cpu'
    return name
