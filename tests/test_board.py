"""State logic and the hook endpoint (204 contract) of node/board/board.py. Stdlib only."""
import http.client
import http.server
import json
import os
import socket
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "node", "board"))
import board as b  # noqa: E402


def hook(ev, sid="s1", **kw):
    return dict(hook_event_name=ev, session_id=sid, cwd="/home/claude/proj", **kw)


class State(unittest.TestCase):
    def test_hook_mapping(self):
        rows = {}
        for ev, kw, want in [
            ("SessionStart", {}, "idle"),
            ("UserPromptSubmit", {}, "running"),
            ("PostToolUse", {"tool_name": "Bash"}, "running"),
            ("PermissionRequest", {"tool_name": "Bash", "tool_input": {"command": "ls"}}, "waiting"),
            ("Notification", {"notification_type": "elicitation_dialog", "message": "Which?"}, "waiting"),
            ("Stop", {"last_assistant_message": "done"}, "idle"),
        ]:
            self.assertTrue(b.apply_hook(rows, hook(ev, **kw), 100))
            self.assertEqual(rows["s1"]["state"], want, ev)
        self.assertEqual(rows["s1"]["name"], "proj")

    def test_idle_prompt_ignored_and_end_removes(self):
        rows = {}
        b.apply_hook(rows, hook("Stop"), 1)
        self.assertFalse(b.apply_hook(rows, hook("Notification", notification_type="idle_prompt"), 2))
        self.assertTrue(b.apply_hook(rows, hook("SessionEnd"), 3))
        self.assertEqual(rows, {})

    def test_bad_payloads(self):
        rows = {}
        for p in (None, [], {}, {"session_id": 5}, {"hook_event_name": "Stop"}):
            self.assertFalse(b.apply_hook(rows, p, 1))

    def test_hook_beats_poll_for_30s_then_poll_wins(self):
        rows = {}
        b.apply_hook(rows, hook("PermissionRequest", tool_name="Bash"), 100)
        poll = [{"sessionId": "s1", "status": "idle", "cwd": "/x/y"}]
        b.merge_agents(rows, poll, 110)
        self.assertEqual(rows["s1"]["state"], "waiting")
        b.merge_agents(rows, poll, 131)
        self.assertEqual(rows["s1"]["state"], "idle")

    def test_poll_rows_vanish_hook_rows_stay(self):
        rows = {}
        b.apply_hook(rows, hook("Stop", sid="h"), 100)
        b.merge_agents(rows, [{"sessionId": "p", "status": "waiting", "name": "build"}], 100)
        self.assertEqual({r["id"]: r["state"] for r in b.snapshot(rows)}, {"p": "waiting", "h": "idle"})
        b.merge_agents(rows, [], 101)
        self.assertEqual(list(rows), ["h"])

    def test_stale_hook_rows_pruned(self):
        rows = {}
        b.apply_hook(rows, hook("Stop"), 0)
        b.merge_agents(rows, [], b.STALE + 1)
        self.assertEqual(rows, {})

    def test_sort_waiting_running_idle(self):
        rows = {}
        b.apply_hook(rows, hook("Stop", sid="i"), 1)
        b.apply_hook(rows, hook("PostToolUse", sid="r"), 2)
        b.apply_hook(rows, hook("PermissionRequest", sid="w"), 3)
        self.assertEqual([r["id"] for r in b.snapshot(rows)], ["w", "r", "i"])


