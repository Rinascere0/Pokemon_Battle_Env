"""What will the foe do this turn?

A Pokemon turn is a simultaneous move: neither side sees the other's choice.
"Naive" play maximises the value of the current match-up.  A *read* maximises
the value against what the foe is going to do, so it needs a prediction.

The prediction here is a mixture of four kinds of opponent.  Each kind is a
soft-max best response computed on the simulated payoff matrix ``U`` (my value
of every pair of actions), so it follows the real incentives of the position
instead of fixed odds:

* ``wild``  hardly weighs the consequences and stays in: it attacks even when
            outmatched.  Against it the plain best attack is right.
* ``moody`` hardly weighs the consequences either, but switches its active out
            by mood, good position or bad.
* ``solid`` answers what it expects me to do: it switches a threatened mon out
            and brings in the counter that faces my active best.  This is the
            opponent a read pays against: anticipate the counter, answer that.
* ``canny`` is ``solid``, but with some probability one level deeper: it
            expects my read and pre-empts it (a "counter-read").

How much each kind is believed is learned from what the foe actually did
(:func:`explained`): every predicted action the foe revealed is evidence for
the kinds that saw it coming.  What is believed at the start and how fast that
moves is the player's temperament (:mod:`lib.genius_ai.temperament`), passed
along as ``t``.  Nothing here needs the engine; it is plain arithmetic on ``U``
with rows = my actions and columns = the foe's replies.
"""
import math

WILD, MOODY, SOLID, CANNY = 'wild', 'moody', 'solid', 'canny'
TYPES = (WILD, MOODY, SOLID, CANNY)
PRIOR = (0.3, 0.2, 0.3, 0.2)  # belief in each kind before anything was seen: on the fence between
                              # staying and switching, so nothing is read on the first turn
                              # (this is the balanced player's; see temperament.py)

# ---- tunables --------------------------------------------------------------
BETA_NAIVE = 4.0        # how sharply a sensible me is assumed to prefer its best natural action
BETA_FOE = 5.0          # how rational a thinking foe is
BETA_WILD = 0.25        # ... and a wild one
WILD_SWITCH = 0.15      # how often a wild foe switches its active out, whatever the stakes
MOODY_SWITCH = 0.4      # ... and a moody one
BETA_READ = 5.0         # how sharply my read concentrates on its best answer
CANNY_READ = 0.6        # share of a canny foe that plays the counter-read
NATURAL_SWITCH = 0.15   # chance that a foe not thinking about me switches out anyway
UNSEEN_MOVE = 0.15      # how much of a move never shown and not in the statistics a foe expects
SETUP_FLOOR = 0.10      # least likely share of the foe's boosting moves (their value is in later turns)
LEARN = 0.5             # tempering of the evidence one revealed action carries
NOISE = 0.15            # share of a random action in every opponent: one surprise proves little
FLOOR = 0.04            # no kind is ever written off
DRIFT = 0.05            # per observed action: pull back towards the prior (the foe may change)


def _norm(w):
    t = sum(w)
    return [x / t for x in w] if t > 0.0 else [1.0 / len(w)] * len(w)


def _soft(v, beta):
    top = max(v)
    return _norm([math.exp(beta * (x - top)) for x in v])


def shares(prior, sw, p_switch):
    """Moves by prior weight up to ``1 - p_switch``, switching (all targets alike) for ``p_switch``."""
    moves = sum(p for p, s in zip(prior, sw) if not s)
    n_sw = sum(1 for s in sw if s)
    out = []
    for p, s in zip(prior, sw):
        if s:
            out.append(p_switch / n_sw if n_sw else 0.0)
        else:
            out.append(p * (1.0 - p_switch) / moves if moves else 0.0)
    return out


def natural(prior, sw):
    """Replies of a foe that does not think about me at all."""
    return shares(prior, sw, NATURAL_SWITCH)


def naive_policy(U, q, vis):
    """What the foe expects me to do when I do not read it: my best natural actions as far as it knows them.

    ``vis[i]`` is how sure the foe may be that action ``i`` is available to me (a
    move never shown and not typical of the species is a surprise it does not play around).
    """
    v = [sum(p * u for p, u in zip(q, row)) for row in U]
    top = max(v)
    return _norm([x * math.exp(BETA_NAIVE * (y - top)) for x, y in zip(vis, v)])


def foe_view(U, mine):
    """The foe's expected payoff of each of its replies against my policy ``mine`` (zero sum)."""
    return [-sum(m * U[i][j] for i, m in enumerate(mine)) for j in range(len(U[0]))]


def answer(prior, sw, payoff, beta, switch_cost=0.0):
    """Soft-max best response of a foe with rationality ``beta`` to the payoffs ``payoff``."""
    top = max(payoff)
    return _norm([p * math.exp(beta * (v - top) - (switch_cost if s else 0.0))
                  for p, s, v in zip(prior, sw, payoff)])


