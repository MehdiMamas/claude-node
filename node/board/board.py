#!/usr/bin/env python3
"""Needs-you board: which Claude Code sessions on this node wait for the owner.

Stdlib only (python3 ships on Ubuntu). Listens on 127.0.0.1 and nowhere else; publish it
with `tailscale serve`. Claude Code http hooks POST to /hooks/event; `claude agents --json`
is polled every 10 s as a second source. A hook wins over the poll for 30 s.
/etc/claude-node/peers lists other nodes' board URLs; their /api/sessions is fetched every 10 s
and /api/nodes (and /events) show this node plus every peer.
"""
import json
import os
import socket
import subprocess
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, urlunsplit

HOOK_WINS = 30  # seconds a hook-set state beats the poll
STALE = 24 * 3600  # drop hook-only rows with no news for this long (missed SessionEnd)
POLL_EVERY = 10
KEEPALIVE = 15
MAX_BODY = 1 << 20
RUNNING_EVENTS = {"UserPromptSubmit", "PostToolUse", "PostToolUseFailure"}
WAITING_NOTIFY = {"permission_prompt", "elicitation_dialog"}
ORDER = {"waiting": 0, "running": 1, "idle": 2}
PEER_KEYS = ("id", "name", "cwd", "state", "detail", "since", "updated")
PEER_TIMEOUT = 5  # seconds for the whole fetch, see fetch_peer
PEER_SESSIONS = 200
HERE = os.path.dirname(os.path.abspath(__file__))


def clip(s, n=160):
    s = " ".join(str(s or "").split())
    return s if len(s) <= n else s[: n - 1] + "…"


def name_of(cwd):
    return os.path.basename((cwd or "").rstrip("/")) or cwd or "session"


def hook_state(p):
    """(state, detail) a hook payload sets, or None when the event changes nothing."""
    ev = p.get("hook_event_name")
    tool = p.get("tool_name") or ""
    if ev == "SessionStart":
        return "idle", ""
    if ev in RUNNING_EVENTS:
        return "running", ("using " + tool) if tool else "working"
    if ev == "PermissionRequest":
        ti = p.get("tool_input") if isinstance(p.get("tool_input"), dict) else {}
        hint = ti.get("command") or ti.get("file_path") or ti.get("url") or ""
        return "waiting", clip("Allow %s? %s" % (tool or "a tool", hint))
    if ev == "Notification" and p.get("notification_type") in WAITING_NOTIFY:
        return "waiting", clip(p.get("message") or "Needs you")
    if ev == "Stop":
        return "idle", clip(p.get("last_assistant_message"))
    return None


def set_row(rows, sid, state, detail, now, src, cwd=None, name=None):
    r = rows.get(sid)
    if r is None:
        r = rows[sid] = {"id": sid, "name": name or name_of(cwd), "cwd": cwd or "",
                         "state": state, "detail": detail, "since": now, "named": False}
    if r["state"] != state:
        r["since"] = now
    r.update(state=state, detail=detail, updated=now, src=src)
    if cwd:
        r["cwd"] = cwd
    if name:
        r["name"], r["named"] = name, True
    elif cwd and not r["named"]:
        r["name"] = name_of(cwd)
    if src == "hook":
        r["hook_at"] = now
    return r


def apply_hook(rows, p, now):
    """Apply one hook payload. Returns True when the rows changed."""
    if not isinstance(p, dict):
        return False
    sid = p.get("session_id")
    if not isinstance(sid, str) or not sid:
        return False
    if p.get("hook_event_name") == "SessionEnd":
        return rows.pop(sid, None) is not None
    st = hook_state(p)
    if st is None:
        return False
    cwd = p.get("cwd") if isinstance(p.get("cwd"), str) else None
    set_row(rows, sid, st[0], st[1], now, "hook", cwd=cwd)
    return True


def agent_state(a):
    """(state, detail) from one `claude agents --json` entry."""
    status, state = a.get("status"), a.get("state")
    if status == "waiting" or state == "blocked":
        return "waiting", a.get("waitingFor") or "needs you"
    if status == "busy" or state == "working":
        return "running", "working"
    return "idle", ""


