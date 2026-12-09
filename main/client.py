import os
import random

from PyQt5.QtCore import QObject, pyqtSignal
from PyQt5.QtNetwork import QTcpSocket, QAbstractSocket
from PyQt5.QtWidgets import QApplication
import sys

from main import beats
from main import client_ui
from main.client_ui import Client_UI
from main.game import Game
from session.match import play as play_local
from session.session import DECIDED, SURRENDER

LOG, STATE = 0, 1


class ClientSignals(QObject):
    new_message = pyqtSignal(str)
    status_updated = pyqtSignal(str)

class Client(QObject):
    def __init__(self, uid):
        super().__init__()
        # plyaer id
        self.uid= uid
        self.inited = True
        self.ui = None

        # offline
        self.game = None
        self.team_wire_payload = 'RANDOM'
        self._offline_team_choice = None
        self._watching = False        # the window animates the battle: the events reach it in beats (see ``watch``)

        # online
        self.socket = QTcpSocket(self)
        self.signals = ClientSignals()
        # key of client socket in server
        self.key_id = random.randint(1,10000)
        self.socket.readyRead.connect(self.read_data)
        self.socket.connected.connect(self.on_connected)
        self.socket.connected.connect(lambda: self.signals.status_updated.emit("Connected to server!"))
        self.socket.disconnected.connect(lambda: self.signals.status_updated.emit("Disconnected from server!"))
        self.socket.errorOccurred.connect(self.handle_error)

    def connect_to_server(self, host, port, username, password):
        self.username = username
        self.password = password
        self.socket.connectToHost(host, port)

    def on_connected(self):
        self.socket.setSocketOption(QAbstractSocket.ReceiveBufferSizeSocketOption, 65536)
        tw = getattr(self, 'team_wire_payload', None) or 'RANDOM'
        msg_key_id = f'${self.username}${self.password}|TEAM|{tw}'
        self.send_message(msg_key_id)


    def disconnect_from_server(self):
        self.socket.disconnectFromHost()

    def set_ui(self,ui):
        self.ui = ui
        self.socket.disconnected.connect(self.ui.onDisconnect)

    # send message to server
    def send_message(self, message):
        if self.socket.state() == QTcpSocket.ConnectedState:
            print(f'sent {message}')
            self.socket.write(message.encode('utf-8'))
            self.socket.flush()

    # receive message from server
    def read_data(self):
        while self.socket.bytesAvailable() > 0:
            print('read msg!')
            data = self.socket.readAll().data().decode('utf-8')
        #    self.signals.new_message.emit(f"Server: {data}")
            self.signals.new_message.emit(data)

    def handle_error(self, socket_error):
        self.signals.status_updated.emit(f"Error: {self.socket.errorString()}")

    # used in local mode
    def set_game(self,game):
        self.game = game

    def my_player_name(self):
        """The local player's name as the engine reports it in state['loser']:
        the seat's name in a local game, the login username online (the server
        names the seat after it)."""
        game = self.game
        if game is not None and 0 <= self.uid < len(game.players):
            return getattr(game.players[self.uid], 'name', None)
        return getattr(self, 'username', None)

    def set_pending_team_choice(self, choice):
        if choice is None:
            self.team_wire_payload = 'RANDOM'
        else:
            self.team_wire_payload = choice.to_wire()

    def apply_team_choice_to_player(self, choice):
        self._offline_team_choice = choice
        if self.game is None or self.uid >= len(self.game.players):
            return
        pl = self.game.players[self.uid]
        if hasattr(pl, 'apply_team_choice'):
            pl.apply_team_choice(choice)

    def start_local_battle(self, team_choice=None, ai_level=None, rematch=False):
        """Start a battle on this machine against the computer (the '1p' mode).

        ``team_choice`` is what the local player uses (None keeps whatever the seat
        was given), ``ai_level`` how strong the opponent is (None: the default of
        ``main.game.AI_LEVEL``).  With ``rematch`` the battle that was, if any, is
        stopped first.
        """
        if self.socket.state() == QTcpSocket.ConnectedState:
            return
        if rematch:
            old = self.game
            if old is None:
                return
            if getattr(old, 'play_mode', '1p') != '1p':
                self.signals.status_updated.emit('Rematch is only available in 1P vs AI.')
                return
            old.shutdown_and_join()
        game = Game(mode='1p', ai_level=ai_level)
        game.set_client(Client(0))
        game.set_client(self)
        self.set_game(game)
        window = getattr(self.ui, 'fx', None)     # ui/fx_player.py: what the window's "Animation" box says now
        if window is not None:                    # (a battle started from the lobby does not go by apply_setup)
            self._watching = bool(window.on)
        self._watch_game()                        # what was asked holds for every battle that follows
        if team_choice is not None:
            self.apply_team_choice_to_player(team_choice)
        # The session plays it (session/session.py): the computer's seat answers where it is asked, this
        # client's answers through ``send_action``, and what the game tells a seat goes to the client of that
        # seat.  It ends the battle itself should the engine raise (the window used to wait for ever,
        # PENDING_ISSUES 73).
        play_local(game)
        if rematch:
            self.signals.status_updated.emit('New battle started.')

    # ---- the battle animated (ui/fx_player.py, main/beats.py) -------------------------------------------

    def watch(self, on):
        """The window animates the battle from now on (``on``) or takes it event by event again.  It holds for the
        battle being played and for those that follow; the events reach the window in beats (``main/beats.py``),
        which is what lets it play a move as one thing.  Without animations in the assets there is nothing to
        play, and the events go on one by one."""
        self._watching = bool(on)
        self._watch_game()

    def _watch_game(self):
        if self.game is not None:
            self.game.watch(self._catalog() if self._watching else None)

    def _catalog(self):
        """What can be played (``main/beats.catalog``): fx/index.json of the assets."""
        return beats.catalog(os.path.join(client_ui.assets_root, 'fx', 'index.json'))

    def presented(self):
        """The window has shown the beat it was given: the battle goes on at once."""
        if self.game is not None:
            self.game.log.presented()

    def request_rematch_online(self):
        if self.socket.state() != QTcpSocket.ConnectedState:
            return
        tw = self.team_wire_payload
        self.send_message(f'__REMATCH__|TEAM|{tw}')
        self.signals.status_updated.emit('Waiting for opponent…')

    def _session(self):
        """The session that plays this client's local battle (``session/match.py``), None for any other."""
        game = self.game
        return getattr(game, 'session', None) if game is not None else None

    def request_surrender(self):
        session = self._session()
        if session is not None:                 # handed to the session: seen to where it looks next
            session.surrender(self.uid)
        elif self.game is None and self.socket.state() == QTcpSocket.ConnectedState:
            self.send_message('__SURRENDER__')  # online, to the server (a battle on this machine that has no
                                             # session yet is not on: nothing to give up)

    # used in local mode
    # receive message from server, flush ui state or add log(or both)
    def recv_msg(self,msg):
        if self.ui:
            # print(f'recv msg: {msg}')
            self.ui.send_log(msg)

    # send action to server, activated by ui signal
    def send_action(self,action_type,item):
        action = {'type':action_type,'item':item}
        session = self._session()
        if session is not None:                 # a battle on this machine: this seat's answer to the request
            session.agents[self.uid].answer(action)   # it is asked now, and to no other (session/human.py)
        # offline
        elif self.game:
            self.game.send_action(self.uid,action)
        # online
        else:
            msg = action
            self.send_message(str(msg))


