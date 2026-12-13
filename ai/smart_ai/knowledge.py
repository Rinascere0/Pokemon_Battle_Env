"""Static metagame knowledge used to estimate what has not been revealed yet.

The AI only *observes* the public observation (``Game.get_state``): foe moves are
hidden until used, items / EVs / nature never show up.  To reason about the foe
it falls back to:

* the usage statistics shipped with the repo (``data/moveset.py``,
  ``team/ou.py``) for species that appear there, and
* generic rules of thumb otherwise (typical competitive spread + a stock STAB
  attack per type).

Everything here is a prior, never treated as certain: observed (revealed)
information always overrides it.
"""
import threading

from data.moves import Moves
from data.pokedex import pokedex
from lib.functions import dex_key, move_to_key, pkm_to_key

# A stock attack per (type, category): what a Pokemon of that type "usually" has.
STAB_MOVES = {
    'Normal': ('Body Slam', 'Hyper Voice'),
    'Fire': ('Flare Blitz', 'Flamethrower'),
    'Water': ('Waterfall', 'Surf'),
    'Electric': ('Wild Charge', 'Thunderbolt'),
    'Grass': ('Power Whip', 'Energy Ball'),
    'Ice': ('Icicle Crash', 'Ice Beam'),
    'Fighting': ('Close Combat', 'Focus Blast'),
    'Poison': ('Poison Jab', 'Sludge Bomb'),
    'Ground': ('Earthquake', 'Earth Power'),
    'Flying': ('Brave Bird', 'Air Slash'),
    'Psychic': ('Zen Headbutt', 'Psychic'),
    'Bug': ('X-Scissor', 'Bug Buzz'),
    'Rock': ('Stone Edge', 'Power Gem'),
    'Ghost': ('Shadow Claw', 'Shadow Ball'),
    'Dragon': ('Dragon Claw', 'Dragon Pulse'),
    'Dark': ('Crunch', 'Dark Pulse'),
    'Steel': ('Iron Head', 'Flash Cannon'),
    'Fairy': ('Play Rough', 'Dazzling Gleam'),
}

_LOCK = threading.Lock()
_CACHE = {}


def usage_prior(key):
    """Metagame prior for a dex key: ability, item, nature, evs, move usage.

    Returns ``{ability, item, nature, evs, moves}`` or None when the species is
    unknown to the bundled statistics.  ``moves`` maps move name -> usage share.
    """
    with _LOCK:
        if 'prior' not in _CACHE:
            _CACHE['prior'] = _build_prior()
    prior = _CACHE['prior']
    if key in prior:
        return prior[key]
    for alt in (key + 'mega', key.replace('therian', ''), key.split('mega')[0]):
        if alt in prior:
            return prior[alt]
    return None


def move_info(name):
    """Move data dict for a (display) move name, or None if unknown."""
    if not name or name == 'unrevealed':
        return None
    return Moves.get(move_to_key(name))


def species_info(name):
    """Dex entry for a Pokemon (display) name, or None."""
    return pokedex.get(dex_key(name))


def dex_ability(dex):
    """Most plausible ability of a species when nothing has been revealed."""
    if not dex:
        return None
    abilities = dex.get('abilities') or {}
    for slot in ('0', '1', 'H'):
        if abilities.get(slot):
            return abilities[slot]
    return None


def guess_spread(base):
    """Typical competitive spread for a species without statistics.

    Fast + offensive species are built as sweepers (252 Spe / 252 offense),
    everything else as a bulky attacker (252 HP / 252 offense).
    """
    atk, spa, spe = base.get('atk', 80), base.get('spa', 80), base.get('spe', 80)
    off_stat = 'atk' if atk >= spa else 'spa'
    off_val = max(atk, spa)
    offensive = off_val >= 95
    fast = spe >= 95
    evs = {'hp': 0, 'atk': 0, 'def': 0, 'spa': 0, 'spd': 0, 'spe': 0}
    if offensive:
        evs[off_stat] = 252
    if not (offensive and fast):
        evs['hp'] = 252
    if fast:
        evs['spe'] = 252
        nature = 'Timid' if off_stat == 'spa' else 'Jolly'
    elif offensive:
        nature = 'Modest' if off_stat == 'spa' else 'Adamant'
    else:
        nature = 'Calm' if base.get('spd', 80) >= base.get('def', 80) else 'Bold'
    return evs, nature


def generic_stab(types, physical):
    """Stock attack (move data dict) for each of ``types`` not covered yet."""
    out = []
    for t in types:
        pair = STAB_MOVES.get(t)
        if pair:
            out.append(Moves[move_to_key(pair[0] if physical else pair[1])])
    return out


def _build_prior():
    prior = {}
    try:
        from data.moveset import Moveset
    except Exception:          # pragma: no cover - data file is optional
        Moveset = {}
    for key, m in Moveset.items():
        spread = m.get('spread') or {}
        prior[key] = {
            'ability': m.get('ability'),
            'item': m.get('item'),
            'nature': m.get('nature') or 'Serious',
            'evs': {k: int(spread.get(k) or 0) for k in ('hp', 'atk', 'def', 'spa', 'spd', 'spe')},
            'moves': {name: float(share) for name, share in (m.get('moves') or {}).items()},
        }
    try:
        from team.ou import ou_sets
    except Exception:          # pragma: no cover - data file is optional
        ou_sets = {}
    for name, sets in ou_sets.items():
        key = pkm_to_key(name)
        if key in prior or not sets:
            continue
        n = len(sets)
        counts = {}
        for s in sets:
            for mv in ('Move1', 'Move2', 'Move3', 'Move4'):
                if s.get(mv):
                    counts[s[mv]] = counts.get(s[mv], 0) + 1
        evs = {'hp': 0, 'atk': 0, 'def': 0, 'spa': 0, 'spd': 0, 'spe': 0}
        slots = {'hp': 'HP', 'atk': 'Atk', 'def': 'Def', 'spa': 'SpA', 'spd': 'SpD', 'spe': 'Spe'}
        for k, slot in slots.items():
            evs[k] = int(round(sum(int(s.get(slot) or 0) for s in sets) / float(n)))
        most = lambda field: max(sets, key=lambda s: sum(1 for t in sets if t.get(field) == s.get(field))).get(field)
        prior[key] = {
            'ability': most('Ability'),
            'item': most('Item'),
            'nature': most('Nature') or 'Serious',
            'evs': evs,
            'moves': {mv: cnt / float(n) for mv, cnt in counts.items()},
        }
    return prior
