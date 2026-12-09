"""The structured policy: one network that rates an action by what it does, not by where it sits.

``ai.neural.model.Net`` reads the whole observation as one vector and answers with eighteen weights,
one per action id.  Nothing in it says that a move is to be judged the same way wherever it sits in
its set, or that a switch is to be judged by the Pokemon that comes in and not by its place in the
team.  The diagnosis of 2026-12-08 measured what that costs: renumber only the bench of the player's
team, the position unchanged, and the best action of the old networks changes in 78% of the
decisions.  This is the policy of section 3.2 of the training plan, built so that it cannot happen:

* a move is what it is and how it stands (its nine features and its number), encoded by one encoder
  for every move; the four moves of a Pokemon are pooled as a set, with no order;
* a Pokemon is its features, its known flags, its numbers and its moves, encoded by one encoder for
  every Pokemon; the two teams together are a set of twelve;
* the twelve entities and one global token (the field, the summary of the public history, the kind of
  decision, the last moves of the two sides) go through layers of self-attention in which no token is
  told its place: the global output does not depend on the order of the entities, and the output of
  an entity moves with it;
* every action is scored by one scorer from the state and what the action does: a move by the
  Pokemon on the field, the move's own representation and the opposing active; a switch by the
  Pokemon that comes in, the one that goes out and the opposing active.

So under a renaming (``ai.neural.permutation``) the score of a switch follows its Pokemon and the
score of a move follows its slot: ``tests/test_rl_structured.py`` holds it on every kind of
decision.  Struggle, the action 0 of a Pokemon out of moves, names no slot and is given a content of its
own; the engine takes any move id as Struggle there, so every move action has it then.

It reads the ``x`` and ``ids`` of ``ai.neural.encode`` and the action mask, and answers what ``Net``
answers, ``(logits, value, q)``: it trains with ``ai/neural/train.py --arch structured``, it plays
wherever a network plays (``Net.load`` tells the two apart by the ``arch`` of a checkpoint), and its
training resumes like any other.  The first comparison of architectures reuses the visible features
there are (the plan, section 3.1): the encoder is not changed.  Its features are cut into entities
here, and that cut is the whole of the encoder (``parts``):

    per Pokemon (twelve: the player's six in team order, then the other side's): its own 90 features, none
        of which is told of a slot | known flags | the numbers of its species, item and ability | its four
        slots pooled (the nine features of each move, whether the slot is usable and can be a Z move, and
        the move's number) | how hard it hits the opposing active and how hard that active hits it | its
        role (own or foe, on the field or not)
    the global token: the 51 features of the field | the 24 of the memory | the kind of decision
        (lead, turn, replacement, a switch forced inside a turn: read off the features and the mask)
        | the numbers of the last moves of the two sides

Known flags.  The encoder fills what a seat is not told with a mean (``ai.neural.encode.MAPPING``):
how long a foe sleeps, the count of a volatile status of which it is told only the flag; and the max
HP and HP of a foe are estimates.  A flag per such value says whether it is the truth or a fill (the
plan, section 3.1): whether the HP is known, whether the turns of the status are told, and for each
volatile status whether its count is told.  What was explicit already stays as it is (the ability
known, the item known or gone, the stats known, each move revealed).  ``flags=False`` leaves the new
ones out: that is the ablation.  No place of a team and no slot of a set is an input anywhere.

Ablations.  Four switches take one of the ideas out.  The default of each is the network above, and a checkpoint
made before they existed has them by default:

* ``moves='ordered'``: the four slots of a set are not pooled as a set; their representations are concatenated
  in the order of the slots, so a Pokemon depends on that order;
* ``entity='summary'``: a Pokemon attends to the global token only and the global token to every token (a mask
  on the attention; the parameters are the default's);
* ``scorer='flat'``: the eighteen actions are not scored one by one from what each does; two heads read one
  hidden layer of the state alone, widened to the parameters of the scorer (an action is then known by its
  number only);
* ``flags=False``: the known flags are not inputs.

``ai/neural/train.py`` has ``--structured-moves``, ``--structured-entity``, ``--structured-scorer`` and
``--structured-flags`` for them.  ``tests/test_rl_structured_ablations.py`` holds what each switch changes,
what it leaves, and that the defaults are the network it was.
"""
import torch
from torch import nn
from torch.nn import functional as F

