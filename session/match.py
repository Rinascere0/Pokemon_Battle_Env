"""A battle on this machine: the tier its teams come from, and how it is started.

``deal_tier`` is the rule that was ``Game.give_tier``, moved here unchanged: the game asks for it for every game it
plays on a session -- every battle since batch 4d of the refactor put the server's online games there too (the
threaded game was deleted by batch 4e, 2026-12-09).

``play`` is how a local battle is started, on the session (``session/session.py``): the computer's seats answer
where they are asked, the persons' seats take their answers from their clients, and every message the game sends a
seat goes to the client of that seat -- the object ``Game.set_client`` gave it, which ``Game`` itself told in a
local game until now.  The desktop window, the page's channel (``app/web_server.py``) and the terminal start their
battles with it.  ``tools/equivalence.py`` records what the clients are sent through a session of its own making
(``play_sessioned``); ``tests/test_session.py`` holds what ``play`` sends a person to that.
"""
import random


from data.teams import TIERS

from session.agents import Computer
from session.human import Person
from session.session import Session


def deal_tier(players, match_tier=None):
    """Deal the tier the teams of ``players`` come from: every player's random preset team is drawn from it from
    now on, so both sides always play teams of one tier.  When ``match_tier`` is already fixed by online tier
    matchmaking (pending issue 89), that tier is kept; otherwise the tier is that of a team a player plays by its
    preset number (that team cannot change), else the tier a player chose for its random team, else one drawn at
    random (of the module's ``random``, as it always was: nothing is drawn before the teams of a game whose teams
    are given).  Every player's ``team_tier`` is set to it; it is returned."""
    if match_tier in TIERS:
        tier = match_tier
    else:
        asked = [player.team_tiers() for player in players]
        tier = (next((named for named, _ in asked if named in TIERS), None)
                or next((chosen for _, chosen in asked if chosen in TIERS), None)
                or random.choice(TIERS))
    for player in players:
        player.team_tier = tier
    return tier


def play(game, ended=None, wait=False):
    """Start the local game ``game`` on a session and return the session (``game.session`` from then on).

    ``game`` is prepared as it always was: its players made by ``Game(mode=...)``, the client of each seat given
    (``Game.set_client``: what the seat is told goes to the client's ``recv_msg``), the battle animated or not
    (``Game.watch``), the team choices given to the persons' seats.  A seat whose player is a ``UI_Player`` is a
    person's -- it takes its answers from a window or a page through the session --; any other is a computer's.
    A client that shows what the seat is told at the seat's pace has a ``play`` queue (``session/play.py``): the
    session is given it, so that the seat's answer counts only once it was shown the ask.

    ``ended``, when given, is called with the outcome of the game that ended last once the session is over: a pair
    ``[of seat 0, of seat 1]`` names a callable for each seat (``None`` for a seat that is told nothing); anything
    else is the callable of the persons' seats.

    Without ``wait`` the session runs on a thread of its own and this returns at once; with ``wait`` the games are
    played on the calling thread and this returns when they are over (the terminal has nothing else to do).

    What stops it is ``Game.shutdown_and_join``.
    """
    from ui.ui_player import UI_Player
    players, clients = list(game.players), list(game.client)
    if len(players) != 2 or len(clients) < 2:
        raise ValueError('a local game is played by a session with two seats and the client of each '
                         '(Game.set_client): this one has %d seats and %d clients' % (len(players), len(clients)))
    ends = list(ended) if isinstance(ended, (list, tuple)) else [ended] * 2
    if len(ends) != 2:                      # looked at before anything is made: a game refused is left as it was
        raise ValueError('ended names a callable for each seat, or is one callable')
    agents = [Person() if isinstance(player, UI_Player) else Computer(player) for player in players]
    session = Session(game, agents, games=game.game_nums)
    game.session = session
    for seat, player in enumerate(players):
        session.subscribe(clients[seat].recv_msg, seat=seat,
                          ended=ends[seat] if isinstance(player, UI_Player) or isinstance(ended, (list, tuple)) else None,
                          play=getattr(clients[seat], 'play', None))
    if wait:
        session.run()
    else:
        session.start()
    return session
