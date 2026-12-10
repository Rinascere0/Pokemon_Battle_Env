"""Recorded games as the network sees them: the arrays an imitation run trains on.

``Decisions.from_records`` replays every recorded game (``ai.neural.record``) and
takes down, for every decision of the players to learn from, what that player
saw and what it did:

    x        float16 [N, dim]  the features of the observation (``ai.neural.encode``)
    ids      int64   [N, 86]   what is on the field, for the embedding tables
    mask     bool    [N, 18]   the legal actions
    action   int64   [N]       what the player did
    q        float32 [N, 18]   how a strategy AI rated every candidate (NaN where it did not)
    value    float32 [N]       what it expected from the action it took (NaN where it did not)
    z        float32 [N]       how the game went for the player: +1, -1, or 0
    kind     int8    [N]       0 lead, 1 turn, 2 replacement, 3 switch forced in a turn
    game     int32   [N]       which recorded game
    step     int16   [N]       how many decisions the player had taken before, in that game
    seat     int8    [N]       which side the player was (0 or 1)

The features are made here, not stored with the games: the engine replays a
game exactly, so they are always the ones the current encoder makes.

A ``Decisions`` holds these arrays, or it is a *view*: the rows of some games of
another one, taken from it as they are asked for and not copied -- how a
training reads the games of a file that other trainings read at the same time
(``ai.neural.training_state.Store``).
"""
import numpy as np

from ai.neural.record import replay_labels
from ai.neural.encode import Encoder, Memory
from ai.neural.env import DECIDED, N_ACTIONS, TIMEOUT, since

FIELDS = ('x', 'ids', 'mask', 'action', 'q', 'value', 'z', 'kind', 'game', 'step', 'seat')


def rows_of(starts, lengths):
    """``starts[0] .. starts[0] + lengths[0] - 1``, then the rows of the next start, and so on."""
    position = np.arange(int(lengths.sum()), dtype=np.int64)
    return position + np.repeat(starts - (np.cumsum(lengths) - lengths), lengths)


def named(n, index):
    """What ``numpy.arange(n)[index]`` is -- the row numbers a slice, a mask or numbers name -- made without
    making ``arange(n)``: over a file of twenty million decisions that array was the dearer half of a batch."""
    if isinstance(index, slice):
        return np.arange(*index.indices(n))
    if isinstance(index, (int, np.integer)):
        return int(index)
    index = np.asarray(index)
    if index.dtype == bool:
        return np.flatnonzero(index)
    return index if len(index) else np.zeros(0, dtype=np.int64)


