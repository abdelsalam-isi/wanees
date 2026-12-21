#!/usr/bin/env python3
"""Local reframing proxy for the zrok API path.

Why this exists (proven 2026-12-02): the VM egress MITM proxy hangs on
HTTP/1.1 keep-alive POSTs to api-v2.zrok.io (request sent, response
never arrives); the same POST with `Connection: close` (or HTTP/1.0,
or chunked) answers in ~1.1s. Go's http client (zrok CLI) sends
HTTP/1.1 + Content-Length and cannot be told externally to close.

This proxy listens on 127.0.0.1:8899 and is used as HTTPS_PROXY by
zrok processes only. For CONNECT api-v2.zrok.io it terminates TLS
with a local CA (trusted by zrok via SSL_CERT_FILE bundle), rewrites
each request to `Connection: close`, and forwards it through the
egress proxy. For every other CONNECT (e.g. Ziti edge routers) it
blind-relays bytes untouched, so the data path is tested exactly as
the egress proxy handles it.

No credentials are handled here; TLS to the egress proxy uses system
roots (the egress MITM CA is in the system store).
"""
import socket
import ssl
import sys
import threading
import time

LISTEN = ("127.0.0.1", 8899)
EGRESS = ("198.19.0.1", 3128)
REFRAME_HOSTS = {"api-v2.zrok.io"}
CERT = "/home/hatch/workspace/wanees-relay/zrok-setup/certs/api.crt"
KEY = "/home/hatch/workspace/wanees-relay/zrok-setup/certs/api.key"
LOG = "/home/hatch/workspace/wanees-relay/zrok-setup/reframe-proxy.log"

log_lock = threading.Lock()


def log(msg):
    line = f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())} {msg}\n"
    with log_lock:
        with open(LOG, "a") as f:
            f.write(line)


def read_until(sock, marker, limit=65536):
    buf = b""
    while marker not in buf:
        chunk = sock.recv(4096)
        if not chunk:
            break
        buf += chunk
        if len(buf) > limit:
            break
    return buf


def read_exact(sock, n):
    buf = b""
    while len(buf) < n:
        chunk = sock.recv(min(65536, n - len(buf)))
        if not chunk:
            break
        buf += chunk
    return buf


def read_chunked(sock):
    body = b""
    raw = b""
    while True:
        line = b""
        while not line.endswith(b"\r\n"):
            c = sock.recv(1)
            if not c:
                return body, raw
            line += c
        raw += line
        size = int(line.strip().split(b";")[0], 16)
        if size == 0:
            # trailers until blank line
            trailer = b""
            while not trailer.endswith(b"\r\n\r\n") and trailer != b"\r\n":
                c = sock.recv(1)
                if not c:
                    break
                trailer += c
                if trailer.endswith(b"\r\n\r\n"):
                    break
            raw += trailer
            break
        chunk = read_exact(sock, size)
        crlf = read_exact(sock, 2)
        body += chunk
        raw += chunk + crlf
    return body, raw


def parse_headers(raw):
    lines = raw.split(b"\r\n")
    first = lines[0].decode("latin1")
    headers = []
    for ln in lines[1:]:
        if b":" in ln:
            k, v = ln.split(b":", 1)
            headers.append((k.decode("latin1").strip(), v.decode("latin1").strip()))
    return first, headers


def header_get(headers, name):
    for k, v in headers:
        if k.lower() == name.lower():
            return v
    return None


def egress_connect(host, port):
    s = socket.create_connection(EGRESS, timeout=30)
    req = f"CONNECT {host}:{port} HTTP/1.1\r\nHost: {host}:{port}\r\nProxy-Connection: close\r\n\r\n"
    s.sendall(req.encode())
    resp = read_until(s, b"\r\n\r\n")
    status = resp.split(b"\r\n", 1)[0].decode("latin1", "replace")
    if " 200" not in status:
        s.close()
        raise IOError(f"egress CONNECT failed: {status}")
    # bytes past the header terminator are the start of the tunneled
    # stream (e.g. TLS ServerHello) — must be forwarded, not dropped
    leftover = resp.split(b"\r\n\r\n", 1)[1] if b"\r\n\r\n" in resp else b""
    return s, leftover


def relay(a, b):
    def pump(src, dst):
        try:
            while True:
                data = src.recv(65536)
                if not data:
                    break
                dst.sendall(data)
        except OSError:
            pass
        finally:
            try:
                dst.shutdown(socket.SHUT_WR)
            except OSError:
                pass

    t = threading.Thread(target=pump, args=(a, b), daemon=True)
    t.start()
    pump(b, a)


