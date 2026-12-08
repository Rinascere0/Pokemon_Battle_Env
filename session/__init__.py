"""The session: one thread drives a game.

``session.session`` holds the ``Session`` and the ``Outcome`` of each of its games; ``session.agents`` the seat of a
computer and ``session.human`` the seat of a person with the mailbox both talk through.  Nothing uses the session yet
(stage 4 of the refactor, batch 4b): the desktop window, the page and the online server still run ``Game.mainloop``.
"""
from session.agents import Computer
from session.human import Person
from session.session import ABORTED, CANCELLED, CRASH, DECIDED, SURRENDER, Outcome, Session

__all__ = ['ABORTED', 'CANCELLED', 'CRASH', 'DECIDED', 'SURRENDER', 'Computer', 'Outcome', 'Person', 'Session']