def merge_agents(rows, agents, now):
    """Fold the poll into rows. Returns True when the rows changed."""
    before = json.dumps(rows, sort_keys=True)
    seen = set()
    for a in agents if isinstance(agents, list) else []:
        if not isinstance(a, dict):
            continue
        sid = a.get("sessionId") or ("pid:%s" % a["pid"] if a.get("pid") else None)
        if not sid:
            continue
        seen.add(sid)
        r = rows.get(sid)
        if r and r["src"] == "hook" and now - r["hook_at"] < HOOK_WINS:
            continue
        state, detail = agent_state(a)
        if r and r["state"] == state and not detail:
            detail = r["detail"]
        if r and r["state"] == state and r["detail"] == detail and r["src"] == "poll":
            continue  # nothing new: keep `updated` so the page is not woken for nothing
        set_row(rows, sid, state, detail, now, "poll", cwd=a.get("cwd"), name=a.get("name"))
    for sid in [k for k, r in rows.items() if r["src"] == "poll" and k not in seen]:
        del rows[sid]
    for sid in [k for k, r in rows.items() if r["src"] == "hook" and now - r["updated"] > STALE]:
        del rows[sid]
    return json.dumps(rows, sort_keys=True) != before


def snapshot(rows):
    keys = ("id", "name", "cwd", "state", "detail", "since", "updated")
    out = [{k: r[k] for k in keys} for r in rows.values()]
    out.sort(key=lambda r: (ORDER[r["state"]], -r["since"]))
    return out


def read_peers(path):
    """Peer board URLs from the peers file: one per line, `#` comments, http(s) only."""
    try:
        with open(path, encoding="utf-8") as fh:
            lines = fh.read().splitlines()
    except (OSError, ValueError):
        return []
    urls = []
    for line in lines:
        u = line.split("#", 1)[0].strip().rstrip("/")
        try:
            sp = urlsplit(u)
            if sp.scheme in ("http", "https") and sp.hostname:
                u = urlunsplit(sp._replace(netloc=sp.netloc.rsplit("@", 1)[-1]))  # drop user:pw@
                if u not in urls:
                    urls.append(u)
        except ValueError:  # e.g. an unclosed [ in an IPv6 host
            continue
    return urls


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **kw):
        return None  # the 3xx surfaces as HTTPError: a peer must not bounce us to 127.0.0.1 or metadata


# ProxyHandler({}): ignore http_proxy env, peers are reached directly over the tailnet
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect)


def fetch_peer(url):
    """Parsed JSON of a peer's /api/sessions, or raises. PEER_TIMEOUT is a deadline for the body."""
    # shortcut: DNS lookup is not bounded by the deadline, upgrade to per-peer threads if a peer's DNS hangs
    end = time.monotonic() + PEER_TIMEOUT
    buf = b""
    with _OPENER.open(url + "/api/sessions", timeout=PEER_TIMEOUT) as r:
        while True:
            if time.monotonic() > end:
                raise TimeoutError("peer too slow")
            chunk = r.read1(65536)
            if not chunk:
                break
            buf += chunk
            if len(buf) > MAX_BODY:
                raise ValueError("peer body too big")
    return json.loads(buf)


def clean_peer(j):
    """(node, sessions) from a peer's /api/sessions JSON, trusting nothing. Raises ValueError."""
    if not isinstance(j, dict) or not isinstance(j.get("node"), str) or not isinstance(j.get("sessions"), list):
        raise ValueError("not a board payload")
    out = []
    for s in j["sessions"]:
        if not isinstance(s, dict) or s.get("state") not in ORDER:
            continue
        r = {}
        for k in PEER_KEYS:
            v = s.get(k)
            if k in ("since", "updated"):
                ok = isinstance(v, (int, float)) and not isinstance(v, bool) and abs(v) < 1e15  # false for nan, inf and huge ints
                r[k] = v if ok else 0
            else:
                r[k] = clip(v) if isinstance(v, str) else ""
        r["state"] = s["state"]
        out.append(r)
    out.sort(key=lambda r: (ORDER[r["state"]], -r["since"]))
    return clip(j["node"], 80), out[:PEER_SESSIONS]


