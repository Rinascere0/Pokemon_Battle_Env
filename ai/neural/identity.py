"""Teams by name: what a set of games holds of teams and of the Pokemon in them, and how new a team is to it.

A Pokemon's *configuration* is everything of it that plays a part: its species (the form included), its
item, its ability, its level, its nature, its EVs and IVs, and its set of moves whatever their order
(``config_key``).  A *team* is six configurations: named by their order (``Team.ordered``: what a replay
needs) and as a set, whatever the order (``Team.key``: the same team written in another order).  The
gender is left out: the engine draws it for a sheet that does not give one.

``Known`` is what a corpus holds -- its teams, the configurations in them, the species -- and
``Known.how_new`` says of another team how new it is to that corpus, in the four steps of the training
plan (section 2.2): the team itself (in this order or in another), a new combination of configurations
the corpus knows, a known species with a configuration it does not know, or a species it does not know.
One label "unseen team" would cover all four; they are not the same difficulty.

Identity rules go with the version of the generator that made the teams: a team is what ``ai.neural.record``
keeps of it (a preset id or a team sheet), parsed once and cached.
"""
import random
from functools import lru_cache

from lib.read_team import parse_team_sheet, read_team_by_id

STATS = ('hp', 'atk', 'def', 'spa', 'spd', 'spe')
LEVELS = ('team', 'combination', 'configuration', 'species')


def config_key(pkm):
    """The configuration of a Pokemon as a string: equal for two Pokemon that play the same part."""
    evs, ivs = pkm.evs or {}, pkm.ivs or {}
    return '|'.join((pkm.name, pkm.base_item or '-', pkm.ability or '-', str(pkm.lv), pkm.nature or '-',
                     ','.join(str(int(evs.get(stat, 0) or 0)) for stat in STATS),
                     ','.join(str(int(ivs.get(stat, 31))) for stat in STATS),
                     ','.join(sorted(pkm.moves))))


class Team:
    """A team by name: its Pokemon, their configurations in order, and the set of them."""

    def __init__(self, pokemon):
        self.pokemon = tuple(pokemon)
        self.configs = tuple(config_key(pkm) for pkm in self.pokemon)
        self.species = tuple(pkm.name for pkm in self.pokemon)
        self.ordered = '///'.join(self.configs)
        self.key = '//'.join(sorted(self.configs))

    @classmethod
    def of(cls, spec):
        """The team a recorded game names: a preset id, a team sheet, or a list of Pokemon."""
        return cls(_pokemon_of(spec)) if not isinstance(spec, Team) else spec

    def renamed(self, order):
        """The same team with its Pokemon in another order (``order[old place] = new place``)."""
        out = [None] * len(self.pokemon)
        for place, pkm in enumerate(self.pokemon):
            out[order[place]] = pkm
        return Team(out)


@lru_cache(maxsize=None)
def _pokemon_of(spec):
    rng = random.Random(0)
    if isinstance(spec, int):
        return tuple(read_team_by_id(spec, rng=rng))
    if isinstance(spec, str):
        return tuple(parse_team_sheet(spec, rng=rng))
    raise TypeError('a team is a preset id or a team sheet, not %r' % (type(spec).__name__,))


@lru_cache(maxsize=None)
def team(spec):
    """``Team.of(spec)``: the same object asked for twice."""
    return Team.of(spec)


class Known:
    """What a set of teams holds."""

    def __init__(self, specs=()):
        self.teams = {}           # set key -> the ordered keys it was seen in
        self.holders = {}         # configuration key -> the set keys of the teams it is in
        self.species = set()      # species names
        self.size = 0             # teams added, the same one counted as often as it came
        for spec in specs:
            self.add(spec)

    def __len__(self):
        return len(self.teams)

    def add(self, spec):
        one = Team.of(spec)
        self.size += 1
        self.teams.setdefault(one.key, set()).add(one.ordered)
        self.species.update(one.species)
        for config in one.configs:
            self.holders.setdefault(config, set()).add(one.key)

    def how_new(self, spec):
        """``{'level', 'same_order', 'orders', 'new_configs', 'new_species', 'core'}`` of a team: which of the
        ``LEVELS`` it is, whether its order was seen too and how many orders of it were, how many of its
        configurations and of its species are new, and how many of its Pokemon stand together in one known
        team (its core: 6 is the team itself)."""
        one = Team.of(spec)
        new_configs = sum(config not in self.holders for config in one.configs)
        new_species = sum(name not in self.species for name in one.species)
        if one.key in self.teams:
            level = LEVELS[0]
        elif not new_configs:
            level = LEVELS[1]
        elif not new_species:
            level = LEVELS[2]
        else:
            level = LEVELS[3]
        together = {}
        for config in one.configs:
            for key in self.holders.get(config, ()):
                together[key] = together.get(key, 0) + 1
        return {'level': level, 'same_order': one.ordered in self.teams.get(one.key, ()),
                'orders': len(self.teams.get(one.key, ())), 'new_configs': new_configs,
                'new_species': new_species, 'core': max(together.values()) if together else 0}
