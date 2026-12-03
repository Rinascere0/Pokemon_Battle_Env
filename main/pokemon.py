import random

#import numpy as np

from data.moves import Moves
from data.pokedex import pokedex
from lib.functions import *
import copy
from lib.const import *
from engine import queries

Burn, Sleep, Toxic, Poison, Paralyse, Frozen = range(6)


class Pokemon:
    """One Pokemon: what it is and what it holds -- its stats, its status and what it keeps of its stay on the
    field.  It holds no log, no field and no seat, and reaches nothing of the battle: where it sits is two
    values (``pkm_id``, ``pid``).  What happens to it (damage, healing, statuses, items, forms, coming in and
    going out) is in ``engine/mon.py``, asked with the log, the field and the seats.  What the rules ask
    of it (its stats, among others) is in ``engine/queries.py``; ``calc_stat`` keeps the answer.
    """

    def __init__(self, info, rng=None):
        # pokemon name
        self.name = (info['Name'].split('-Mega')[0]).split('-Ash')[0]
        # revealed name, e.g. illusion
        self.base_name = self.name

        self.gender = info['Gender']
        self.evs = {key: None2Zero(value) for key, value in info.items() if
                    key in ['atk', 'def', 'spa', 'spd', 'spe', 'hp']}
        self.ivs = {key[1:]: None2Zero(value, 31) for key, value in info.items() if
                    key in ['iatk', 'idef', 'ispa', 'ispd', 'ispe', 'ihp']}
        self.nature = info['Nature']

        # move names
        self.moves = []
        for i in range(4):
            key = 'Move' + str(i + 1)
            if key in info:
                self.moves.append(info[key].replace('[', '').replace(']', ''))

        # move infos
        self.move_infos = [Moves[move_to_key(move)] for move in self.moves]

        self.pp = [int(move['pp'] * 1.6) for move in self.move_infos]
        self.maxpp = copy.deepcopy(self.pp)
        self.lv = info['Lv']

        # item carried
        self.base_item = info['Item']
        # current useful item in battle, could be temporarily set to None, e.g. Magic Room
        self.item = info['Item']
        # used item
        self.used_item = None

        # ability in dex
        self.base_ability = info['Ability']
        # base ability during this switch on, could be changed by other abilities, e.g. mummy
        self.current_ability = info['Ability']
        # ability in battle, could be temporarily set to None, e.g. Moldbreaker
        self.ability = info['Ability']
        self.ability_revealed = False

        # load dex info
        pkm_info = pokedex[self.name.replace(' ', '').replace('-', '').lower()]
        # gender
        if 'gender' not in pkm_info and not self.gender:
            # a Pokemon is built before it is part of a battle: the generator is the team builder's
            self.gender = (rng or random).choice(['M', 'F'])
        # specie stat
        self.sp = pkm_info['baseStats']
        # types of pkm in dex
        self.base_attr = pkm_info['types']
        if self.name == 'Silvally' and self.item in memories:
            self.base_attr = [memories[self.item]]
        # Multitype changes type with plates only; a Z-crystal does not
        if self.name == 'Arceus' and self.item in plates:
            self.base_attr = [plates[self.item]]

        # types of pkm in battle, could be temporarily changed, e.g. soak
        self.attr = copy.deepcopy(self.base_attr)

        # weight in dex
        self.base_weight = pkm_info['weightkg']
        # weight in battle, could be temporarily changed, e.g. light metal
        self.weight = self.base_weight
        self.can_evo = 'evos' in pkm_info

        #  base stats
        self.base_stats = gen_stats(self.sp, self.evs, self.ivs, self.lv, self.nature)
        # stats in battle, calculated before any move
        self.stats = copy.deepcopy(self.base_stats)

        # HP
        self.maxHP = self.stats['hp']
        self.HP = self.stats['hp']

        # stat levels
        self.stat_lv = {
            'atk': 0,
            'def': 0,
            'spa': 0,
            'spd': 0,
            'spe': 0,
            'evasion': 0,
            'accuracy': 0,
            'ct': 0
        }

        # battle stat
        self.status = None
        self.status_turn = 0

        # move used last turn
        self.used_move = None
        self.last_move = None
        # move to use this turn
        self.next_move = None

        # if transformed
        self.transform = False

        # move traps pkm
        self.trap_move = None
        self.trap_user = None

        # metronome turn
        self.metronome = 0

        # continue protect turn
        self.protect_move = None
        self.protect_turn = 0

        # if unburden activates
        self.unburden = False

        # if flash fire activates
        self.flash_fire = False

        # lock skill e.g. outrage, ice ball
        self.lock_move = None
        self.lock_round = 0

        # choice item locked move
        # Q: Why not use last move?
        # A: Magic Room
        self.choice_move = None

        # move disabled by curse skin, disable etc.
        self.disable_move = None

        # move during charge, e.g. solar beam
        self.charge = None
        self.charge_round = 0

        # multi-hit buff, e.g. triple kick
        self.multi_count = 0

        # Future Sight and the like aimed at this Pokemon; reset() empties it when it leaves
        self.future = []

        # move name if pkm is off field
        self.off_field = None

        # True if pkm is alive
        self.alive = True

        # True if my pkm died last turn
        self.retalitate = False

        # True if player can gen action next turn
        self.can_gen_action = True
        # True if player can gen action next turn
        self.can_gen_move = True
        # True if pkm can switch
        self.can_switch = True

        # True if it's the first turn after pkm switches on
        self.switch_on = True
        # True if pkm is about to switch (for pursuit)
        self.to_switch = False
        # True if damage took a Pokemon with Emergency Exit below half: it gives way where the engine is next
        # at rest (engine/turn.py asks for the switch; ``damage`` in engine/mon.py only sets this)
        self.to_give_way = False
        # True if pkm should activate its ability
        self.activate = True
        # True if pkm still can move this turn
        self.turn = False
        # first turn switch on

        # dmg bear this turn
        self.round_dmg = {'Physical': 0, 'Special': 0}

        # volatile status
        self.vstatus = {'aquaring': 0, 'attract': 0, 'banefulbunker': 0, 'bide': 0, 'partiallytrapped': 0, 'charge': 0,
                        'confusion': 0, 'curse': 0, 'defensecurl': 0, 'destinybond': 0, 'protect': 0, 'cantescape': 0,
                        'disable': 0, 'electrify': 0, 'embargo': 0, 'encore': 0, 'endure': 0, 'flinch': 0,
                        'focusenergy': 0, 'followme': 0, 'foresight': 0, 'gastroacid': 0, 'grudge': 0, 'healblock': 0,
                        'helpinghand': 0, 'imprison': 0, 'ingrain': 0, 'kingsshield': 0, 'laserfocus': 0,
                        'leechseed': 0, 'lockedmove': 0, 'magiccoat': 0, 'lockon': 0, 'rage': 0,
                        'magnetrise': 0, 'maxguard': 0, 'minimize': 0, 'miracleeye': 0, 'nightmare': 0, 'noretreat': 0,
                        'obstruct': 0, 'octolock': 0, 'powder': 0, 'powertrick': 0, 'ragepowder': 0, 'smackdown': 0,
                        'snatch': 0, 'spikyshield': 0, 'spotlight': 0, 'stockpile': 0, 'substitute': 0, 'tarshot': 0,
                        'taunt': 0, 'telekinesis': 0, 'torment': 0, 'uproar': 0, 'yawn': 0, 'roost': 0, 'mustrecharge': 0}

        # where it sits, as values: its place in the team and its seat (``setup`` gives them).  A Pokemon holds
    # no log, no field and no seat: what happens to it is asked with them (engine/mon.py).
        self.pkm_id = -1
        self.pid = -1

        # masks of the valid move and z-use
        self.move_mask = [True for _ in range(4)]
        self.z_mask = [False for _ in range(4)]
        if self.item in z_crystals:
            sk_type = z_crystals[self.item]
            for move_id, move in enumerate(self.move_infos):
                if move['type'] == sk_type:
                    self.z_mask[move_id] = True

    def setup(self, pkm_id, pid):
        self.pkm_id = pkm_id
        self.pid = pid

    def loss_pp(self, move, pp):
        for i, m in enumerate(self.moves):
            if m == move['name']:
                self.pp[i] -= pp

    def add_cond(self, cond):
        if cond is not None:
            #  print(cond)
            pass

    def set_lock(self, move=None):
        self.lock_move = move
        if self.lock_move is None:
            self.lock_round = 0
            self.vstatus['uproar'] = 0      # an uproar is over as soon as its lock is
        else:
            self.lock_round += 1

    def prep(self, env, target, next_move):
        self.calc_stat(env, target)
        self.turn = True
        self.next_move = None
        if next_move['type'] != ActionType.Switch:
            self.next_move = next_move['item']

        # TODO: ADD bide

    def calc_stat(self, env, target=None, raw=False, moldbreak=False):
        """Work out the battle stats and keep them: the ability and the item in force, attack, defense,
        special attack, special defense, speed, evasion, accuracy and the weight.  The rule is asked of
        ``engine/queries.py`` (``ability_in_force``, ``item_in_force``, ``stat_values``, ``weight_of``),
        which answers without touching anything; keeping the answer is all that happens here.  ``raw``: an
        Unaware Pokemon is involved in the move, the four battle stats come without their boosts.
        ``moldbreak``: this is the target of the damaging move of a Mold Breaker user."""
        self.ability = queries.ability_in_force(self, moldbreak)
        self.item = queries.item_in_force(self, env, target)
        self.Atk, self.Def, self.Satk, self.Sdef, self.Spe, self.Eva, self.Acc = queries.stat_values(
            self, env, self.ability, self.item, raw)
        self.weight = queries.weight_of(self, self.ability)

    def reset_stat_lv(self, nega=False):
        for stat in self.stat_lv:
            if not (nega and self.stat_lv[stat] > 0):
                self.stat_lv[stat] = 0

    def can_lose_item(self):
        return self.item and self.item not in mega_stones and self.item not in z_crystals and not (
                self.name == 'Silvally' and self.item in memories) and not (
                self.name == 'Arceus' and self.item in plates) and self.ability != 'Sticky Hold'
