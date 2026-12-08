"""Stand-ins the tests and the tools share: what the program talks to, from the other end of a
socket, small enough to read at one sitting.

``_ThreadedSocket`` is a little server on the loopback interface; ``_FakeRedis`` is the part of
Redis ``main/server.py`` speaks to (strings, hashes, lists, RESP2 or RESP3); ``WsClient`` is a
WebSocket connection as a browser opens one.  They were in ``tests/test_web_server.py`` until
stage 4, batch 4a (2026-12-07), and are here because ``tools/wire.py`` records what the servers
put on the wire through them too.
"""

import base64
import json
import os
import socket
import struct
import threading
import time


class _ThreadedSocket(threading.Thread):
    """A small server on the loopback interface: ``port`` is where it listens."""

    daemon = True

    def __init__(self):
        threading.Thread.__init__(self)
        self.sock = socket.socket()
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(('127.0.0.1', 0))
        self.sock.listen(16)
        self.port = self.sock.getsockname()[1]
        self.lock = threading.Lock()
        self.conns = []
        self.start()

    def run(self):
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            with self.lock:
                self.conns.append(conn)
            threading.Thread(target=self.serve, args=(conn,), daemon=True).start()

    def serve(self, conn):
        raise NotImplementedError

    def _forget(self, conn):
        with self.lock:
            if conn in self.conns:
                self.conns.remove(conn)

    def stop(self):
        self.sock.close()
        with self.lock:
            conns, self.conns = list(self.conns), []
        for conn in conns:
            try:
                conn.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            conn.close()


class _FakeRedis(_ThreadedSocket):
    """The part of Redis ``main/server.py`` speaks to: strings, hashes, lists, in RESP2 or
    in RESP3 as the client asks (redis-py 5 and later start with ``HELLO 3``)."""

    def __init__(self):
        _ThreadedSocket.__init__(self)
        self.strings, self.hashes, self.lists = {}, {}, {}

    def serve(self, conn):
        f = conn.makefile('rb')
        proto = 2
        try:
            while True:
                line = f.readline()
                if not line.startswith(b'*'):
                    return
                args = [self._arg(f) for _ in range(int(line[1:]))]
                if args and args[0].upper() == 'HELLO':
                    proto = int(args[1]) if len(args) > 1 and args[1].isdigit() else 2
                conn.sendall(self._answer(args, proto))
        except (OSError, ValueError):
            return
        finally:
            self._forget(conn)
            conn.close()

    @staticmethod
    def _arg(f):
        length = int(f.readline()[1:])
        return f.read(length + 2)[:length].decode('utf-8')

    @staticmethod
    def _bulk(value):
        data = str(value).encode('utf-8')
        return b'$%d\r\n%s\r\n' % (len(data), data)

    def _answer(self, args, proto):
        name, key = args[0].upper(), (args[1] if len(args) > 1 else None)
        with self.lock:
            if name == 'PING':
                return b'+PONG\r\n'
            if name == 'HELLO':
                return (b'%%7\r\n$6\r\nserver\r\n$5\r\nredis\r\n$7\r\nversion\r\n$5\r\n7.2.4\r\n'
                        b'$5\r\nproto\r\n:%d\r\n$2\r\nid\r\n:1\r\n$4\r\nmode\r\n$10\r\nstandalone\r\n'
                        b'$4\r\nrole\r\n$6\r\nmaster\r\n$7\r\nmodules\r\n*0\r\n' % proto)
            if name == 'HMSET':
                self.hashes[key] = dict(zip(args[2::2], args[3::2]))
                return b'+OK\r\n'
            if name == 'HGETALL':
                pairs = sorted(self.hashes.get(key, {}).items())
                if proto == 3:                      # a map
                    return b'%%%d\r\n' % len(pairs) + b''.join(
                        self._bulk(field) + self._bulk(value) for field, value in pairs)
                items = [item for pair in pairs for item in pair]
                return b'*%d\r\n' % len(items) + b''.join(self._bulk(item) for item in items)
            if name == 'HINCRBY':                   # every value is kept as text, as Redis keeps it
                value = self.hashes.setdefault(key, {})
                value[args[2]] = str(int(value.get(args[2], 0)) + int(args[3]))
                return b':%s\r\n' % value[args[2]].encode('ascii')
            if name in ('INCR', 'INCRBY'):          # redis-py writes INCR as INCRBY key 1
                self.strings[key] = str(int(self.strings.get(key, 0)) + (int(args[2]) if name == 'INCRBY' else 1))
                return b':%s\r\n' % self.strings[key].encode('ascii')
            if name == 'SET':
                self.strings[key] = args[2]
                return b'+OK\r\n'
            if name == 'RPUSH':
                self.lists.setdefault(key, []).append(args[2])
                return b':%d\r\n' % len(self.lists[key])
            if name == 'DEL':
                found = int(key in self.strings) + int(key in self.hashes) + int(key in self.lists)
                for store in (self.strings, self.hashes, self.lists):
                    store.pop(key, None)
                return b':%d\r\n' % found
            return b'+OK\r\n'                     # what redis-py asks when it connects (CLIENT SETINFO, ...)


