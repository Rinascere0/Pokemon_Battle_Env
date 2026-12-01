import os
import re
import sys

if __package__ in (None, ''):
    # Run by its path (python main/server.py): a script gets its own directory first on
    # sys.path, and the modules below are imported from the repository root.
    _HERE = os.path.dirname(os.path.abspath(__file__))
    _ROOT = os.path.dirname(_HERE)
    sys.path[:] = [_ROOT] + [path for path in sys.path
                             if os.path.normcase(os.path.abspath(path or os.getcwd())) != os.path.normcase(_HERE)]

import threading
import time
from threading import Thread
import redis
from concurrent.futures import ThreadPoolExecutor

from PyQt5.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout,
                             QTextEdit, QLineEdit, QPushButton, QLabel, QMessageBox,
                             QHBoxLayout)
from PyQt5.QtNetwork import QTcpServer, QTcpSocket, QHostAddress, QAbstractSocket
from PyQt5.QtCore import pyqtSignal, QObject, Qt
from werkzeug.security import generate_password_hash, check_password_hash

from main.game import Game
from main.team_selection import apply_team_wire_to_my_player
from main.ui_player import myPlayer
from main.web_server import DEFAULT_WEB_PORT, WebServer

WAIT, START, END= 0,1,2
DISCONNECT, READY = 0,1
class ServerSignals(QObject):
    new_message = pyqtSignal(str)
    status_updated = pyqtSignal(str)


