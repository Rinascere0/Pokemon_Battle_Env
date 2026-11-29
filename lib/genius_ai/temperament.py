"""A player's character: the constants of the reading AI that do not change with the opponent.

How sure a player has to be before it reads, what it expects of an opponent it
has not seen, how fast it learns, how predictable it keeps: none of that is
skill, it is temperament.  Every :class:`lib.genius_ai.brain.GeniusAI` carries
one, fixed for the whole game.  ``balanced`` is the character of
``GeniusPlayer``; the other presets are the players of the league
(``tools/ai_league.py``):

=============  ========================================================================
name           character
=============  ========================================================================
``balanced``   on the fence at the start; reads once it has seen what the foe is like
``gambler``    expects a sensible opponent from the first turn and reads at the first chance
``steady``     reads only where the read is worth a lot more than the plain play
``fox``        expects to be read, and keeps its own play unpredictable
``chameleon``  has no expectations, but has the foe's number after a few moves
=============  ========================================================================

A *read* is any play other than the straight one: the best play against a foe
that stays in and attacks.  A temperament says when such a play is made
(``read_hurdle``, ``alpha``), what the foe is taken to be at the start
(``prior``), how the belief moves (``learn``, ``noise``, ``drift``, ``floor``)
and how the choice among near-equal plays is drawn (``mix``).
"""
from lib.genius_ai import belief as bl

MIX_FROM = 0.3           # belief in a counter-reading foe from which on the mixing widens


class Temperament(object):
    name = 'balanced'
    # belief in each kind of opponent (wild, moody, solid, canny) before anything was seen,
    # and what every observation pulls the belief back towards a little
    prior = bl.PRIOR
    # how much more a read has to be worth than the straight play to be made: above 0 only
    # the clear reads, below 0 every read is paid a bonus
    read_hurdle = 0.0
    # (least, most) share of the foe's worst move in a score: most while the foe's kind is
    # unknown, least once it is known
    alpha = (0.05, 0.35)
    # (margin, sharpness, widening): plays this close to the best are mixed at random, by
    # ``sharpness``; the margin grows by ``widening`` once the foe looks like a counter-reader
    mix = (0.012, 0.006, 0.03)
    # tempering of one revealed action as evidence (1.0: taken at face value, 0.5: its square root)
    learn = bl.LEARN
    # share of a random action in every opponent: one surprise proves little
    noise = bl.NOISE
    # no kind of opponent is ever written off
    floor = bl.FLOOR
    # per observed action: pull back towards the prior (the foe may change its style)
    drift = bl.DRIFT
    # whether the second look is taken (one more turn replayed from the pairs that matter)
    deep = True

    _FIELDS = ('prior', 'read_hurdle', 'alpha', 'mix', 'learn', 'noise', 'floor', 'drift', 'deep')

    def __init__(self, name=None, **character):
        """A copy of this character under ``name``, with the attributes in ``character`` replaced."""
        self.name = name or type(self).name
        for key, value in character.items():
            if key not in self._FIELDS:
                raise TypeError('unknown trait of a temperament: %r (known: %s)'
                                % (key, ', '.join(self._FIELDS)))
            setattr(self, key, tuple(value) if isinstance(value, list) else value)
        self.check()

    def check(self):
        """Raise ``ValueError`` if the character can not be played with."""
        if len(self.prior) != len(bl.TYPES) or min(self.prior) < 0.0 or abs(sum(self.prior) - 1.0) > 1e-6:
            raise ValueError('prior must be one non-negative weight per kind of opponent, summing to 1: %r'
                             % (self.prior,))
        if len(self.alpha) != 2 or not 0.0 <= self.alpha[0] <= self.alpha[1] <= 1.0:
            raise ValueError('alpha must be (least, most) with 0 <= least <= most <= 1: %r' % (self.alpha,))
        if len(self.mix) != 3 or min(self.mix) < 0.0 or self.mix[1] <= 0.0:
            raise ValueError('mix must be (margin, sharpness, widening), none negative, sharpness above 0: %r'
                             % (self.mix,))
        if not 0.0 < self.learn <= 1.0:
            raise ValueError('learn must be in (0, 1]: %r' % (self.learn,))
        if not 0.0 <= self.noise < 1.0:
            raise ValueError('noise must be in [0, 1): %r' % (self.noise,))
        if not 0.0 <= self.drift < 1.0:
            raise ValueError('drift must be in [0, 1): %r' % (self.drift,))
        if not 0.0 <= self.floor < 1.0 / len(bl.TYPES):
            raise ValueError('floor must be below the even share %r: %r' % (1.0 / len(bl.TYPES), self.floor))

    def __repr__(self):
        return 'Temperament(%r)' % (self.name,)


BALANCED = Temperament()

STYLES = {
    'balanced': BALANCED,
    # reads at once: takes the foe for a sensible player from the start, and makes a read even
    # where it is worth little more than the plain play
    'gambler': Temperament('gambler', prior=(0.12, 0.08, 0.68, 0.12), read_hurdle=-0.03,
                           alpha=(0.02, 0.12), mix=(0.006, 0.006, 0.01)),
    # a read has to be worth clearly more than the plain play, and the foe has to show its
    # character longer before it is believed: sure of little, and then only the clear reads
    'steady': Temperament('steady', prior=(0.35, 0.2, 0.3, 0.15), read_hurdle=0.06,
                          alpha=(0.10, 0.45), mix=(0.008, 0.006, 0.01), learn=0.4, noise=0.2),
    # expects the read to be expected: a foe that stays in to punish it; weighs the worst reply
    # more, and is not to be predicted where its plays are near-equal
    'fox': Temperament('fox', prior=(0.12, 0.08, 0.3, 0.5), read_hurdle=0.02,
                       alpha=(0.2, 0.5), mix=(0.03, 0.012, 0.08)),
    # no idea at the start, every action taken at face value and hardly ever forgotten
    'chameleon': Temperament('chameleon', prior=(0.25, 0.25, 0.25, 0.25), learn=1.0, noise=0.10, drift=0.01),
}


def of(style=None, **character):
    """The temperament ``style`` names, with the attributes in ``character`` replaced.

    ``None`` and ``'balanced'`` are the default character of ``GeniusPlayer``.
    """
    if style is None:
        style = 'balanced'
    if style not in STYLES:
        raise ValueError('unknown style %r (known: %s)' % (style, ', '.join(sorted(STYLES))))
    base = STYLES[style]
    fields = dict((key, getattr(base, key)) for key in Temperament._FIELDS)
    fields.update(character)             # an unknown trait raises TypeError, as in the constructor
    return Temperament(style, **fields)


LEAGUE = tuple(STYLES)      # what ``AI_LEVEL = 'genius'`` draws a character from (main/game.py)