def handle_reframe(client_tls, upstream_raw, host):
    # upstream: TLS client through the egress tunnel (system roots)
    ctx = ssl.create_default_context()
    upstream = ctx.wrap_socket(upstream_raw, server_hostname=host)
    try:
        while True:
            raw_head = read_until(client_tls, b"\r\n\r\n")
            if not raw_head:
                break
            head, rest = raw_head.split(b"\r\n\r\n", 1)
            first, headers = parse_headers(head)
            expect = header_get(headers, "Expect")
            if expect and "100-continue" in expect.lower():
                client_tls.sendall(b"HTTP/1.1 100 Continue\r\n\r\n")
            te = header_get(headers, "Transfer-Encoding") or ""
            cl = header_get(headers, "Content-Length")
            body = rest
            if "chunked" in te.lower():
                # rest may hold the start of the chunked body; simplest:
                # treat rest as already-read prefix by feeding through a shim
                body, _ = read_chunked_from(client_tls, rest)
            elif cl is not None:
                need = int(cl) - len(body)
                if need > 0:
                    body += read_exact(client_tls, need)
            # rewrite headers
            out = [first]
            for k, v in headers:
                lk = k.lower()
                if lk in ("connection", "proxy-connection", "proxy-authorization", "expect", "transfer-encoding", "content-length"):
                    continue
                out.append(f"{k}: {v}")
            out.append(f"Content-Length: {len(body)}")
            out.append("Connection: close")
            req = ("\r\n".join(out) + "\r\n\r\n").encode("latin1") + body
            log(f"reframe {first} body={len(body)}B -> {host}")
            upstream.sendall(req)
            # relay response raw until upstream closes (Connection: close)
            total = 0
            status_line = b""
            while True:
                data = upstream.recv(65536)
                if not data:
                    break
                if not status_line:
                    status_line = data.split(b"\r\n", 1)[0]
                total += len(data)
                client_tls.sendall(data)
            log(f"reframe response {status_line.decode('latin1','replace')} bytes={total}")
            break  # one request per connection; client reconnects
    finally:
        for s in (client_tls, upstream):
            try:
                s.close()
            except OSError:
                pass


def read_chunked_from(sock, prefix):
    # Minimal: only used if client sends chunked (Go does not for
    # known-length bodies). Reassemble by treating prefix as stream head.
    class Shim:
        def __init__(self, s, pre):
            self.s = s
            self.buf = pre

        def recv(self, n):
            if self.buf:
                out, self.buf = self.buf[:n], self.buf[n:]
                return out
            return self.s.recv(n)

    return read_chunked(Shim(sock, prefix))


def handle_client(client):
    try:
        raw = read_until(client, b"\r\n\r\n")
        if not raw:
            client.close()
            return
        client_leftover = raw.split(b"\r\n\r\n", 1)[1] if b"\r\n\r\n" in raw else b""
        first, headers = parse_headers(raw.split(b"\r\n\r\n", 1)[0])
        parts = first.split(" ")
        if len(parts) < 2 or parts[0].upper() != "CONNECT":
            log(f"reject non-CONNECT: {first}")
            client.sendall(b"HTTP/1.1 405 Method Not Allowed\r\n\r\n")
            client.close()
            return
        hostport = parts[1]
        host, _, port_s = hostport.rpartition(":")
        port = int(port_s) if port_s.isdigit() else 443
        log(f"CONNECT {host}:{port}")
        upstream_raw, leftover = egress_connect(host, port)
        client.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
        if host in REFRAME_HOSTS:
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.load_cert_chain(CERT, KEY)
            client_tls = ctx.wrap_socket(client, server_side=True)
            handle_reframe(client_tls, upstream_raw, host)
        else:
            log(f"blind relay {host}:{port}")
            if leftover:
                client.sendall(leftover)
            if client_leftover:
                upstream_raw.sendall(client_leftover)
            relay(client, upstream_raw)
            client.close()
            upstream_raw.close()
    except Exception as e:  # noqa: BLE001 - log and drop
        log(f"error: {type(e).__name__}: {e}")
        try:
            client.close()
        except OSError:
            pass


def main():
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(LISTEN)
    srv.listen(64)
    log(f"reframe proxy listening on {LISTEN}")
    while True:
        client, _ = srv.accept()
        threading.Thread(target=handle_client, args=(client,), daemon=True).start()


if __name__ == "__main__":
    main()