class WsClient(object):
    """A WebSocket connection as a browser opens one, for the tests."""

    def __init__(self, port, path, origin=None, timeout=15):
        self.status, self.close_code, self.closed = 0, None, False
        self.headers, self.body = {}, ''
        self.sock = None
        self._buf = b''
        sock = socket.create_connection(('127.0.0.1', port), timeout=timeout)
        try:
            key = self.key = base64.b64encode(os.urandom(16)).decode('ascii')
            lines = ['GET %s HTTP/1.1' % path, 'Host: 127.0.0.1:%d' % port, 'Upgrade: websocket',
                     'Connection: Upgrade', 'Sec-WebSocket-Key: ' + key, 'Sec-WebSocket-Version: 13']
            if origin is not None:
                lines.append('Origin: ' + origin)
            sock.sendall(('\r\n'.join(lines) + '\r\n\r\n').encode('ascii'))
            head = b''
            while b'\r\n\r\n' not in head:
                chunk = sock.recv(4096)
                if not chunk:
                    raise EOFError('no answer to the handshake')
                head += chunk
            head, _, self._buf = head.partition(b'\r\n\r\n')
            self.status = int(head.split(b' ', 2)[1])
            for line in head.split(b'\r\n')[1:]:
                name, _, value = line.partition(b':')
                self.headers[name.strip().lower().decode('latin-1')] = value.strip().decode('latin-1')
            if self.status == 101:
                self.accept = self.headers['sec-websocket-accept']
                self.sock = sock                 # from here on it carries frames
                sock.settimeout(None)
                return
            # the answer is an ordinary HTTP one: read its body and give up the socket
            need = int(self.headers.get('content-length', 0)) - len(self._buf)
            while need > 0:
                chunk = sock.recv(4096)
                if not chunk:
                    break
                self._buf += chunk
                need -= len(chunk)
            self.body = self._buf.decode('utf-8', 'replace')
        except Exception:
            sock.close()
            raise
        sock.close()
        self.closed = True

    def _exact(self, n):
        while len(self._buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise EOFError('the server closed the connection')
            self._buf += chunk
        data, self._buf = self._buf[:n], self._buf[n:]
        return data

    def frame(self, timeout=5.0):
        """``(fin, opcode, payload)`` of the next frame, or None when nothing came in time
        (``EOFError`` when the server closed the connection)."""
        self.sock.settimeout(timeout)
        try:
            head = self._exact(2)
        except socket.timeout:
            return None
        finally:
            self.sock.settimeout(None)
        fin, opcode, length = bool(head[0] & 0x80), head[0] & 0x0F, head[1] & 0x7F
        if length == 126:
            length = struct.unpack('>H', self._exact(2))[0]
        elif length == 127:
            length = struct.unpack('>Q', self._exact(8))[0]
        mask = self._exact(4) if head[1] & 0x80 else None
        payload = self._exact(length)
        if mask:
            payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        return fin, opcode, payload

    def send_raw(self, data):
        self.sock.sendall(data)

    def send_frame(self, fin, opcode, payload):
        """One masked frame, as a browser sends."""
        mask = os.urandom(4)
        n = len(payload)
        size = n if n < 126 else 126 if n < 65536 else 127
        head = bytes([(0x80 if fin else 0) | opcode, 0x80 | size])     # the high bit: masked
        if size == 126:
            head += struct.pack('>H', n)
        elif size == 127:
            head += struct.pack('>Q', n)
        self.send_raw(head + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload)))

    def send(self, message):
        """One text frame holding ``message`` as JSON."""
        self.send_frame(True, 0x1, json.dumps(message).encode('utf-8'))

    def recv(self, timeout=5.0, pump=None):
        """The next text message as JSON (a binary one as bytes), or None when nothing came
        within ``timeout`` or the server closed the connection (``close_code`` says how).
        ``pump`` runs while waiting: the game server needs the Qt event loop."""
        if self.sock is None:
            return None
        end = time.time() + timeout
        parts, kind = [], None
        while True:
            left = end - time.time()
            try:
                got = self.frame(timeout=min(0.02, left) if left > 0 else 0.001)
            except (OSError, EOFError, struct.error, ValueError):
                self.closed = True
                return None
            if got is None:
                if pump is not None:
                    pump()
                if time.time() >= end:
                    return None
                continue
            fin, opcode, payload = got
            if opcode == 0x8:
                self.close_code = struct.unpack('>H', payload[:2])[0] if len(payload) >= 2 else None
                self.closed = True
                try:
                    self.send_frame(True, 0x8, b'')        # answered in kind
                except OSError:
                    pass
                return None
            if opcode == 0x9:                              # a ping is answered with a pong
                self.send_frame(True, 0xA, payload)
                continue
            if opcode in (0x1, 0x2):
                parts, kind = [payload], opcode
            elif opcode == 0x0 and kind is not None:
                parts.append(payload)                      # a continuation
            else:
                continue
            if fin:
                data = b''.join(parts)
                return json.loads(data.decode('utf-8')) if kind == 0x1 else data

    def close(self):
        """End the connection as a page that is closed does."""
        if self.sock is None:
            return
        try:
            self.send_frame(True, 0x8, b'')
        except OSError:
            pass
        self.drop()

    def drop(self):
        """End the connection without a word, as a browser that crashes does."""
        if self.sock is None:
            return
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.sock.close()
        self.sock = None
        self.closed = True
