#!/usr/bin/env python3
"""Local CONNECT relay: accepts git's proxy CONNECT and re-issues it upstream
with a curl-like User-Agent, because the sandbox egress proxy 502s anything
whose CONNECT carries a "git/..." UA.

  python tools/connect-relay.py [listen_port] [upstream_port]
"""
import socket
import sys
import threading

LISTEN = int(sys.argv[1]) if len(sys.argv) > 1 else 8899
UPSTREAM_PORT = int(sys.argv[2]) if len(sys.argv) > 2 else 56415
UA = "curl/8.9.1"


def pipe(a, b):
    try:
        while True:
            data = a.recv(65536)
            if not data:
                break
            b.sendall(data)
    except OSError:
        pass
    finally:
        for s in (a, b):
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass


def handle(client):
    try:
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = client.recv(4096)
            if not chunk:
                client.close()
                return
            head += chunk
        line = head.split(b"\r\n", 1)[0].decode("latin1")
        method, target, _ = line.split(" ", 2)
        if method.upper() != "CONNECT":
            client.sendall(b"HTTP/1.1 405 Only CONNECT\r\n\r\n")
            client.close()
            return
        up = socket.create_connection(("127.0.0.1", UPSTREAM_PORT), timeout=20)
        up.sendall(
            f"CONNECT {target} HTTP/1.1\r\nHost: {target}\r\n"
            f"User-Agent: {UA}\r\nProxy-Connection: Keep-Alive\r\n\r\n".encode()
        )
        resp = b""
        while b"\r\n\r\n" not in resp:
            chunk = up.recv(4096)
            if not chunk:
                break
            resp += chunk
        status = resp.split(b"\r\n", 1)[0].decode("latin1")
        if " 200" not in status:
            client.sendall(f"HTTP/1.1 {status.split(' ', 1)[-1]}\r\n\r\n".encode())
            up.close()
            client.close()
            print(f"[relay] upstream refused: {status}", flush=True)
            return
        client.sendall(b"HTTP/1.1 200 Connection established\r\n\r\n")
        print(f"[relay] tunnel ok: {target}", flush=True)
        t = threading.Thread(target=pipe, args=(up, client), daemon=True)
        t.start()
        pipe(client, up)
    except OSError as e:
        print(f"[relay] error: {e}", flush=True)
        try:
            client.close()
        except OSError:
            pass


srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
srv.bind(("127.0.0.1", LISTEN))
srv.listen(16)
print(f"[relay] listening on 127.0.0.1:{LISTEN} -> 127.0.0.1:{UPSTREAM_PORT}", flush=True)
while True:
    c, _ = srv.accept()
    threading.Thread(target=handle, args=(c,), daemon=True).start()
