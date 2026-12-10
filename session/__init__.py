"""The session: one thread drives a game.

``session.session`` holds the ``Session`` and the ``Outcome`` of each of its games; ``session.agents`` the seat of a
computer and ``session.human`` the seat of a person (``Person``, whose answers name their ask) with the mailbox both
talk through; ``session.match`` starts a battle on this machine on a session (stage 4 of the refactor, batch 4c: the
desktop window, the page and the terminal play that way).  A server's online games are played by a session since batch
4d (``main/server.py``), which starts it when the second client is seated; since batch 4g their clients' answers name
their ask too (the online protocol, version 2: ``net/protocol.py``).
"""
from session.agents import Computer
from session.human import Person
from session.session import ABORTED, CANCELLED, CRASH, DECIDED, SURRENDER, Outcome, Session

__all__ = ['ABORTED', 'CANCELLED', 'CRASH', 'DECIDED', 'SURRENDER', 'Computer', 'Outcome', 'Person', 'Session']