class Server(QTcpServer):
    # What wants a line written to a client, be it a game's thread (every log line and every
    # state), a client's thread (``resend``) or the window's thread itself: ``_write`` does it
    # on the thread of the window, which owns the clients' sockets, and in the order asked.
    # A QTcpSocket is a QObject and is to be used on its own thread only: written to from a
    # game's thread, a socket's notifiers were changed under the event loop's feet, Qt warned
    # ("Socket notifiers cannot be enabled or disabled from another thread"), and now and
    # then the loop of the window crashed or turned for ever.  The window's thread is made to
    # queue its own lines too: written at once, they overtook what a game's thread had asked
    # for a moment before, and a client was asked for a move after it was told the battle
    # was over.
    _writing = pyqtSignal(object, bytes)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._writing.connect(self._write, Qt.QueuedConnection)
        self.signals = ServerSignals()
        self.clients = []
        # {socket:client_key}
        self.client_key = {}
        # {client_key:msg}
        self.last_msg = {}
        # {game_id:game}
        self.games = {}
        # {game_id:[socket0,socket1]}
        self.game_clients = {}
        self.game_status = []
        self.game_waiting = None
        # {client_key:{'game_id':,'uid':,'status':}
        self.game_players = {}
        print('server init')
        self.game_id = 0
        # {username:password}
        # username = client_key
        self.users = {}
        # removed socket cuz wrong login
        self.removed_socket = []
        self.online_users = []
        # the game that waits for its second client: taken by one login at a time
        # (``verify_client`` runs in a thread per connection, ``handle_rematch`` on the window)
        self._waiting_lock = threading.Lock()
        # A seat's socket and the last state sent to it: the thread of the battle reads them
        # (``send_message``), the thread of a client that comes back replaces them
        # (``verify_client``).  One at a time: a state sent in between used to be lost.
        self._seats_lock = threading.Lock()

        # 在启动监听前由 connect_redis 赋值；启动前会 ping 测试
        self.redis_client = None
      #  self.executor = ThreadPoolExecutor(max_workers=4)
        self.lock = threading.Lock()
        self.log_counter_key = "log_counter"
        self.pending_team_wire = {}
        self.last_team_wire = {}

    def connect_redis(self, host='127.0.0.1', port=6380):
        """创建 Redis 连接并 ping；失败时抛出 redis 异常。"""
        client = redis.Redis(
            host=host,
            port=int(port),
            decode_responses=True,
            socket_connect_timeout=3,
            socket_timeout=3,
        )
        client.ping()
        self.redis_client = client

    def __del__(self):
      #  self.executor.shutdown(wait=True, cancel_futures=False)
        pass

    def flush_server(self):
        self.clients = []
        self.client_key = {}
        self.last_msg = {}
        self.game_temp = self.games
        # over a copy: told that it is over, the thread of a battle takes it off the list a
        # moment later (remove_game) while this is still going through it, which raised
        # RuntimeError in the slot of the window
        for game in list(self.games.values()):
            game.force_end(False)
        print('All games forced end since server close.')
        self.games = {}
        self.game_clients = {}
        self.game_status = []
        self.game_waiting = None
        self.game_players = {}
        self.game_id = 0
        self.pending_team_wire.clear()
        self.last_team_wire.clear()

    def create_redis_user(self,user_id, pwd):
        print(f'[Redis]Start create user: {user_id}')
        user_key = f"user:{user_id}"
        hashed_pwd = generate_password_hash(pwd)
        created = self.redis_client.hmset(
            user_key,
            mapping={
                "pwd": hashed_pwd,
                "win": 0,
                "total": 0
            }
        )
        if created:
            logs_key = f"logs:{user_id}"
            self.redis_client.delete(logs_key)
            print(f'[Redis]Finish create user: {user_id}')
            return True
        print(f'[Redis]Failed create user: {user_id}')
        return False

    def update_redis_result(self,user_id, win, log_id):
        # update win loss
        user_key = f"user:{user_id}"
        if win:
            self.redis_client.hincrby(user_key,'win',win)
        self.redis_client.hincrby(user_key, 'total', 1)
        # save log
        log_key = f"logs:{user_id}"
        self.redis_client.rpush(log_key,log_id)

    def get_redis_user(self,user_id):
        print(f'[Redis]Start find user: {user_id}')
        user_key = f"user:{user_id}"
       # logs_key = f"logs:{user_id}"

        user_data = self.redis_client.hgetall(user_key)
        print(f'[Redis]Find{user_data}')
        if user_data:
            print(f'[Redis]Find user: {user_id}')
            return user_data['pwd']
        print(f'[Redis]Not found user: {user_id}')
        return None

    def game_end(self,game_id,win_loss,log):
        log_id = self.redis_client.incr(self.log_counter_key)

        # 存储日志内容
        log_key = f"log:{log_id}"
        self.redis_client.set(log_key, log)

        self.update_redis_result(self.games[game_id].get_player(0).name, win_loss[0], log_id)
        self.update_redis_result(self.games[game_id].get_player(1).name, win_loss[1], log_id)

    def create_game(self):
        self.game_id += 1
        game_id = self.game_id
        game = Game(self.game_id,'online')
        game.set_server(self)
        game.start()
        self.games[game_id] = game
        self.game_clients[game_id]=[]
        return game

    def remove_game(self,game_id):
        # A battle can be ended from two threads at once, its own and the one that takes a
        # seat out: whoever comes second finds it gone.
        self.games.pop(game_id, None)
        self.game_clients.pop(game_id, None)
        print('remove game:',game_id)

    def gen_client_key(self,socket):
        #client_key = socket.peerAddress().toString() + str(socket.peerPort())
        #client_key = socket.socketDescriptor()
        if socket not in self.client_key:
            return None
        client_key = self.client_key[socket]
        return client_key

    def remove_player_timeout(self, client_key):
        client_info = self.game_players.get(client_key)
        if client_info is None:
            return                     # dealt with meanwhile: a rematch, or 停止服务器
        # get game_id and uid
        game_id,uid=client_info['game_id'],client_info['uid']
        game = self.games.get(game_id)
        if game is None:
            # The battle is over and gone: there is nothing to come back to.  (This used to
            # raise KeyError in the thread for every client that left after its battle.)
            del(self.game_players[client_key])
            return
        # wait for the client to come back if the battle is on
        if game.get_status() == START:
            print(client_info['status'])
            for _ in range(120):
                info = self.game_players.get(client_key)
                if info is None or info['status'] != DISCONNECT:
                    break                      # back again, or 停止服务器 cleared the seats
                time.sleep(1)
                print(client_key,' wait reconnect')

        # if client status DISCONNECT, delete client
        if self.game_players.get(client_key, {'status': READY})['status'] == DISCONNECT:
            # remove player from game
            try:
                game.remove_player(uid)
            finally:
                # delete client player info, whatever the game did: a seat that stays here
                # makes the next login of that name a reconnect to a battle that is gone,
                # and the client then waits for ever
                self.game_players.pop(client_key, None)

    # if a player disconnect after a game start, wait 300s until deletion
    # else, just remove player
    def remove_player(self, socket):
        client_key = self.gen_client_key(socket)
        # (A KeyError here is an exception in a Qt slot, and PyQt5 ends the process on one.)
        if client_key is None or client_key not in self.game_players:
            return                  # not logged in, or its seat was cleared already (停止服务器)
        # set client status DISCONNECT
        self.game_players[client_key]['status'] = DISCONNECT
        print('start remove')
        thread = Thread(target=self.remove_player_timeout, args=(client_key,))
        thread.start()


    def incomingConnection(self, socketDescriptor):
        client_socket = QTcpSocket(self)
        client_socket.setSocketDescriptor(socketDescriptor)
        self.clients.append(client_socket)

        client_socket.readyRead.connect(lambda: self.read_client(client_socket))
        client_socket.disconnected.connect(lambda: self.client_disconnected(client_socket))

        print('connect')
        thread = Thread(target=self.verify_client, args=(client_socket,))
        thread.start()

    @staticmethod
    def _parse_login_payload(data):
        if not data or data[0] != '$':
            raise ValueError('not login')
        body = data[1:].rstrip('\r\n')
        idx = body.find('$')
        if idx < 0:
            raise ValueError('bad login')
        username = body[:idx]
        rest = body[idx + 1:]
        if '|TEAM|' in rest:
            password, team_wire = rest.split('|TEAM|', 1)
            team_wire = team_wire.strip()
        else:
            password = rest
            team_wire = 'RANDOM'
        return username, password, team_wire

    def verify_client(self,client_socket):
        for _ in range(30):
            if client_socket in self.client_key:
                break
            if client_socket in self.removed_socket:
                self.removed_socket.remove(client_socket)
                return
            time.sleep(0.1)
            print('wait')

        # check if exist client key
        client_key = self.gen_client_key(client_socket)
        print('new connect client_key',client_key)
        if client_key is None:
            # Nothing was logged in within the wait (a probe of the port, a client that
            # hangs): no seat.  It used to get one without a name, and the next client to
            # log in was put in a game with it and waited for its lead for ever.
            return

        if client_key in self.game_players:
            # reconnect
            print(client_key,'reconnect!!')
            # The seat gets its new socket, and the client the newest state of its seat again,
            # under the lock in which a battle sends to the seat (``send_message``).  Sent a
            # moment before, that state is the one given again; a moment after, it goes to the
            # new socket.  In between it used to be dropped, and the client came back to the
            # state from before it left.
            with self._seats_lock:
                self.game_players[client_key]['status'] = READY
                uid = self.game_players[client_key]['uid']
                game_id = self.game_players[client_key]['game_id']
                if game_id in self.games:
                    self.game_clients[game_id][uid]= client_socket
                    self.resend(client_socket)
                elif client_key in self.last_msg:
                    # The battle ended and was taken off the server (remove_game) while the
                    # client was away: there is no seat to put its socket into.  It keeps its
                    # place (a rematch is how it goes on, as for a client that stayed) and is
                    # given the end of its battle again.  It used to raise KeyError here, in
                    # the thread of the connection, and the client then waited for ever.
                    self.resend(client_socket)
        else:
            # new client add into game.  Two clients that log in at the same moment used to
            # each find no game waiting and each make one, and then each waited for an
            # opponent for ever.
            with self._waiting_lock:
                if not self.game_waiting:
                    game = self.create_game()
                    self.game_waiting = game
                else:
                    game = self.game_waiting
                    self.game_waiting = None
                uid = game.add_player(player=None,name=client_key)

            self.game_players[client_key]={
                'uid':uid,
                'game_id':game.game_id,
                'status':READY
            }
            self.game_clients[game.game_id].insert(uid, client_socket)

        uid = self.game_players[client_key]['uid']
        game_id = self.game_players[client_key]['game_id']
        if game_id not in self.games:
            # the battle is over and gone (see above): there is no player to give the team to
            self.signals.status_updated.emit(f"New Connection: {client_socket.peerAddress().toString()}:{client_socket.peerPort()}")
            return
        pl = self.games[game_id].get_player(uid)
        if client_key in self.pending_team_wire:
            wire = self.pending_team_wire.pop(client_key)
            self.last_team_wire[client_key] = wire
        else:
            wire = self.last_team_wire.get(client_key, 'RANDOM')
        if isinstance(pl, myPlayer):
            apply_team_wire_to_my_player(pl, wire)
        else:
            pl._team_configured = True

        self.signals.status_updated.emit(f"New Connection: {client_socket.peerAddress().toString()}:{client_socket.peerPort()}")

    def client_disconnected(self, socket):
        client_key = self.gen_client_key(socket)
        if client_key:
            self.pending_team_wire.pop(client_key, None)
            self.last_team_wire.pop(client_key, None)
        if client_key and client_key in self.online_users:
            self.online_users.remove(client_key)
        self.signals.status_updated.emit(f"Client Disconnectd: {socket.peerAddress().toString()}:{socket.peerPort()}")
        if socket in self.clients:         # 停止服务器 empties the list while sockets are still open
            self.clients.remove(socket)
        self.remove_player(socket)
        socket.deleteLater()

    def handle_rematch(self, socket, team_wire=None):
        client_key = self.gen_client_key(socket)
        if not client_key or client_key not in self.game_players:
            return
        old_gid = self.game_players[client_key]['game_id']
        if old_gid in self.games:
            g = self.games[old_gid]
            if not g.end and g.get_status() != END:
                return
        del self.game_players[client_key]
        with self._waiting_lock:               # a client that logs in just now: see verify_client
            if not self.game_waiting:
                game = self.create_game()
                self.game_waiting = game
            else:
                game = self.game_waiting
                self.game_waiting = None
            uid = game.add_player(player=None, name=client_key)
        self.game_players[client_key] = {
            'uid': uid,
            'game_id': game.game_id,
            'status': READY,
        }
        self.game_clients[game.game_id].insert(uid, socket)
        pl = self.games[game.game_id].get_player(uid)
        if team_wire is not None:
            self.last_team_wire[client_key] = team_wire if team_wire else 'RANDOM'
        wire = self.last_team_wire.get(client_key, 'RANDOM')
        if isinstance(pl, myPlayer):
            apply_team_wire_to_my_player(pl, wire)
        else:
            pl._team_configured = True
        self.signals.status_updated.emit(f'Rematch queue: {client_key}')

    # what a client writes once it is logged in: an action (str() of a dict of two whole
    # numbers), __SURRENDER__, or a rematch with its team; and where the next one starts
    # (neither a team in the wire form nor base64 holds a "{" or "__")
    _ACTION_TEXT = re.compile(r"\{\s*['\"]type['\"]\s*:\s*\d+\s*,\s*['\"]item['\"]\s*:\s*\d+\s*\}")
    _NEXT_MESSAGE = re.compile(r"\{|__SURRENDER__|__REMATCH__")

    @classmethod
    def split_messages(cls, data):
        """The messages a logged-in client wrote in ``data``, one at a time.  A socket hands
        over what has arrived, so two sent close together (an action, then a surrender at
        once) come as one, and read as one they were neither of them."""
        messages = []
        data = data.strip()
        while data.startswith(('__SURRENDER__', '__REMATCH__')) or data[:1] == '{':
            if data.startswith('__SURRENDER__'):
                messages.append('__SURRENDER__')
                data = data[len('__SURRENDER__'):].lstrip()
            elif data.startswith('__REMATCH__'):
                following = cls._NEXT_MESSAGE.search(data, len('__REMATCH__'))
                end = following.start() if following else len(data)
                messages.append(data[:end].rstrip())
                data = data[end:].lstrip()
            else:
                action = cls._ACTION_TEXT.match(data)
                if action is None:
                    break                   # not an action as the clients write them: read as before
                messages.append(action.group(0))
                data = data[action.end():].lstrip()
        if data:
            messages.append(data)
        return messages

    def _unreadable(self, data, error):
        """An exception that leaves a slot of the event loop ends the process (PyQt5 hands it
        on to qFatal): a message the server cannot read is said in the window instead."""
        self.signals.new_message.emit(f'Client: could not read {data!r} ({error!r})')

    def read_client(self, socket):
        print('read client')
        while socket.bytesAvailable() > 0:
            data = socket.readAll().data().decode('utf-8')
            try:
                self._read_data(socket, data)
            except Exception as e:
                self._unreadable(data, e)

    def _read_data(self, socket, data):
        print('recieve data:', data)
        # new incoming socket with auth
        if data[0] == '$':
            try:
                username, password, team_wire = self._parse_login_payload(data)
            except ValueError:
                self._turn_away(socket, 'Invalid login packet')
                return
            client_key = username
            print('Incoming user', username, password, 'team', team_wire[:40] if len(team_wire) > 40 else team_wire)
            cur_pwd = self.get_redis_user(username)
            if cur_pwd:
                if client_key in self.online_users:
                    self._turn_away(socket, f'User: {username} is already online!')
                    return
                elif not check_password_hash(cur_pwd, password):
                    self._turn_away(socket, f'Wrong Password for user: {username}!')
                    return
            else:
                self.create_redis_user(username, password)

            self.pending_team_wire[client_key] = team_wire
            self.online_users.append(username)
            keys_to_update = [k for k, v in self.client_key.items() if v == client_key]
            if len(keys_to_update) > 0:
                self.client_key.pop(keys_to_update[0])
            self.client_key[socket] = client_key
        else:
            # current exist connection
            client_key = self.gen_client_key(socket)
            if client_key is None or client_key not in self.game_players:
                return
            for message in self.split_messages(data):
                self._read_move(socket, client_key, message)

    def _read_move(self, socket, client_key, data):
        """One message of a client that is logged in: an action, a surrender, a rematch."""
        try:
            data_stripped = data.strip()
            if data_stripped.startswith('__REMATCH__'):
                tw = None
                prefix = '__REMATCH__|TEAM|'
                if data_stripped.startswith(prefix):
                    tw = data_stripped[len(prefix):]
                self.handle_rematch(socket, tw)
                return
            game_id = self.game_players[client_key]['game_id']
            if game_id not in self.games:
                return
            uid = self.game_players[client_key]['uid']
            if data_stripped == '__SURRENDER__':
                self.games[game_id].surrender(uid)
                self.signals.new_message.emit(f"Client: __SURRENDER__ uid={uid}")
            else:
                self.games[game_id].send_action(uid, eval(data))
                self.signals.new_message.emit(f"Client: {data}")
        except Exception as e:
            self._unreadable(data, e)

    def _write(self, client, cell):
        """Write ``cell`` to ``client`` on the thread that owns its socket (``_writing``); the
        window's thread calls it itself for a client it is about to turn away."""
        try:
            if client.state() == QTcpSocket.ConnectedState:
                client.write(cell)
                client.flush()
        except RuntimeError:
            return                  # the socket is gone: its client left and it was deleted

    def resend(self,client):
        client_key = self.client_key[client]
        self._writing.emit(client, self.last_msg[client_key])

    def _turn_away(self, socket, why):
        """Tell a client that is not let in why, and close its line (on the window's thread:
        the line is written at once, it would not be read after the socket is closed)."""
        self._write(socket, ('~' + why).encode('utf-8'))
        self.removed_socket.append(socket)
        socket.close()

    def send_message(self, message, game_id=1, uid=None):
        """``uid is None``: a line to every client that is logged in.  Otherwise the state of
        one seat (``game_id``, ``uid``), which is also what that client is given again when
        it comes back (``resend``)."""
        print('send message game_id',game_id,'uid',uid)
        print(self.game_clients)
        # TO DELETE
        # split message into pieces
        # {'msg_id':,'val':}
        # split_size = 993
        #  split_num = int((len(message)-1)/split_size)+1
        #  split_msg = []
        #  for i in range(split_num):
        #       split_msg.append({'id':f'{i:02d}','end':0,'val':message[i*split_size:(i+1)*split_size]})
        #  split_msg[-1]['end']=1
        #  target_clients = self.game_clients[game_id] if uid is None else [self.game_clients[game_id][uid]]
        cell = (str(message) + '^').encode('utf-8')
        if uid is None:
            # a line to every client that is logged in: not a state, nothing a client that
            # comes back is given again
            for client in list(self.clients):
                if self.client_key.get(client) is not None:
                    self._writing.emit(client, cell)
            return
        # the state of one seat: written to its socket while that is connected (``_write``
        # leaves a socket that is gone alone), and kept whatever became of the socket: it is
        # what the client is given again when it comes back (``resend``).  Kept only for a
        # connected socket, a client that came back found the state from before it left.
        # Under the lock of the seats: a client that comes back replaces the socket of its
        # seat meanwhile (``verify_client``).
        with self._seats_lock:
            client, client_key = self._seat(game_id, uid)
            if client is None or client_key is None:
                return                # the battle is off the server, or the seat has no client (yet)
            self.last_msg[client_key] = cell
            self._writing.emit(client, cell)

    def _seat(self, game_id, uid):
        """``(socket, name)`` of a seat.  The name is on the socket that is in the seat, except
        while the client is coming back: its login line has moved the name to its new socket,
        which is put into the seat a moment later (``verify_client``).  The seat's name is
        looked up in ``game_players`` then, so that what the battle sends it is not dropped.
        ``(None, None)`` when the server lists the battle no more (it is over, 停止服务器)
        while its thread still sends."""
        sockets = self.game_clients.get(game_id)
        if sockets is None or uid >= len(sockets):
            return None, None
        socket = sockets[uid]
        name = self.client_key.get(socket)
        if name is None:
            for key, seat in list(self.game_players.items()):
                if seat['game_id'] == game_id and seat['uid'] == uid:
                    return socket, key
        return socket, name

class ServerWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("TCP服务器")
        self.resize(600, 400)

        self.central_widget = QWidget()
        self.setCentralWidget(self.central_widget)
        self.layout = QVBoxLayout(self.central_widget)

        # 状态标签
        self.status_label = QLabel("服务器未启动")
        self.layout.addWidget(self.status_label)

        # 消息显示区域
        self.message_display = QTextEdit()
        self.message_display.setReadOnly(True)
        self.layout.addWidget(self.message_display)

        listen_row = QHBoxLayout()
        listen_row.addWidget(QLabel("监听端口:"))
        self.listen_port_input = QLineEdit("12345")
        listen_row.addWidget(self.listen_port_input)
        self.layout.addLayout(listen_row)

        # 网页客户端的端口：浏览器打开 http://<本机地址>:<端口>/ 就是另一个 client
        web_row = QHBoxLayout()
        web_row.addWidget(QLabel("网页端口:"))
        self.web_port_input = QLineEdit(str(DEFAULT_WEB_PORT))
        web_row.addWidget(self.web_port_input)
        self.layout.addLayout(web_row)

        redis_row = QHBoxLayout()
        redis_row.addWidget(QLabel("Redis 端口:"))
        self.redis_port_input = QLineEdit("6380")
        redis_row.addWidget(self.redis_port_input)
        self.layout.addLayout(redis_row)

        # 输入区域
        self.message_input = QLineEdit()
        self.message_input.setPlaceholderText("输入消息...")
        self.message_input.returnPressed.connect(self.send_message)
        self.layout.addWidget(self.message_input)

        # 发送按钮
        self.send_button = QPushButton("发送")
        self.send_button.clicked.connect(self.send_message)
        self.layout.addWidget(self.send_button)

        # 启动服务器按钮
        self.start_button = QPushButton("启动服务器")
        self.start_button.clicked.connect(self.start_server)
        self.layout.addWidget(self.start_button)

        # 服务器实例
        self.server = Server()
        self.server.signals.new_message.connect(self.update_messages)
        self.server.signals.status_updated.connect(self.update_status)
        self.web = None                  # 随服务器一起启动的网页客户端（main/web_server.py）

    def _parse_port(self, text, default, label):
        s = (text or "").strip()
        if not s:
            return default, None
        try:
            p = int(s)
        except ValueError:
            return None, f"{label}必须是有效的整数"
        if not (1 <= p <= 65535):
            return None, f"{label}必须在 1～65535 之间"
        return p, None

    def start_server(self):
        """启动服务器"""
        if not self.server.isListening():
            listen_port, err = self._parse_port(
                self.listen_port_input.text(), 12345, "监听端口"
            )
            if err:
                QMessageBox.warning(self, "配置错误", err)
                return
            redis_port, err = self._parse_port(
                self.redis_port_input.text(), 6380, "Redis 端口"
            )
            if err:
                QMessageBox.warning(self, "配置错误", err)
                return
            web_port, err = self._parse_port(
                self.web_port_input.text(), DEFAULT_WEB_PORT, "网页端口"
            )
            if err:
                QMessageBox.warning(self, "配置错误", err)
                return
            try:
                self.server.connect_redis('127.0.0.1', redis_port)
            except redis.exceptions.RedisError as e:
                QMessageBox.critical(
                    self,
                    "Redis 不可用",
                    f"无法连接 Redis（127.0.0.1:{redis_port}），服务器未启动。\n{e}",
                )
                return
            except OSError as e:
                QMessageBox.critical(
                    self,
                    "Redis 不可用",
                    f"无法连接 Redis（127.0.0.1:{redis_port}），服务器未启动。\n{e}",
                )
                return
            if self.server.listen(QHostAddress.Any, listen_port):
                self.status_label.setText(
                    f"服务器在端口 {listen_port} 上监听（Redis 127.0.0.1:{redis_port}）"
                )
                self.start_button.setText("停止服务器")
                self.start_web(web_port)
            else:
                self.status_label.setText(f"无法启动服务器: {self.server.errorString()}")
        else:
            self.stop_web()
            self.server.close()
            self.server.flush_server()
            self.status_label.setText("服务器已停止")
            self.start_button.setText("启动服务器")

    def start_web(self, port):
        """随游戏服务器启动网页客户端：对战服务器照常监听，浏览器经它加入"""
        web = WebServer('0.0.0.0', port, game_host='127.0.0.1', game_port=self.server.serverPort())
        try:
            web.start()
        except OSError as e:
            QMessageBox.warning(
                self, "网页客户端",
                f"网页客户端未能在端口 {port} 上启动（对战服务器照常运行）。\n{e}",
            )
            return
        self.web = web
        self.status_label.setText(self.status_label.text() + f"\n网页客户端: {web.url}")

    def stop_web(self):
        """停止网页客户端：已打开的页面会断开"""
        web, self.web = self.web, None
        if web is not None:
            web.stop()

    def closeEvent(self, event):
        self.stop_web()
        super().closeEvent(event)

    def send_message(self):
        """发送消息"""
        message = self.message_input.text().strip()
        if message and self.server.isListening():
            self.server.send_message('~'+message)
            self.message_display.append(f"服务器: {message}")
            self.message_input.clear()

    def update_messages(self, message):
        """更新消息显示"""
        self.message_display.append(message)


    def update_status(self, status):
        """更新状态显示"""
        self.message_display.append(f"[状态] {status}")


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = ServerWindow()
    window.show()
    sys.exit(app.exec_())