def read(U, reply):
    """My own best answer to a predicted reply (soft)."""
    return _soft([sum(p * u for p, u in zip(reply, row)) for row in U], BETA_READ)


def floor_setup(probs, setup, sw, floor):
    """Keep a least share for the foe's boosting moves; one replayed turn shows little of their value."""
    if not setup:
        return probs
    rest = [j for j in range(len(probs)) if j not in setup]
    rest_mass = sum(probs[j] for j in rest)
    if rest_mass <= 0.0:
        return probs
    mass = sum(probs[j] for j in setup)
    need = min(floor * (1.0 - sum(probs[j] for j, s in enumerate(sw) if s)) - mass, rest_mass)
    if need <= 0.0:
        return probs
    out = list(probs)
    for j in rest:
        out[j] -= need * probs[j] / rest_mass
    for j in setup:
        out[j] += need * (probs[j] / mass if mass else 1.0 / len(setup))
    return out


def predicted(U, prior, sw, vis, setup=()):
    """``{kind: distribution over the foe's replies}`` for the three kinds of opponent.

    ``prior[j]`` is how plausible reply ``j`` is on its own (a revealed move 1.0,
    a guessed one its weight), ``sw[j]`` marks switch replies and ``setup`` the
    indices of boosting moves.
    """
    v = foe_view(U, naive_policy(U, natural(prior, sw), vis))
    solid = answer(prior, sw, v, BETA_FOE)
    counter = answer(prior, sw, foe_view(U, read(U, solid)), BETA_FOE)
    out = {
        WILD: answer(shares(prior, sw, WILD_SWITCH), sw, v, BETA_WILD),     # whatever the stakes
        MOODY: answer(shares(prior, sw, MOODY_SWITCH), sw, v, BETA_WILD),
        SOLID: solid,
        CANNY: [(1.0 - CANNY_READ) * a + CANNY_READ * b for a, b in zip(solid, counter)],
    }
    for h in out:
        out[h] = floor_setup(out[h], setup, sw, SETUP_FLOOR)
    return out


def mixture(w, dist):
    """Reply distribution of an opponent whose kind is only known up to ``w``."""
    t = sum(w)
    nB = len(dist[TYPES[0]])
    return [sum(w[k] * dist[h][j] for k, h in enumerate(TYPES)) / t for j in range(nB)]


def value(row, reply, risky, alpha):
    """Expected value of one of my actions against the predicted replies.

    A share ``alpha`` goes to the worst reply among ``risky`` (the foe's moves):
    the price of being out-read is never ignored.
    """
    exp = sum(p * u for p, u in zip(reply, row))
    worst = min((row[j] for j in risky), default=exp)
    return (1.0 - alpha) * exp + alpha * worst


def _character(t):
    """``(learn, noise, floor, drift, prior)`` of the learning player.

    ``t`` is a temperament, None the default character.
    """
    if t is None:
        return LEARN, NOISE, FLOOR, DRIFT, PRIOR
    return t.learn, t.noise, t.floor, t.drift, t.prior


def explained(w, dist, col, t=None):
    """Belief in each kind of opponent after the foe took the reply of column ``col``.

    ``col`` None means an action that was not among the predicted replies (a
    move nobody knew it had): that says nothing about *how* the foe decides,
    so nothing is learned from it.  For a predicted action every kind keeps a
    share of ``NOISE`` of doing anything (the foe is never as predictable as the
    model says), the evidence is tempered, no kind drops below ``FLOOR`` and
    every observation pulls a little towards the prior again, so a foe that
    changes its style can be re-learned.

    ``t`` is the temperament of the learning player (``learn``, ``noise``,
    ``floor``, ``drift`` and the ``prior`` it falls back to); None is the
    default character.
    """
    if col is None:
        return list(w)
    learn, noise = _character(t)[:2]
    like = [(1.0 - noise) * dist[h][col] + noise / len(dist[h]) for h in TYPES]
    return _updated(w, like, t)


def stayed(w, dist, switch_cols, t=None):
    """Belief after the foe left its active in, without seeing which move it picked.

    That is what a mon going down on the field shows: had it been switched out
    it would be sitting on the bench.  Staying in until it faints is the mark
    of an opponent that does not answer a threat, so it is the most telling
    evidence there is.  ``switch_cols`` are the columns that were switches.
    """
    noise = _character(t)[1]
    like = [(1.0 - noise) * (1.0 - sum(dist[h][j] for j in switch_cols)) + noise * 0.5
            for h in TYPES]
    return _updated(w, like, t)


def _updated(w, like, t=None):
    """Belief after evidence whose likelihood under each kind is ``like``."""
    learn, _, floor, drift, prior = _character(t)
    new = _norm([max(x, 1e-6) * l ** learn for x, l in zip(w, like)])
    new = _norm([max(x, floor) for x in new])
    return [(1.0 - drift) * x + drift * p for x, p in zip(new, prior)]