from ai.neural import encode
from ai.neural.encode import MOVE_FEATS, STATUSES, VSTATUS
from ai.neural.env import N_ACTIONS, SWITCH
from ai.neural.model import LOGIT_OFF, Net, grown_tables

PLACES, SLOTS = 6, 4
PER_MON = 7                                   # ids per Pokemon: species, ability, item, four moves
MON = encode.MON_FEATS

# where every part of a Pokemon's block of ``x`` begins, and how wide it is (``Encoder.LAYOUT``)
_WIDTHS = (('base', 6), ('maxhp', 2), ('types', len(encode.TYPES)), ('ability_known', 1), ('item_known', 1),
           ('item_gone', 1), ('hp', 1), ('stats', 5), ('stats_known', 1), ('gender', 2), ('weight', 1), ('level', 1),
           ('status', len(STATUSES)), ('status_turns', 1), ('stages', len(encode.STAGES)), ('vstatus', len(VSTATUS)),
           ('alive', 1), ('on_field', 1), ('can_switch', 1), ('can_mega', 1), ('usable', SLOTS), ('canz', SLOTS),
           ('moves', SLOTS * MOVE_FEATS), ('turns', 1), ('entries', 1))
AT = {}
_width = 0
for _name, _size in _WIDTHS:
    AT[_name] = _width
    _width += _size
assert _width == MON and (AT['alive'], AT['usable'], AT['moves']) == (84, 88, 96), 'the layout of a Pokemon moved'

SUMMARY_AT = 2 * PLACES * MON                 # how hard each Pokemon hits the other side's active, and is hit by it
FIELD_AT = SUMMARY_AT + encode.SUMMARY_FEATS
MEM_AT = FIELD_AT + encode.FIELD_FEATS
assert MEM_AT + encode.MEM_FEATS == encode.Encoder.DIM, 'the layout of the features moved'

# What the encoder tells of the moves of a Pokemon sits in its block in the order of the slots (whether each
# is usable and can be a Z move, and the nine features of each): none of it belongs to the Pokemon's own
# features, every bit of it to its slot.
SLOT_FEATS = MOVE_FEATS + 2                   # a slot: the nine features of its move, whether it is usable, whether a Z move
PLAIN = AT['usable'] + (MON - AT['moves'] - SLOTS * MOVE_FEATS)      # what is left of a block: 90 features

FLAGS = 2 + len(VSTATUS)                      # HP known | turns of the status told | the count of each status told
ROLES = 4                                     # on the field or on the bench, of the player's side or the other's
KINDS = ('lead', 'turn', 'replace', 'forced')  # the codes of ``ai.neural.decisions``
MARKS = (0,) * SLOTS + (1,) * SLOTS + (2,) * SLOTS + (3,) * PLACES      # a move, a Mega move, a Z move, a switch
TOLD = [float(name in encode.COUNTED) for name in VSTATUS]              # of a foe: the count of these is told
ASLEEP = AT['status'] + STATUSES.index('slp')
MOVES, ENTITIES, SCORERS = ('pooled', 'ordered'), ('full', 'summary'), ('structured', 'flat')   # the ablation switches


def scorer_size(width, emb):
    """The parameters of the scorer: its shared layer (the state, who acts, what it does, against whom, the kind of
    action) and its two heads."""
    return (4 * width + emb) * 2 * width + 2 * width + 2 * (2 * width + 1)


def flat_width(width, emb):
    """The hidden width at which ``scorer='flat'`` has about as many parameters as the scorer has: a layer from
    the state, and two heads of ``N_ACTIONS``."""
    return max(1, round((scorer_size(width, emb) - 2 * N_ACTIONS) / (width + 1 + 2 * N_ACTIONS)))


