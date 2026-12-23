import random

from engine import hooks, queries
from engine.events import emit
from engine.rules.field import (CLEARED, PRIMAL_WEATHERS, PRIMAL_WEATHER_ABILITY, PSEUDO_WEATHER,
                                SIDE_CONDITIONS, SLOT_CONDITIONS, TERRAIN, WEATHER)


class Env:
    """The field of one battle, and the two outlets of the engine.

    The engine draws its random numbers from ``rng`` and reports through ``outlet`` what it used to
    print.  A driver that wants a battle to own its generator (``BattleEnv`` does, so that a battle
    is replayed by its seed whatever else runs in the process) or to run silently sets the two on
    the env of that battle.  A battle without them has the defaults of the class: the module's
    ``random`` and the builtin ``print``, which is what every battle had before.

    A simulated battle (the Smart AI) gets a copy of the field with a generator of its own
    (``ai.smart_ai.sim.clone_env``); a copy never shares the generator of the battle it was
    copied from.

    The field also says who lost the battle (``loser``): the engine writes it when the first loss
    is reported (``engine/events.py``).

    What a state of the field is -- its key, its name, how long it lasts, what makes it last longer, where it is
    counted down and who reads it -- is declared in ``engine/rules/field.py``; this class reads the tables when it
    sets, counts down and clears a state, and keeps nothing of those facts itself (batch 5b of stage 5).
    """

    default_rng = random
    default_outlet = print

    def __init__(self, rng=None, outlet=None):
        self._rng = rng
        self._outlet = outlet
        self.reset()

    @property
    def rng(self):
        return self._rng if self._rng is not None else Env.default_rng

    @rng.setter
    def rng(self, rng):
        self._rng = rng

    @property
    def outlet(self):
        return self._outlet if self._outlet is not None else Env.default_outlet

    @outlet.setter
    def outlet(self, outlet):
        self._outlet = outlet

    def reset(self):
        # what is on the field starts empty; the keys and their order are those of engine/rules/field.py
        self.side_condition = [{key: 0 for key in SIDE_CONDITIONS}, {key: 0 for key in SIDE_CONDITIONS}]
        self.slot_condition = [{key: row.initial for key, row in SLOT_CONDITIONS.items()},
                               {key: row.initial for key, row in SLOT_CONDITIONS.items()}]
        # real weather
        self.real_weather = None
        # effect weather (effected by air lock)
        self.weather = None
        self.weather_turn = 0
        # {'hail': 0, 'RainDance': 0, 'Sandstorm': 0, 'sunnyday': 0}

        self.pseudo_weather = {key: 0 for key in PSEUDO_WEATHER}

        self.terrain = None
        self.terrain_turn = 0
        # {'electricterrain': 0, 'grassyterrain': 0, 'mistyterrain': 0, 'psychicterrain': 0}
        self.air_lock = False
        self.neutralizing_gas = 0
        self.last_move = None

        # How many times in this battle damage marked a Pokemon with Emergency Exit (``damage``, engine/mon.py).
        # The turn flow compares it with what it saw last and looks for a Pokemon that has to give way
        # only when it moved.
        self.marks = 0

        # The side that lost this battle (the name of its seat), None until one did: written when the
        # first ``lose`` or ``surrender`` is reported (``engine.events.emit``).  The logs take nothing
        # after it; who lost is asked of the field (the drivers and the records read ``log.loser``).
        self.loser = None

    def set_weather(self, weather, item, log):
        if self.real_weather == weather:
            return False
        if self.weather in PRIMAL_WEATHERS and weather not in PRIMAL_WEATHERS:
            emit(log, event='fail')
            return False
        turn = WEATHER[weather].turns_with(item)     # five rounds, eight with its rock; 0 for permanent primal weather
        self.real_weather = weather
        self.weather_turn = turn
        emit(log, event=weather)
        if self.air_lock <= 0:
            self.weather = weather

        return True

    def clear_primal_weather(self, weather, players, log, leaving=None):
        if self.real_weather != weather:
            return
        needed = PRIMAL_WEATHER_ABILITY.get(weather)
        for player in players:
            if player.pivot >= 0:
                pivot = player.get_pivot()
                if pivot is not leaving and pivot.alive and pivot.ability == needed:
                    return
        emit(log, event='-' + weather)
        self.real_weather = None
        self.weather = None
        self.weather_turn = 0

    def set_neutralizing_gas(self, flag, players, log, leaving=None):
        was_on = self.neutralizing_gas > 0
        self.neutralizing_gas = max(0, self.neutralizing_gas + flag)
        if not was_on and self.neutralizing_gas > 0:
            for player in players:
                if player.pivot >= 0:
                    pivot = player.get_pivot()
                    if (pivot.alive and pivot.ability
                            and pivot.current_ability not in queries.CANT_SUPPRESS_ABILITIES):
                        before_switch = hooks.ABILITY_HOOKS['before_switch_out'].get(pivot.ability)
                        if before_switch is not None:
                            before_switch(log, pivot, self, players)
                        pivot.ability = None
        elif was_on and self.neutralizing_gas == 0:
            emit(log, event='-neutralizinggas')
            for player in players:
                if player.pivot >= 0:
                    pivot = player.get_pivot()
                    if pivot is not leaving and pivot.alive:
                        pivot.ability = pivot.current_ability
                        pivot.activate = True

    def set_terrain(self, terrain, item, log):
        turn = TERRAIN[terrain].turns_with(item)     # five rounds, eight with a Terrain Extender
        if self.terrain == terrain:
            return False
        else:
            self.terrain = terrain
            self.terrain_turn = turn
            emit(log, event=terrain)
        return True

    def get_sidecond(self, pkm):
        return self.side_condition[pkm.pid]

    def get_slotcond(self, pkm):
        return self.slot_condition[pkm.pid]

    def add_slotcond(self, slotcond, pkm):
        mySlotcond = self.get_slotcond(pkm)
        if mySlotcond[slotcond]:
            return False
        # a Wish: two rounds and half of what its user has; the others: a mark that waits for the next Pokemon
        mySlotcond[slotcond] = SLOT_CONDITIONS[slotcond].kept(pkm)
        return True

    def add_sidecond(self, sidecond, pkm, cond, log, players):
        my_sidecond = self.get_sidecond(pkm)
        row = SIDE_CONDITIONS[sidecond]
        if my_sidecond[sidecond] > row.layers - 1 or row.needs is not None and self.weather != row.needs:
            return False            # as many layers as may be laid are; or the weather it needs is not in force

        my_sidecond[sidecond] += row.rounds_of(cond, pkm.item)      # what its move row says; Light Clay makes a wall last
        emit(log, actor=players[pkm.pid], event=sidecond)
        return True

    def step_pseudo_weather(self, log):
        for pd in self.pseudo_weather:
            if self.pseudo_weather[pd] > 0:
                self.pseudo_weather[pd] -= 1
                if self.pseudo_weather[pd] == 0:
                    emit(log, event='-' + pd)

    def set_air_lock(self, flag):
        self.air_lock = max(0, self.air_lock + flag)
        if self.air_lock > 0:
            self.weather = None
        else:
            self.weather = self.real_weather

    def step(self, players, log):
        """The end of a round: what is left of the conditions of both sides, of the weather and of the
        terrain is counted down where it stands, and what is over is told.  (The Wish is counted down in
        the residual stream now -- ``Utils.residuals``, order 4 -- not here, where it used to mend after
        the whole turn had been judged.)  The ledger of what was announced (``log.announced``,
        ``engine.project``) is told that a round was counted down: what is told from here on -- a
        replacement's entry, the round's own event -- is the next round's."""
        announced = getattr(log, 'announced', None)
        if announced is not None:
            announced.over()
        for player in players:
            pid = player.pid
            sidecond = self.side_condition[pid]
            for cond, row in SIDE_CONDITIONS.items():
                if row.counted and sidecond[cond] > 0:          # what lasts is counted down; the hazards stay
                    sidecond[cond] -= 1
                    if sidecond[cond] == 0:
                        emit(log, actor=player, event='-' + cond)

        if self.weather_turn > 0:
            self.weather_turn -= 1
            if self.weather_turn == 0:
                emit(log, event='-' + self.real_weather)
                self.real_weather = None
                self.weather = None
            else:
                emit(log, event='=' + self.real_weather)

        if self.terrain_turn > 0:
            self.terrain_turn -= 1
            if self.terrain_turn == 0:
                emit(log, event='-' + self.terrain)
                self.terrain = None

        self.step_pseudo_weather(log)

    def set_pseudo_weather(self, pseudo_weather, log):
        row = PSEUDO_WEATHER[pseudo_weather]
        if self.pseudo_weather[pseudo_weather]:
            if row.again == 'off':                 # a room is switched off by setting it again
                emit(log, event='-' + pseudo_weather)
                self.pseudo_weather[pseudo_weather] = 0
            else:
                emit(log, event='fail')
                return
        else:
            emit(log, event=pseudo_weather)
            self.pseudo_weather[pseudo_weather] = row.turns

    def clear_field(self, player, type, log):
        pid = player.pid
        for sidecond in CLEARED[type]:
            if self.side_condition[pid][sidecond] > 0:
                emit(log, actor=player, event='clear', val=SIDE_CONDITIONS[sidecond].name)
                self.side_condition[pid][sidecond] = 0