class Endpoint(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.board = b.Board(claude_bin="/nonexistent")
        cls.srv = b.make_server(cls.board, 0)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def req(self, method, path, body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        c.request(method, path, body, headers or {})
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, data

    def test_204_and_state(self):
        st, body = self.req("POST", "/hooks/event", json.dumps(hook("PermissionRequest", sid="e1", tool_name="Bash")),
                            {"Content-Type": "application/json"})
        self.assertEqual((st, body), (204, b""))
        st, body = self.req("GET", "/api/sessions")
        self.assertEqual(st, 200)
        self.assertIn("e1", [s["id"] for s in json.loads(body)["sessions"]])

    def test_unknown_event_is_still_204(self):
        self.assertEqual(self.req("POST", "/hooks/event", json.dumps(hook("Whatever")))[0], 204)

    def test_rejects(self):
        self.assertEqual(self.req("POST", "/hooks/event", "not json")[0], 400)
        self.assertEqual(self.req("POST", "/hooks/event", "{}", {"Tailscale-User-Login": "a@b"})[0], 403)
        self.assertEqual(self.req("POST", "/nope", "{}")[0], 404)
        self.assertEqual(self.req("POST", "/hooks/event", "x", {"Content-Length": str(b.MAX_BODY + 1)})[0], 413)

    def test_page_served(self):
        st, body = self.req("GET", "/")
        self.assertEqual(st, 200)
        self.assertIn(b"Needs you", body)
        self.assertEqual(self.req("GET", "/app.js")[0], 200)


class Peers(unittest.TestCase):
    def test_read_peers(self):
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, "peers")
            with open(f, "w") as fh:
                fh.write("\n".join(["# c", "", "https://a.ts.net/", "ftp://x", "file:///etc/passwd", "not a url",
                                    "http://127.0.0.1:9 # inline", "https://a.ts.net", "http://"]))
            self.assertEqual(b.read_peers(f), ["https://a.ts.net", "http://127.0.0.1:9"])
            self.assertEqual(b.read_peers(os.path.join(d, "missing")), [])

    def test_clean_peer_drops_bad_data(self):
        good = {"id": "1", "name": "n", "cwd": "/c", "state": "waiting", "detail": "x" * 500,
                "since": 5, "updated": "no", "evil": "<script>"}
        node, ss = b.clean_peer({"node": "pi", "sessions": [good, "str", {"state": "bogus"}, {"id": "2"}, 7]})
        self.assertEqual(node, "pi")
        self.assertEqual(len(ss), 1)
        self.assertEqual(sorted(ss[0]), sorted(b.PEER_KEYS))
        self.assertEqual((ss[0]["since"], ss[0]["updated"], len(ss[0]["detail"])), (5, 0, 160))
        for bad in (None, [], {"node": 1, "sessions": []}, {"node": "x", "sessions": {}}, {"sessions": []}):
            with self.assertRaises(ValueError):
                b.clean_peer(bad)

    def test_nodes_with_live_and_dead_peer(self):
        peer = b.Board(claude_bin="/nonexistent")
        peer.node = "peer-b"
        peer.hook(hook("PermissionRequest", sid="p1", tool_name="Bash"))
        psrv = b.make_server(peer, 0)
        threading.Thread(target=psrv.serve_forever, daemon=True).start()
        dead = socket.socket()
        dead.bind(("127.0.0.1", 0))
        dead_port = dead.getsockname()[1]
        dead.close()
        live = "http://127.0.0.1:%d" % psrv.server_address[1]
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, "peers")
            with open(f, "w") as fh:
                fh.write(live + "/\nhttp://127.0.0.1:%d\n" % dead_port)
            me = b.Board(claude_bin="/nonexistent", peers_path=f)
            v = me.version
            me.poll_peers_once()
            me.poll_peers_once()
            self.assertEqual(me.version, v + 1)  # second poll changed nothing: no wake-up
            nodes = json.loads(me.nodes_payload())["nodes"]
            self.assertEqual([n["ok"] for n in nodes], [True, True, False])
            self.assertEqual((nodes[1]["node"], nodes[1]["url"]), ("peer-b", live))
            self.assertEqual([s["id"] for s in nodes[1]["sessions"]], ["p1"])
            self.assertEqual((nodes[2]["node"], nodes[2]["sessions"]), ("127.0.0.1", []))
            self.assertNotIn("peer-b", me.payload())  # /api/sessions stays this node only
            srv = b.make_server(me, 0)
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=5)
            c.request("GET", "/api/nodes")
            self.assertEqual(len(json.loads(c.getresponse().read())["nodes"]), 3)
            c.close()
            srv.shutdown()
        psrv.shutdown()


class Serve:
    """A tiny fake peer: handler(h) writes the response for every GET."""

    def __init__(self, handler):
        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                handler(self)

            def log_message(self, *a):
                pass
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.srv.daemon_threads = True
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = "http://127.0.0.1:%d" % self.srv.server_address[1]

    def close(self):
        self.srv.shutdown()


def send(h, body, code=200):
    h.send_response(code)
    h.send_header("Content-Length", str(len(body)))
    h.end_headers()
    h.wfile.write(body)