def _sight():
    """``float[13, 13]``: what the attention adds to its scores under ``entity='summary'`` -- 0 where a token may
    look, -inf where it may not.  Given as numbers: ``nn.MultiheadAttention`` reads a boolean mask as ``True`` =
    not allowed to look, the other way round from ``scaled_dot_product_attention``.  The global token (the row 0)
    sees every token; a Pokemon sees the global token only.  No row is all -inf."""
    allowed = torch.ones(2 * PLACES + 1, 2 * PLACES + 1, dtype=torch.bool)
    allowed[1:, 1:] = False
    return torch.zeros_like(allowed, dtype=torch.float32).masked_fill(~allowed, float('-inf'))


def _mon(x):
    """The blocks of the twelve Pokemon of the features ``x`` ``[B, dim]``: ``float[B, 12, MON]``."""
    x = torch.as_tensor(x, dtype=torch.float32)
    return x[:, :SUMMARY_AT].reshape(x.shape[0], 2 * PLACES, MON)


def kinds(x, mask):
    """``int64[B]``: the kind of each decision (the codes of ``KINDS``), read off the features and the mask.

    No Pokemon of the player's on the field is the lead; the one on the field dead, the replacement
    after a faint; the one on the field alive and no move to choose, a switch the engine forces inside
    a turn; anything else is a turn.
    """
    mon = _mon(x)
    on = mon[:, :PLACES, AT['on_field']] > 0.5
    has = on.any(dim=1)
    alive = torch.gather(mon[:, :PLACES, AT['alive']], 1, on.long().argmax(dim=1)[:, None]).squeeze(1) > 0.5
    no_move = ~torch.as_tensor(mask, dtype=torch.bool)[:, :SWITCH].any(dim=1)
    code = torch.ones_like(has, dtype=torch.long)
    for where, number in ((no_move, 3), (has & ~alive, 2), (~has, 0)):
        code = torch.where(where, torch.full_like(code, number), code)
    return code


def known_flags(mon):
    """``float[B, 12, FLAGS]``: for every Pokemon whether its HP is known, whether the turns of its status are
    told, and for each volatile status whether its count is told.  All true for the player's own Pokemon; for the
    other side's, not the HP, not the turns while it sleeps, not a status of which only the flag is told (the
    encoder fills those with a mean: ``ai.neural.encode``)."""
    batch = mon.shape[0]
    own = (torch.arange(2 * PLACES, device=mon.device) < PLACES).expand(batch, -1)
    asleep = mon[..., ASLEEP] > 0.5
    told = torch.tensor(TOLD, device=mon.device).expand(batch, 2 * PLACES, -1)
    return torch.cat([own[..., None].to(mon.dtype), (own | ~asleep)[..., None].to(mon.dtype),
                      torch.where(own[..., None], torch.ones_like(told), told)], dim=-1)