class Decisions:
    """The decisions of recorded games in arrays (see the module)."""

    def __init__(self, arrays, games):
        self.games = games                        # per game: (sides, winner or None, outcome)
        n = len(arrays['action'])
        for name in FIELDS[1:]:
            if len(arrays[name]) != n:
                raise ValueError('%s has %d rows, the actions %d' % (name, len(arrays[name]), n))
        self.n = n
        self.source = None                        # the store a view takes its rows from; None when the arrays are its own
        self.__dict__.update(arrays)

    def __len__(self):
        return self.n

    @classmethod
    def view(cls, source, games, rows, own_game):
        """A ``Decisions`` that holds no array: the rows ``rows`` of ``source`` (which answers ``column``), which
        are the games ``games`` one after another -- what ``from_records`` gives for those games alone, the game
        numbers (``own_game``) too.  The rows are taken from ``source`` when they are asked for."""
        self = cls.__new__(cls)
        self.games, self.n, self.source, self.rows, self.own_game = list(games), len(rows), source, rows, own_game
        return self

    def column(self, name, index=slice(None)):
        """Rows ``index`` of the field ``name``, as an array: a view answers with its rows of the source."""
        if self.source is None:
            return getattr(self, name)[index]
        index = named(self.n, index)
        if name == 'game':
            return self.own_game[index]
        return self.source.column(name, self.rows[index])

    @classmethod
    def from_records(cls, records, encoder=None, teachers=None, kinds=None):
        """The decisions of the recorded games that can be replayed.

        ``teachers``: learn only from the sides that played one of these specs
        (default: from every side).  ``kinds``: only these kinds of decision, by
        their code (default: all).
        """
        encoder = encoder or Encoder()
        rows = dict((name, []) for name in FIELDS)
        games, dropped = [], [0, 0]                 # decisions, and candidates, left out for being illegal
        for index, record in enumerate(records):
            if record.get('outcome') not in (DECIDED, TIMEOUT):
                continue
            games.append((list(record['sides']), record['winner'], record['outcome']))
            cursor, taken = (0, 0), [0, 0]
            memories = [Memory(0), Memory(1)]

            def visit(env, pid, kind, label, record=record, index=index):
                nonlocal cursor
                events, cursor = since(env.log, cursor)
                if events:
                    for memory in memories:
                        memory.feed(events)
                taken[pid] += 1
                if teachers is not None and record['sides'][pid] not in teachers:
                    return
                code, action, options, value = label
                if kinds is not None and code not in kinds:
                    return
                state = env.state(pid)
                mask = env.action_mask(pid)
                if not mask[action]:               # cannot happen unless the engine changed: leave it out
                    dropped[0] += 1
                    return
                x, ids = encoder.encode(state, memories[pid])
                q = np.full(N_ACTIONS, np.nan, dtype=np.float32)
                for aid, score in options or ():
                    if mask[aid]:
                        q[aid] = score
                    else:
                        dropped[1] += 1
                winner = record['winner']
                rows['x'].append(x.astype(np.float16))
                rows['ids'].append(ids.astype(np.int64))
                rows['mask'].append(mask)
                rows['action'].append(action)
                rows['q'].append(q)
                rows['value'].append(np.nan if value is None else value)
                rows['z'].append(0.0 if winner is None else 1.0 if winner == pid else -1.0)
                rows['kind'].append(code)
                rows['game'].append(len(games) - 1)
                rows['step'].append(taken[pid] - 1)
                rows['seat'].append(pid)

            replay_labels(record, visit)
        if dropped != [0, 0]:
            print('left out: %d decisions and %d candidates that were not legal on replay' % tuple(dropped))
        arrays = {
            'x': (np.stack(rows['x']) if rows['x'] else np.zeros((0, encoder.dim), dtype=np.float16)),
            'ids': (np.stack(rows['ids']) if rows['ids'] else np.zeros((0, encoder.n_ids), dtype=np.int64)),
            'mask': (np.stack(rows['mask']) if rows['mask'] else np.zeros((0, N_ACTIONS), dtype=bool)),
            'action': np.array(rows['action'], dtype=np.int64),
            'q': (np.stack(rows['q']) if rows['q'] else np.zeros((0, N_ACTIONS), dtype=np.float32)),
            'value': np.array(rows['value'], dtype=np.float32),
            'z': np.array(rows['z'], dtype=np.float32),
            'kind': np.array(rows['kind'], dtype=np.int8),
            'game': np.array(rows['game'], dtype=np.int32),
            'step': np.array(rows['step'], dtype=np.int16),
            'seat': np.array(rows['seat'], dtype=np.int8),
        }
        return cls(arrays, games)

    @classmethod
    def concat(cls, parts):
        """Several ``Decisions`` in one: the games are numbered on from one another."""
        parts = [part for part in parts if len(part)]
        if not parts:
            raise ValueError('nothing to concatenate')
        games = []
        for part in parts:
            games += part.games
        return cls(dict((name, np.concatenate([part.column(name) for part in parts])) for name in FIELDS), games)

    def which(self, code):
        """The rows of the decisions of kind ``code``."""
        return np.flatnonzero(self.column('kind') == code)

    def batch(self, index, soft=0.0, tau=0.1, q_scale=3.0):
        """Rows ``index`` as the network is trained on them, numpy arrays.

        ``pi`` is what the policy is taught: the action taken, or with ``soft``
        that mixed with a draw from the candidates by their scores (``tau`` the
        sharpness, in those scores).  ``q`` and ``value`` are the scores
        squashed to -1..1, ``tanh(score / q_scale)``: a position is worth a
        Pokemon or two either way, a won or lost game some thirty.  Where no
        score was given ``q`` is 0, and ``has_q`` tells.
        """
        index = named(self.n, index)             # slices and masks become row numbers
        action, mask, q = self.column('action', index), self.column('mask', index), self.column('q', index)
        pi = np.zeros((len(index), N_ACTIONS), dtype=np.float32)
        pi[np.arange(len(index)), action] = 1.0
        known = ~np.isnan(q)
        scored = known.any(axis=1)              # the decisions on which the candidates were scored
        if soft > 0.0 and scored.any():          # only there: elsewhere there is nothing to weigh
            scores = np.where(known[scored], q[scored], -1e9) / tau
            scores -= scores.max(axis=1, keepdims=True)
            weights = np.exp(scores) * known[scored]
            weights /= weights.sum(axis=1, keepdims=True)
            pi[scored] = (1.0 - soft) * pi[scored] + soft * weights
        return {'x': self.column('x', index).astype(np.float32), 'ids': self.column('ids', index), 'mask': mask, 'pi': pi,
                'q': np.where(known, np.tanh(q / q_scale), 0.0), 'has_q': known,
                'value': np.tanh(self.column('value', index) / q_scale), 'z': self.column('z', index),
                'kind': self.column('kind', index),
                'action': action}

    def summary(self):
        """A few lines on what is in it."""
        out = ['%d decisions in %d games' % (self.n, len(self.games))]
        kind, q = self.column('kind'), self.column('q')
        names = ('lead', 'turn', 'replacement', 'forced switch')
        for code, name in enumerate(names):
            rows = np.flatnonzero(kind == code)
            if len(rows):
                out.append('  %-14s %7d' % (name, len(rows)))
        known = ~np.isnan(q)
        if known.any():
            scores = q[known]
            out.append('  scored decisions %d; candidate scores: mean %.2f, 10%% %.2f, 90%% %.2f' % (
                int(known.any(axis=1).sum()), scores.mean(), np.percentile(scores, 10), np.percentile(scores, 90)))
        value = self.column('value')
        if not np.isnan(value).all():
            out.append('  expected value of the action taken: mean %.2f, std %.2f' % (np.nanmean(value), np.nanstd(value)))
        z = self.column('z')
        out.append('  outcomes: %d wins, %d losses, %d undecided' % (
            int((z > 0).sum()), int((z < 0).sum()), int((z == 0).sum())))
        return '\n'.join(out)
