"""What the old AIs (``ai/legacy/tool.py``, ``ai/legacy/tool2.py``) hand to the engine's queries.

The queries (``engine/queries.py``) are asked of Pokemon objects and of the field; Alpha and Beta know a battle
through the observation (``engine/observe.py``), which is made of dictionaries.  This module builds what sits
between: a ``Seen``, a Pokemon as an AI believes it is, with every attribute the queries read, and a ``Field``, the
field as both seats see it.  Nothing here is changed, drawn or told.

An own Pokemon (``own``) is the observation's dictionary of it.  Its battle stats are the engine's: the observation
gives what ``queries.stats`` worked out when it was made, and they are taken as they are.  The raw stats and the
IVs and EVs behind them are not in the observation, so ``queries.stat_values`` is not to be asked of an own view.

A foe (``believed``) is the observation's dictionary of it and the AI's estimate of its six raw stats (Alpha: IV 31,
EV 0, no nature; Beta: the usage statistics).  Its battle stats are worked out by ``queries.stat_values`` with its
stages, its status, the ability and the item its dictionary names (the ones shown, or the ones Beta guesses) and the
field; its HP is the estimated maximum times the fraction the seat sees; its weight is the one the observation gives
(the ability in force).  Its item is none until the dictionary names one.

What the observation does not say is taken neutral, the same for both: nothing has hit it this turn, no Flash Fire
boost, the first round of a lock, no hits of a multi-hit move behind it, no Metronome count, on the field, not about
to switch, no move used last turn, no Unburden after a lost item.  These are the values a Pokemon starts a battle
with, except the lock: ``lock_round`` is 0 when there is none and the formula halves on 0, so a view says 1.

``poison`` and ``toxic`` say what ``status`` says: ``queries.damage`` reads the two and a Pokemon has neither
(pending issue 21).  A weight of 0 (the Gmax forms in the pokedex, pending issue 3) is taken as 1, so that the
estimate does not divide by zero; the engine itself still does when such a move is used.

An AI asks of the same two Pokemon several times in one decision (every move of the one against the other), so
while it decides -- inside ``OfThisDecision`` -- ``ask`` answers with what it worked out the first time.
"""
import threading

from engine import queries
from engine.observe import UNREVEALED

from data.keys import dex_key
from engine.queries import calc_acc_lv, calc_stat_lv

from data.pokedex import pokedex

# the keys of ``Pokemon.stats``, in their order (``data.stats.gen_stats``)
STATS = ('hp', 'atk', 'def', 'spa', 'spd', 'spe')

_dex = {}          # name -> (what it weighs in the pokedex, whether its entry has evolutions): the tables do not change
_thread = threading.local()          # views: what a thread keeps for the decision it is making (OfThisDecision)


def _dex_facts(name):
    try:
        return _dex[name]
    except KeyError:
        entry = pokedex[dex_key(name)]
        _dex[name] = (entry['weightkg'], 'evos' in entry)
        return _dex[name]


class Field:
    """The field as both seats see it (the ``env`` of an observation): what ``engine.queries`` asks of an
    ``Env`` -- the weather and the terrain by name, the pseudo-weathers, and each side's conditions by the seat
    a Pokemon sits at (``get_sidecond``, ``get_slotcond``).  The condition dictionaries are the observation's
    copies; nothing here writes to them."""
    __slots__ = ('weather', 'terrain', 'pseudo_weather', 'sides', 'slots', 'neutralizing_gas')

    def __init__(self, env):
        self.weather = env['weather']['name']
        self.terrain = env['terrain']['name']
        self.pseudo_weather = env['pseudo_weather']
        self.sides = env['sidecond']
        self.slots = env['slotcond']
        self.neutralizing_gas = 0

    def get_sidecond(self, pkm):
        return self.sides[pkm.pid]

    def get_slotcond(self, pkm):
        return self.slots[pkm.pid]


class Seen:
    """A Pokemon as an AI believes it is: every attribute ``engine.queries`` (and the helpers it asks,
    ``calc_type_buff`` and ``imm_ground``) reads of a ``Pokemon``.  Built by ``own`` and
    ``believed``; not to be written to once built.  ``stats`` is None on an own view and on a foe whose raw stats
    were not given."""
    __slots__ = ('name', 'attr', 'lv', 'gender', 'ability', 'current_ability', 'item', 'base_item', 'HP', 'maxHP',
                 'status', 'status_turn', 'vstatus', 'stat_lv', 'stats', 'Atk', 'Def', 'Satk', 'Sdef', 'Spe', 'Eva',
                 'Acc', 'weight', 'base_weight', 'can_evo', 'poison', 'toxic', 'unburden', 'round_dmg', 'flash_fire',
                 'lock_round', 'multi_count', 'metronome', 'off_field', 'to_switch', 'used_move', 'pid', 'bide_damage')

    def __repr__(self):
        return '<Seen %s>' % self.name