def parts(x, ids, mask):
    """What ``StructuredNet.forward`` is built from, cut out of the features ``x`` ``[B, dim]``, the numbers
    ``ids`` ``[B, 86]`` and the mask ``[B, 18]`` of a batch.  A dictionary of tensors, by name:

    ``mon`` ``[B, 12, 90]``: a Pokemon's own features, without what is told of its slots; ``known`` ``[B, 12, FLAGS]``;
    ``species``, ``ability``, ``item`` ``[B, 12]``; ``moves`` ``[B, 12, 4]`` (the numbers of its slots) and
    ``move_x`` ``[B, 12, 4, 11]`` (what is told of each slot: its move's nine features, whether it is usable,
    whether it can be a Z move); ``summary`` ``[B, 12, 2]`` (how hard it hits the opposing active, how hard that
    active hits it); ``role`` ``[B, 12, 4]``; ``field`` ``[B, 51]``; ``memory`` ``[B, 24]``; ``last_move`` ``[B, 2]``;
    ``active`` and ``foe_active`` ``[B]`` (where the actives are among the twelve, 0 and 6 when there is none);
    ``has_active`` and ``has_foe_active`` ``[B]`` (bool); ``struggle`` ``[B]`` (the player's active is out of
    moves); ``kind`` ``[B]`` and ``kind_x`` ``[B, 4]``.
    """
    x = torch.as_tensor(x, dtype=torch.float32)
    ids = torch.as_tensor(ids, dtype=torch.long)
    mask = torch.as_tensor(mask, dtype=torch.bool)
    batch = x.shape[0]
    mon = x[:, :SUMMARY_AT].reshape(batch, 2 * PLACES, MON)
    told = mon[..., AT['usable']:AT['moves']].reshape(batch, 2 * PLACES, 2, SLOTS)        # usable, can Z: by slot
    moves = mon[..., AT['moves']:AT['moves'] + SLOTS * MOVE_FEATS].reshape(batch, 2 * PLACES, SLOTS, MOVE_FEATS)
    slots = torch.cat([moves, told.transpose(2, 3)], dim=-1)                            # [B, 12, 4, SLOT_FEATS]
    plain = torch.cat([mon[..., :AT['usable']], mon[..., AT['moves'] + SLOTS * MOVE_FEATS:]], dim=-1)
    whole = x[:, SUMMARY_AT:FIELD_AT].reshape(batch, 4, PLACES)      # how hard each hits the other active, and is hit
    summary = torch.cat([whole[:, 0:2].transpose(1, 2), whole[:, 2:4].transpose(1, 2)], dim=1)     # [B, 12, 2]
    on = mon[..., AT['on_field']] > 0.5
    own = (torch.arange(2 * PLACES, device=x.device) < PLACES).expand(batch, -1)
    role = torch.stack([own & on, own & ~on, ~own & on, ~own & ~on], dim=-1).to(x.dtype)          # [B, 12, 4]
    mine, theirs = on[:, :PLACES], on[:, PLACES:]
    has, theirs_has = mine.any(dim=1), theirs.any(dim=1)
    active, foe_active = mine.long().argmax(dim=1), theirs.long().argmax(dim=1) + PLACES
    usable = torch.gather(slots[:, :PLACES, :, MOVE_FEATS], 1, active[:, None, None].expand(-1, 1, SLOTS)).squeeze(1)
    numbers = ids[:, :2 * PLACES * PER_MON].reshape(batch, 2 * PLACES, PER_MON)
    code = kinds(x, mask)
    return dict(mon=plain, known=known_flags(mon), summary=summary, role=role,
                species=numbers[..., 0], ability=numbers[..., 1], item=numbers[..., 2], moves=numbers[..., 3:],
                move_x=slots, field=x[:, FIELD_AT:MEM_AT], memory=x[:, MEM_AT:], last_move=ids[:, 2 * PLACES * PER_MON:],
                active=active, foe_active=foe_active, has_active=has, has_foe_active=theirs_has,
                struggle=has & ~(usable > 0.5).any(dim=1), kind=code, kind_x=F.one_hot(code, len(KINDS)).to(x.dtype))


class _Layer(nn.Module):
    """One layer of self-attention over a set: every token looks at every token, and no token is told its place.
    ``sight`` (``float[L, L]``, added to the scores: ``_sight``) narrows that to what each token may see."""

    def __init__(self, width, heads):
        super(_Layer, self).__init__()
        self.norm = nn.ModuleList([nn.LayerNorm(width), nn.LayerNorm(width)])
        self.attention = nn.MultiheadAttention(width, heads, batch_first=True)
        self.ff = nn.ModuleList([nn.Linear(width, 4 * width), nn.Linear(4 * width, width)])

    def forward(self, tokens, sight=None):
        asked = self.norm[0](tokens)
        tokens = tokens + self.attention(asked, asked, asked, attn_mask=sight, need_weights=False)[0]
        return tokens + self.ff[1](F.relu(self.ff[0](self.norm[1](tokens))))


