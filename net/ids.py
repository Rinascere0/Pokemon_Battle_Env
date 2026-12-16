"""Client/server signal kinds (was engine/ids.py, stage 6b)."""


class Signal:
    Wait, Move, Switch, End, Switch_in_turn = range(5)
