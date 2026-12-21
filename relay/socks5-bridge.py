#!/usr/bin/env python3
"""Minimal SOCKS5 -> HTTP CONNECT bridge for the ngrok agent.

Listens on 127.0.0.1:1080 (SOCKS5, no auth, CONNECT only) and chains each
connection through the VM's mandatory egress HTTP proxy (198.19.0.1:3128)
using HTTP CONNECT, then pipes bytes both ways. Exists because ngrok's
free plan rejects agents declaring an http/s proxy (ERR_NGROK_9009) while
SOCKS5 proxying is a supported agent capability; the VM has no other
egress path. No credentials are handled or stored here.
"""
import select
import socket
import struct
import sys
import threading

LISTEN = ("127.0.0.1", 1080)
PROXY = ("198.19.0.1", 3128)


def recv_exact(sock, n):
    buf = b""
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("eof")
        buf += chunk
    return buf


def pipe(a, b):
    socks = [a, b]
    try:
        while True:
            r, _, _ = select.select(socks, [], [], 120)
            if not r:
                break
            for s in r:
                data = s.recv(65536)
                if not data:
                    return
                (b if s is a else a).sendall(data)
    except OSError:
        return
    finally:
        for s in socks:
            try:
                s.close()
            except OSError:
                pass


def handle(client):
    try:
        ver, nmethods = recv_exact(client, 2)
        if ver != 5:
            return
        recv_exact(client, nmethods)
        client.sendall(b"\x05\x00")  # no auth
        ver, cmd, _rsv, atyp = recv_exact(client, 4)
        if ver != 5 or cmd != 1:  # CONNECT only
            client.sendall(b"\x05\x07\x00\x01\x00\x00\x00\x00\x00\x00")
            return
        if atyp == 1:
            host = socket.inet_ntoa(recv_exact(client, 4))
        elif atyp == 3:
            ln = recv_exact(client, 1)[0]
            host = recv_exact(client, ln).decode()
        elif atyp == 4:
            host = socket.inet_ntop(socket.AF_INET6, recv_exact(client, 16))
        else:
            return
        port = struct.unpack(">H", recv_exact(client, 2))[0]

        upstream = socket.create_connection(PROXY, timeout=20)
        req = f"CONNECT {host}:{port} HTTP/1.1\r\nHost: {host}:{port}\r\n\r\n".encode()
        upstream.sendall(req)
        resp = b""
        while b"\r\n\r\n" not in resp:
            chunk = upstream.recv(4096)
            if not chunk:
                raise ConnectionError("proxy closed during CONNECT")
            resp += chunk
        status = resp.split(b"\r\n", 1)[0]
        if b" 200 " not in status:
            client.sendall(b"\x05\x05\x00\x01\x00\x00\x00\x00\x00\x00")
            upstream.close()
            return
        client.sendall(b"\x05\x00\x00\x01\x00\x00\x00\x00\x00\x00")
        pipe(client, upstream)
    except (OSError, ConnectionError):
        try:
            client.close()
        except OSError:
            pass


def main():
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(LISTEN)
    srv.listen(64)
    print(f"socks5 bridge listening on {LISTEN[0]}:{LISTEN[1]} -> {PROXY[0]}:{PROXY[1]}", flush=True)
    while True:
        client, _ = srv.accept()
        threading.Thread(target=handle, args=(client,), daemon=True).start()


if __name__ == "__main__":
    sys.exit(main())