class Hostile(unittest.TestCase):
    def poll(self, handler, **kw):
        p = Serve(handler)
        self.addCleanup(p.close)
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        f = os.path.join(d.name, "peers")
        with open(f, "w") as fh:
            fh.write(p.url + chr(10))
        me = b.Board(claude_bin="/nonexistent", peers_path=f)
        me.poll_peers_once()
        return me, json.loads(me.nodes_payload())["nodes"][1]

    def test_nan_and_infinity_become_zero(self):
        body = b'{"node":"n","sessions":[{"state":"idle","since":NaN,"updated":Infinity},{"state":"idle","since":1e999,"updated":-Infinity}]}'
        me, n = self.poll(lambda h: send(h, body))
        self.assertTrue(n["ok"])
        self.assertEqual([(s["since"], s["updated"]) for s in n["sessions"]], [(0, 0), (0, 0)])
        me.nodes_payload().encode().decode()  # allow_nan=False would have raised on NaN
        self.assertNotIn("NaN", me.nodes_payload())
        self.assertNotIn("Infinity", me.nodes_payload())

    def test_huge_int_is_zero(self):
        body = b'{"node":"n","sessions":[{"state":"idle","since":1' + b"0" * 400 + b'}]}'
        _, n = self.poll(lambda h: send(h, body))
        self.assertEqual(n["sessions"][0]["since"], 0)

    def test_deeply_nested_json_is_just_a_bad_peer(self):
        _, n = self.poll(lambda h: send(h, b"[" * (1 << 20)))
        self.assertFalse(n["ok"])

    def test_body_over_cap_is_bad(self):
        pad = b" " * (b.MAX_BODY + 10)
        _, n = self.poll(lambda h: send(h, b'{"node":"n","sessions":[]}' + pad))
        self.assertFalse(n["ok"])

    def test_redirect_is_not_followed(self):
        target = Serve(lambda h: send(h, b'{"node":"evil","sessions":[]}'))
        self.addCleanup(target.close)

        def go(h):
            h.send_response(302)
            h.send_header("Location", target.url + "/api/sessions")
            h.send_header("Content-Length", "0")
            h.end_headers()
        _, n = self.poll(go)
        self.assertFalse(n["ok"])
        self.assertNotEqual(n["node"], "evil")

    def test_session_cap(self):
        ss = [{"state": "idle", "id": str(i)} for i in range(500)]
        _, out = b.clean_peer({"node": "n", "sessions": ss})
        self.assertEqual(len(out), b.PEER_SESSIONS)

    def test_slow_drip_is_cut_off(self):
        old = b.PEER_TIMEOUT
        b.PEER_TIMEOUT = 1
        self.addCleanup(setattr, b, "PEER_TIMEOUT", old)

        def drip(h):
            h.send_response(200)
            h.send_header("Content-Length", "100000")
            h.end_headers()
            try:
                for _ in range(40):
                    h.wfile.write(b" ")
                    h.wfile.flush()
                    time.sleep(0.2)
            except OSError:
                pass
        t = time.monotonic()
        _, n = self.poll(drip)
        self.assertFalse(n["ok"])
        self.assertLess(time.monotonic() - t, 4)

    def test_bad_peer_lines_and_userinfo(self):
        with tempfile.TemporaryDirectory() as d:
            f = os.path.join(d, "peers")
            with open(f, "w") as fh:
                fh.write(chr(10).join(["http://[::1", "http://h:abc", "http://u:pw@good.example:81/", chr(0) + "junk"]))
            urls = b.read_peers(f)
            self.assertIn("http://good.example:81", urls)
            self.assertFalse([u for u in urls if "pw" in u or "[" in u])
            me = b.Board(claude_bin="/nonexistent", peers_path=f)
            me.poll_peers_once()  # InvalidURL for http://h:abc must not escape
            self.assertTrue(all(not n["ok"] for n in json.loads(me.nodes_payload())["nodes"][1:]))

    def test_loop_survives_exceptions(self):
        me = b.Board(claude_bin="/nonexistent")
        calls = []

        def boom(now=None):
            calls.append(1)
            if len(calls) == 1:
                raise RecursionError()
            raise SystemExit  # ends the loop for the test

        me.poll_peers_once = boom
        old = b.POLL_EVERY
        b.POLL_EVERY = 0
        self.addCleanup(setattr, b, "POLL_EVERY", old)
        with self.assertRaises(SystemExit):
            me.poll_peers_forever()
        self.assertEqual(len(calls), 2)

    def test_events_first_message_has_nodes_shape(self):
        board = b.Board(claude_bin="/nonexistent")
        srv = b.make_server(board, 0)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)
        c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=5)
        c.request("GET", "/events")
        r = c.getresponse()
        line = r.fp.readline()
        c.close()
        j = json.loads(line[len(b"data: "):])
        self.assertEqual(sorted(j), ["nodes", "now"])
        self.assertEqual(j["nodes"][0]["url"], "")
        self.assertTrue(j["nodes"][0]["ok"])


if __name__ == "__main__":
    unittest.main()