def _seen(info):
    """A ``Seen`` with what the observation's dictionary of a Pokemon says of it, and the neutral defaults."""
    seen = Seen()
    seen.name = info['name']
    seen.attr = info['type']
    seen.lv = info['lv']
    seen.gender = info['gender']
    seen.ability = seen.current_ability = info['ability']
    seen.status = info['status']
    seen.status_turn = info['status_turn']
    seen.vstatus = info['vstatus']
    seen.stat_lv = info['stat_lv']
    seen.pid = info['belong']
    seen.weight = info['weight'] or 1.0
    seen.base_weight, seen.can_evo = _dex_facts(seen.name)
    seen.poison = seen.status == 'psn'
    seen.toxic = seen.status == 'tox'
    seen.unburden = False
    seen.round_dmg = {'Physical': 0, 'Special': 0}
    seen.flash_fire = False
    seen.lock_round = 1
    seen.multi_count = 0
    seen.metronome = 0
    seen.off_field = None
    seen.to_switch = False
    seen.used_move = None
    seen.bide_damage = 0
    seen.stats = None
    seen.HP = seen.maxHP = 0
    seen.Atk = seen.Def = seen.Satk = seen.Sdef = seen.Spe = seen.Eva = seen.Acc = 0
    seen.base_item = seen.item = None
    return seen


def in_force(seen, field, other=None):
    """Write on ``seen`` the item the rules consult for it (``queries.item_in_force``): from what it carries
    (``base_item``), with the field, its ability, its volatile statuses and the ability of the Pokemon across the
    field (``other``).  Asked again it answers the same, being asked from what the Pokemon carries (pending issue
    108: a real Pokemon's own answer alternates)."""
    seen.item = seen.base_item
    seen.item = queries.item_in_force(seen, field, other)
    return seen


def _own(info):
    """An own Pokemon without its item in force yet."""
    seen = _seen(info)
    seen.base_item = info['item']
    seen.HP = info['hp']
    seen.maxHP = info['maxhp']
    seen.Atk, seen.Def, seen.Satk, seen.Sdef, seen.Spe = (info[stat] for stat in STATS[1:])
    seen.Eva = calc_acc_lv(seen.stat_lv['evasion'])
    seen.Acc = calc_acc_lv(seen.stat_lv['accuracy'])
    return seen


def own(info, field, other=None):
    """An own Pokemon: ``info`` is its dictionary in the seat's observation (``engine.observe.own_mon``).  Its
    battle stats are the engine's.  ``other``: the ``Seen`` of the Pokemon across the field, for the one rule that
    asks of it (a berry is not in force under the other side's Unnerve)."""
    return in_force(_own(info), field, other)


def _believed(info):
    """A Pokemon of the other side without its stats and without its item in force yet.  Its item is none while the
    dictionary does not name one."""
    seen = _seen(info)
    seen.base_item = None if info['item'] in (None, UNREVEALED) else info['item']
    return seen


def believed(info, raw, field, other=None):
    """A Pokemon of the other side as the AI believes it is: ``info`` its dictionary in the observation
    (``engine.observe.foe_mon``, with what the AI guesses written over it: Beta does), ``raw`` the AI's estimate
    of its raw stats in the order of ``Pokemon.stats``, or None when no stat is asked (``queries.turned_away``
    reads none)."""
    seen = in_force(_believed(info), field, other)
    if raw is not None:
        seen.stats = {stat: raw[stat] for stat in STATS}
        seen.maxHP = raw['hp']
        seen.HP = seen.maxHP * info['hp_perc']
        seen.Atk, seen.Def, seen.Satk, seen.Sdef, seen.Spe, seen.Eva, seen.Acc = queries.stat_values(
            seen, field, seen.ability, seen.item)
    return seen


def ask(user, target, env, raw=None):
    """``(user, target, field)`` for a move of ``user`` against ``target``, as the AI believes them: the three
    things ``engine.queries`` is asked of.  ``user`` and ``target`` are dictionaries of an observation, and
    either side's Pokemon may stand in either place (Beta asks what the foe would do to its own).  A dictionary
    that carries ``'raw'`` is a Pokemon of the other side the AI gave an estimate to (Beta writes it next to the
    stats it guessed); one with ``'maxhp'`` is an own Pokemon, whose stats the observation gives; any other is
    a Pokemon of the other side as the observation shows it.  ``raw``: the estimate of such a target's raw
    stats when its stats are asked (Alpha passes its estimate), or a function that gives it -- called only when the
    views are worked out, not when they are kept; without it they are left unasked.  Asked of the same dictionaries
    again inside an ``OfThisDecision``, the answer is the one worked out before."""
    held, key = getattr(_thread, 'views', None), None
    if held is not None:
        key = (id(user), id(target), id(env), raw is None)
        if key in held:
            return held[key]
    if callable(raw):
        raw = raw()
    field = Field(env)
    mine = believed(user, user['raw'], field) if 'raw' in user else _own(user)   # its item once the other side is there
    if 'raw' in target:
        foe = believed(target, target['raw'], field, other=mine)
    elif 'maxhp' in target:
        foe = own(target, field, other=mine)
    else:
        foe = believed(target, raw, field, other=mine)
    in_force(mine, field, foe)
    if key is not None:
        held[key] = (mine, foe, field)
    return mine, foe, field


class OfThisDecision(object):
    """For the time of one decision of an AI: ``ask`` is asked of the same Pokemon and the same field many times
    over (every move of a user against a target, twice or more), and answers with what it worked out the first
    time.  The dictionaries are those of one observation and nothing writes to them while the decision is made, so
    the answer is the same; nothing is kept past the block, and a thread keeps its own (each game is decided on
    the thread of its own session)."""

    def __enter__(self):
        self._before = getattr(_thread, 'views', None)
        _thread.views = {}
        return self

    def __exit__(self, *exc):
        _thread.views = self._before