def run_client_test():
    """The terminal's AI against AI (the menu's 0): printed as each game goes, played by a session on this
    thread until the games are over.  The record of the games is printed at the end as the threaded game (until batch 4e of
    the refactor) printed it; the lines that thread wrote of its own (what each seat handed in) are not: the
    session writes none."""
    game = Game(mode='test')
    game.set_client(Client(0))
    game.set_client(Client(1))
    session = play_local(game, wait=True)
    if session.outcome is not None and session.outcome.kind in (DECIDED, SURRENDER):
        game.env.outlet(session.win_loss)

def run_client_1p():
    app = QApplication(sys.argv)
    client1 = Client(1)
    # The window asks for the setup first (team, opponent) and then starts the battle
    # with what was chosen; the game does not exist until then.
    Client_UI(client1, 1)
    if client1.game is None:            # the setup was cancelled and the window closed
        return

    app.exec_()
    live = client1.game
    if live is not None:
        live.shutdown_and_join()

def run_client_2p():
    app = QApplication(sys.argv)
    game = Game(mode='2p')
    client0 = Client(0)
    client1 = Client(1)
    game.set_client(client0)
    game.set_client(client1)
    play_local(game)                           # it waits for both teams; stopped by ``shutdown_and_join``
    # two humans: each window asks for its player's team; there is no computer
    # opponent to set up.  The game is of the tier the first player chose, so the
    # second sets up in that tier.
    tier = None
    for client, uid in ((client0, 0), (client1, 1)):
        ui = Client_UI(client, uid, ask_setup=False)
        setup = ui.ask_battle_setup(choose_opponent=False, tier=tier)
        if setup is None:                    # cancelled: stop the game that was waiting
            game.shutdown_and_join()
            return
        client.apply_team_choice_to_player(setup.team)
        tier = setup.team.tier
    app.exec_()
    live = client0.game
    if live is not None:
        live.shutdown_and_join()

def run_client_online():
    app = QApplication(sys.argv)
    client = Client(0)
    Client_UI(client, 0, True)             # the client keeps its window (Client.set_ui)
    app.exec_()
    if client.socket.state() == QTcpSocket.ConnectedState:
        client.disconnect_from_server()


def run_client_replay():
    """The window of the replay (``--menu``, 3): a file of a replay is asked for first -- the window's menu had a
    Load for that and has none since 2026-12-07 -- and the window plays it.  No file chosen, or one that is no
    replay (said why): nothing is opened."""
    app = QApplication(sys.argv)
    client = Client(0)
    file_name, snapshots = client_ui.ask_replay_file()
    if file_name is None:
        return
    window = Client_UI(client, 0, online=False, replay_only=True)
    window.open_replay(file_name, snapshots)
    app.exec_()


def run_client_lobby():
    """The lobby (``ui/lobby.py``): the window ``python run.py`` opens.  A battle against the
    computer, online play and the replay are started from it, each in the window it always
    had."""
    from ui.lobby import LobbyWindow     # imported here, not above: ui.lobby imports this module's Client
    app = QApplication(sys.argv)
    lobby = LobbyWindow()
    lobby.show()
    app.exec_()


if __name__ == '__main__':
    run_client_online()