class Board:
    def __init__(self, claude_bin=None, peers_path=None):
        self.rows = {}
        self.agents_ok = False
        self.version = 0
        self.cond = threading.Condition()
        self.claude_bin = claude_bin or os.environ.get("CLAUDE_BIN") or os.path.expanduser("~/.local/bin/claude")
        self.node = socket.gethostname()
        self.peers_path = peers_path or os.environ.get("BOARD_PEERS") or "/etc/claude-node/peers"
        self.peers = {}

    def payload(self):
        with self.cond:
            return json.dumps({"node": self.node, "now": time.time(), "agents": self.agents_ok,
                               "sessions": snapshot(self.rows)}, allow_nan=False)

    def nodes_payload(self):
        with self.cond:
            mine = {"node": self.node, "url": "", "ok": True, "agents": self.agents_ok,
                    "sessions": snapshot(self.rows)}
            return json.dumps({"now": time.time(), "nodes": [mine] + list(self.peers.values())},
                              allow_nan=False)

    def hook(self, p, now=None):
        with self.cond:
            if apply_hook(self.rows, p, now or time.time()):
                self.version += 1
                self.cond.notify_all()

    def poll_once(self, now=None):
        try:
            out = subprocess.run([self.claude_bin, "agents", "--json"], capture_output=True, text=True,
                                 timeout=20, check=True).stdout
            agents = json.loads(out)
            ok = isinstance(agents, list)
        except (OSError, subprocess.SubprocessError, ValueError):
            agents, ok = [], False
        with self.cond:
            changed = ok != self.agents_ok
            self.agents_ok = ok
            if ok and merge_agents(self.rows, agents, now or time.time()):
                changed = True
            if changed:
                self.version += 1
                self.cond.notify_all()

    def poll_forever(self):
        while True:
            self.poll_once()
            time.sleep(POLL_EVERY)

    def poll_peers_once(self, now=None):
        urls = read_peers(self.peers_path)
        with self.cond:
            old = dict(self.peers)
        new = {}
        for u in urls:
            host = urlsplit(u).hostname
            try:
                node, sessions = clean_peer(fetch_peer(u))
                e = {"url": u, "node": node, "ok": True, "sessions": sessions}
            except Exception:  # one bad peer (network, bad JSON, RecursionError...) must not stop the rest
                e = {"url": u, "node": old.get(u, {}).get("node", host), "ok": False, "sessions": []}
            same = u in old and {k: v for k, v in old[u].items() if k != "at"} == e
            new[u] = old[u] if same else dict(e, at=now or time.time())  # `at`: when it last changed
        with self.cond:
            self.peers = new
            if json.dumps(new, sort_keys=True) != json.dumps(old, sort_keys=True):
                self.version += 1
                self.cond.notify_all()

    def poll_peers_forever(self):
        while True:
            try:
                self.poll_peers_once()
            except Exception:  # the thread must never die
                pass
            time.sleep(POLL_EVERY)


def make_handler(board):
    static = {}
    for path, f, ctype in (("/", "index.html", "text/html; charset=utf-8"),
                           ("/app.js", "app.js", "text/javascript; charset=utf-8")):
        with open(os.path.join(HERE, f), "rb") as fh:
            static[path] = (fh.read(), ctype)

    class H(BaseHTTPRequestHandler):
        server_version = "claude-board"
        sys_version = ""

        def log_message(self, format, *args):
            pass

        def _head(self, code, ctype=None, length=None):
            self.send_response(code)
            if ctype:
                self.send_header("Content-Type", ctype)
            if length is not None:
                self.send_header("Content-Length", str(length))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy",
                             "default-src 'none'; script-src 'self'; style-src 'unsafe-inline'; "
                             "connect-src 'self'; base-uri 'none'; frame-ancestors 'none'")

        def _send(self, code, body=b"", ctype="text/plain; charset=utf-8"):
            self._head(code, ctype if body else None, len(body))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            if self.path != "/hooks/event":
                return self._send(404)
            # Tailscale Serve adds this header to every request it proxies; hooks come from
            # this machine directly, so a tailnet peer can never forge one.
            if self.headers.get("Tailscale-User-Login") is not None:
                return self._send(403)
            try:
                n = int(self.headers.get("Content-Length", ""))
            except ValueError:
                return self._send(411)
            if n < 0 or n > MAX_BODY:
                return self._send(413)
            try:
                p = json.loads(self.rfile.read(n))
            except ValueError:
                return self._send(400)
            board.hook(p)
            self._head(204)  # empty body: the board never decides a permission
            self.end_headers()

        def do_GET(self):
            path = self.path.split("?", 1)[0]
            if path in static:
                body, ctype = static[path]
                return self._send(200, body, ctype)
            if path == "/api/sessions":
                return self._send(200, board.payload().encode(), "application/json")
            if path == "/api/nodes":
                return self._send(200, board.nodes_payload().encode(), "application/json")
            if path == "/events":
                return self._events()
            self._send(404)

        def _events(self):
            self._head(200, "text/event-stream")
            self.end_headers()
            seen = -1
            try:
                while True:
                    with board.cond:
                        if board.version == seen:
                            board.cond.wait(KEEPALIVE)
                        seen = board.version
                    # a snapshot on every wake-up doubles as the keepalive the page counts on
                    self.wfile.write(b"data: " + board.nodes_payload().encode() + b"\n\n")
                    self.wfile.flush()
            except OSError:
                pass

    return H


def make_server(board, port):
    srv = ThreadingHTTPServer(("127.0.0.1", port), make_handler(board))
    srv.daemon_threads = True
    return srv


if __name__ == "__main__":
    b = Board()
    threading.Thread(target=b.poll_forever, daemon=True).start()
    threading.Thread(target=b.poll_peers_forever, daemon=True).start()
    make_server(b, int(os.environ.get("BOARD_PORT", "8790"))).serve_forever()
