import sys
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

WAIT, START, END= 0,1,2
DISCONNECT, READY = 0,1
class ServerSignals(QObject):
    new_message = pyqtSignal(str)
    status_updated = pyqtSignal(str)


class Server(QTcpServer):
    def __init__(self, parent=None):
        super().__init__(parent)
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
        for game in self.games.values():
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
        del self.games[game_id]
        del self.game_clients[game_id]
        print('remove game:',game_id)

    def gen_client_key(self,socket):
        #client_key = socket.peerAddress().toString() + str(socket.peerPort())
        #client_key = socket.socketDescriptor()
        if socket not in self.client_key:
            return None
        client_key = self.client_key[socket]
        return client_key

    def remove_player_timeout(self,client_key):
        # get game_id and uid
        client_info = self.game_players[client_key]
        game_id,uid=client_info['game_id'],client_info['uid']
        # wait 300s to re-connect if game start
        if self.games[game_id].get_status() == START:
            print(self.game_players[client_key]['status'])
            for _ in range(120):
                if self.game_players[client_key]['status'] != DISCONNECT:
                    break
                time.sleep(1)
                print(client_key,' wait reconnect')

        # if client status DISCONNECT, delete client
        if self.game_players[client_key]['status'] == DISCONNECT:
            # remove player from game
            self.games[game_id].remove_player(uid)
            # delete client player info
            del(self.game_players[client_key])

    # if a player disconnect after a game start, wait 300s until deletion
    # else, just remove player
    def remove_player(self, socket):
        # set client status DISCONNECT
        client_key = self.gen_client_key(socket)
        if client_key is None:
            return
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

        if client_key in self.game_players:
            # reconnect
            print(client_key,'reconnect!!')
            self.game_players[client_key]['status'] = READY
            uid = self.game_players[client_key]['uid']
            game_id = self.game_players[client_key]['game_id']
            self.game_clients[game_id][uid]= client_socket
            self.resend(client_socket)
        else:
            # new client add into game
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

    def read_client(self, socket):
        print('read client')
        while socket.bytesAvailable() > 0:
            data = socket.readAll().data().decode('utf-8')
            print('recieve data:', data)
            # new incoming socket with auth
            if data[0] == '$':
                try:
                    username, password, team_wire = self._parse_login_payload(data)
                except ValueError:
                    self.send_signal(socket, 'Invalid login packet')
                    self.removed_socket.append(socket)
                    socket.close()
                    return
                client_key = username
                print('Incoming user', username, password, 'team', team_wire[:40] if len(team_wire) > 40 else team_wire)
                cur_pwd = self.get_redis_user(username)
                if cur_pwd:
                    if client_key in self.online_users:
                        self.send_signal(socket, f'User: {username} is already online!')
                        self.removed_socket.append(socket)
                        socket.close()
                        return
                    elif not check_password_hash(cur_pwd, password):
                        self.send_signal(socket,f'Wrong Password for user: {username}!')
                        self.removed_socket.append(socket)
                        socket.close()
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
                    continue
                data_stripped = data.strip()
                if data_stripped.startswith('__REMATCH__'):
                    tw = None
                    prefix = '__REMATCH__|TEAM|'
                    if data_stripped.startswith(prefix):
                        tw = data_stripped[len(prefix):]
                    self.handle_rematch(socket, tw)
                    continue
                game_id = self.game_players[client_key]['game_id']
                if game_id not in self.games:
                    continue
                uid = self.game_players[client_key]['uid']
                if data_stripped == '__SURRENDER__':
                    self.games[game_id].surrender(uid)
                    self.signals.new_message.emit(f"Client: __SURRENDER__ uid={uid}")
                else:
                    self.games[game_id].send_action(uid, eval(data))
                    self.signals.new_message.emit(f"Client: {data}")

    def resend(self,client):
        client_key = self.client_key[client]
        client.write(self.last_msg[client_key])
        client.flush()

    def send_signal(self,client,msg):
        msg = '~' + msg
        cell = msg.encode('utf-8')
        client.write(cell)
        client.flush()

    def send_message(self, message, game_id=1, uid=None):
        # if uid is None, send to all clients of Game game_id
        # else only send to client uid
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
        if uid is None:
            target_clients = self.clients
        else :
            target_clients = [self.game_clients[game_id][uid]]
        for client in target_clients:
            if client in self.clients and client.state() == QTcpSocket.ConnectedState:
             #   for msg in split_msg:
                    msg = str(message)+'^'
                    cell = msg.encode('utf-8')
                    self.last_msg[self.client_key[client]] = cell
                    client.write(cell)
                    client.flush()
        # NO NEED since split with '^'
        # avoid two or more message in one time
        # time.sleep(0.1)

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
            else:
                self.status_label.setText(f"无法启动服务器: {self.server.errorString()}")
        else:
            self.server.close()
            self.server.flush_server()
            self.status_label.setText("服务器已停止")
            self.start_button.setText("启动服务器")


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