class StructuredNet(Net):
    """``forward(x, ids, mask)`` gives ``(logits, value, q)`` of a batch, as ``Net`` does (see the module).
    ``save``, ``choose`` and ``parameters_count`` are ``Net``'s."""

    ARCH = 'structured'                       # what the ``arch`` of its checkpoints says

    def __init__(self, dim, n_ids, sizes, width=192, layers=3, heads=4, move_width=96, emb=(16, 16, 8, 8), flags=True,
                 moves='pooled', entity='full', scorer='structured'):
        """``sizes`` and ``emb`` are what ``Net`` takes: the lengths of the four tables, the unknown 0 included, and
        the widths of their embeddings ``(species, move, item, ability)``.  ``width`` is the width of every
        representation; ``layers`` of attention of ``heads`` heads over the twelve Pokemon and the global token;
        ``move_width`` the width of a move's own representation; ``flags``: the known flags are inputs.
        ``moves``, ``entity`` and ``scorer`` are the ablation switches of the module (``MOVES``, ``ENTITIES``,
        ``SCORERS``).
        """
        nn.Module.__init__(self)
        if dim != encode.Encoder.DIM or n_ids != 2 * PLACES * PER_MON + 2:
            raise ValueError('%d features and %d ids: expected the layout of ai.neural.encode' % (dim, n_ids))
        if width % heads or layers < 1:
            raise ValueError('%d places do not split into %d heads, and there must be a layer' % (width, heads))
        if moves not in MOVES or entity not in ENTITIES or scorer not in SCORERS:
            raise ValueError('moves %r, entity %r, scorer %r: expected one of %s, %s, %s' % (moves, entity, scorer, MOVES, ENTITIES, SCORERS))
        n_species, n_moves, n_items, n_abilities = sizes
        self.config = dict(arch=self.ARCH, dim=dim, n_ids=n_ids, sizes=list(sizes), width=width, layers=layers, heads=heads,
                           move_width=move_width, emb=list(emb), flags=bool(flags), moves=moves, entity=entity, scorer=scorer)
        self.width, self.flags = width, bool(flags)
        self.moves, self.entity, self.scorer = moves, entity, scorer
        flat = scorer == 'flat'                               # the eighteen actions from the state alone: nothing tells what one does
        self.species = nn.Embedding(n_species, emb[0], padding_idx=0)
        self.ability = nn.Embedding(n_abilities, emb[3], padding_idx=0)
        self.item = nn.Embedding(n_items, emb[2], padding_idx=0)
        self.move = nn.Embedding(n_moves, emb[1], padding_idx=0)
        if not flat:
            self.kinds = nn.Embedding(len(set(MARKS)), emb[1])   # what an action is: a move, a Mega move, a Z move, a switch
            self.struggle = nn.Embedding(1, width)               # what Struggle does, which is no move of the set
            self.register_buffer('marks', torch.tensor(MARKS), persistent=False)
        # a slot: the nine features of its move, whether it is usable and can be a Z move, and the move's number;
        # a set of slots: its mean and its best, or under ``moves='ordered'`` the four in the order of the slots
        set_width = (SLOTS if moves == 'ordered' else 2) * move_width
        self.move_in = nn.Linear(SLOT_FEATS + emb[1], move_width)
        self.move_out = nn.Linear(move_width, move_width)
        self.move_set = nn.LayerNorm(set_width)
        if not flat:
            self.move_to = nn.Linear(move_width, width)        # a move's own representation, the width of the others
            self.move_own = nn.LayerNorm(width)
        # a Pokemon
        seen = PLAIN + (FLAGS if flags else 0) + emb[0] + emb[2] + emb[3] + set_width + 2 + ROLES
        self.mon_in = nn.Linear(seen, 3 * width // 2)
        self.mon_out = nn.Linear(3 * width // 2, width)
        # the global token, and the layers every token goes through
        self.field_in = nn.Linear(encode.FIELD_FEATS + encode.MEM_FEATS + len(KINDS) + 2 * emb[1], width)
        self.layers = nn.ModuleList(_Layer(width, heads) for _ in range(layers))
        self.norm = nn.LayerNorm(width)                          # the output, at a scale the heads can count on
        if entity == 'summary':
            self.register_buffer('sight', _sight(), persistent=False)
        # the eighteen actions.  One scorer from the state and what an action does: who acts, what it does, against
        # whom, and what kind of action.  Or (``scorer='flat'``) two heads on one hidden layer of the state.
        if flat:
            self.flat_in = nn.Linear(width, flat_width(width, emb[1]))
            self.policy = nn.Linear(self.flat_in.out_features, N_ACTIONS)
            self.q = nn.Linear(self.flat_in.out_features, N_ACTIONS)
        else:
            self.score_in = nn.Linear(4 * width + emb[1], 2 * width)
            self.policy = nn.Linear(2 * width, 1)
            self.q = nn.Linear(2 * width, 1)
        self.value = nn.Linear(width, 1)
        # He's weights for what feeds a ReLU; the heads keep PyTorch's small ones, so that an untrained
        # network is undecided (as in ``Net``); the attention keeps what PyTorch gives it.
        fed = [self.move_in, self.move_out] + ([] if flat else [self.move_to]) + [
            self.mon_in, self.mon_out, self.field_in, self.flat_in if flat else self.score_in]
        for layer in fed:
            nn.init.kaiming_normal_(layer.weight, nonlinearity='relu')
            nn.init.zeros_(layer.bias)
        for table in (self.species, self.ability, self.item, self.move):
            nn.init.normal_(table.weight, std=0.05)              # small next to the plain features
            with torch.no_grad():
                table.weight[0].zero_()                          # the unknown name: no embedding
        if not flat:
            for table in (self.kinds, self.struggle):            # every row is a meaning of its own
                nn.init.normal_(table.weight, std=1.0)
        with torch.no_grad():                                   # the value begins well inside -1..1, wherever it looks
            self.value.weight.mul_(0.5)

    @classmethod
    def from_encoder(cls, encoder, **options):
        """A network for the observations ``encoder`` makes, with a row for every number there is."""
        return cls(encoder.dim, encoder.n_ids, cls.sizes_now(), **options)

    @classmethod
    def from_config(cls, config, sizes=None):
        """The network a checkpoint's ``config`` describes, not yet given its weights, with ``sizes`` (default: the
        numbers of today) where those are longer than the checkpoint's tables."""
        sizes = [max(now, had) for now, had in zip(sizes or cls.sizes_now(), config['sizes'])]
        return cls(config['dim'], config['n_ids'], sizes, width=config['width'], layers=config['layers'],
                   heads=config['heads'], move_width=config['move_width'], emb=config['emb'],
                   flags=config.get('flags', True), moves=config.get('moves', MOVES[0]),
                   entity=config.get('entity', ENTITIES[0]), scorer=config.get('scorer', SCORERS[0]))

    @classmethod
    def load_blob(cls, blob, device='cpu', sizes=None):
        """``(network, meta)`` of a checkpoint already read (what ``Net.load`` answers)."""
        net = cls.from_config(blob['config'], sizes)
        net.load_state_dict(grown_tables(blob['state'], blob['config']['sizes'], net.config['sizes']))
        return net.to(device).eval(), blob.get('meta') or {}

    @classmethod
    def load(cls, path, device='cpu', sizes=None):
        """``(network, meta)`` of a checkpoint written by ``save``; ready to play, no training.  A checkpoint saved
        when the tables were shorter is grown to them, as ``Net.load`` grows one."""
        return cls.load_blob(torch.load(path, map_location=device), device, sizes)

    def forward(self, x, ids, mask):
        """``(logits, value, q)`` of a batch: logits ``[B, 18]`` with illegal actions at ``LOGIT_OFF``,
        value ``[B]`` in -1..1, q ``[B, 18]``.  Numpy arrays are taken as they are."""
        p = parts(x, ids, mask)
        batch, width = p['mon'].shape[0], self.width
        rows = torch.arange(batch, device=p['mon'].device)
        mask = torch.as_tensor(mask, dtype=torch.bool)
        # every move, and the set of moves of every Pokemon
        move = self.move_out(F.relu(self.move_in(torch.cat([p['move_x'], self.move(p['moves'])], dim=-1))))
        if self.moves == 'ordered':                            # the four slots where they sit, not a set
            pooled = self.move_set(move.flatten(2))
        else:
            pooled = self.move_set(torch.cat([move.mean(dim=2), move.amax(dim=2)], dim=-1))
        # every Pokemon by one encoder, the global token, and the layers they go through together
        plain = [p['mon']] + ([p['known']] if self.flags else []) + [
            self.species(p['species']), self.item(p['item']), self.ability(p['ability']), pooled, p['summary'], p['role']]
        entity = self.mon_out(F.relu(self.mon_in(torch.cat(plain, dim=-1))))
        globe = self.field_in(torch.cat([p['field'], p['memory'], p['kind_x'],
                                         self.move(p['last_move']).flatten(1)], dim=-1))
        tokens = torch.cat([globe[:, None], entity], dim=1)
        sight = self.sight if self.entity == 'summary' else None   # a Pokemon sees the global token only
        for layer in self.layers:
            tokens = layer(tokens, sight)
        tokens = self.norm(tokens)
        state, entity = tokens[:, 0], tokens[:, 1:]
        if self.scorer == 'flat':                              # every action by its number, from the state
            hidden = F.relu(self.flat_in(state))
            return (self.policy(hidden).masked_fill(~mask, LOGIT_OFF),
                    torch.tanh(self.value(state)).squeeze(-1), self.q(hidden))
        active = entity[rows, p['active']] * p['has_active'][:, None].to(entity.dtype)     # nothing on the field: zeros
        against = entity[rows, p['foe_active']] * p['has_foe_active'][:, None].to(entity.dtype)
        # what each of the eighteen actions does.  A move: its own representation, the same whether it is
        # taken as it is, as a Mega move or as a Z move (the mark tells which).  A Pokemon out of moves acts
        # Struggle whatever move id it is given (only the 0 is legal): every move action is Struggle then, and
        # names no slot, so they all get that content.  A switch: the Pokemon that goes out (zeros at the lead).
        n_move = 3 * SLOTS
        own = self.move_own(self.move_to(move[rows, p['active']]))                # [B, 4, width]
        own = own * p['has_active'][:, None, None].to(own.dtype)                  # nothing on the field: no move either
        out_of_moves = self.move_own(self.struggle.weight[0])[None, None].expand(batch, SLOTS, width)
        own = torch.where(p['struggle'][:, None, None], out_of_moves, own)
        every = own[:, None].expand(batch, 3, SLOTS, width).reshape(batch, n_move, width)   # the same move, three ways
        what = torch.cat([every, active[:, None].expand(batch, PLACES, width)], dim=1)      # [B, 18, width]
        # who acts: the Pokemon on the field for a move, the one that comes in for a switch
        who = torch.cat([active[:, None].expand(batch, n_move, width), entity[:, :PLACES]], dim=1)
        against = against[:, None].expand(batch, N_ACTIONS, width)
        marks = self.kinds.weight[self.marks][None].expand(batch, -1, -1)
        scored = F.relu(self.score_in(torch.cat(
            [state[:, None].expand(batch, N_ACTIONS, width), who, what, against, marks], dim=-1)))
        return (self.policy(scored).squeeze(-1).masked_fill(~mask, LOGIT_OFF),
                torch.tanh(self.value(state)).squeeze(-1), self.q(scored).squeeze(-1))
