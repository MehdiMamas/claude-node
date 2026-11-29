"""State logic and the hook endpoint (204 contract) of node/board/board.py. Stdlib only."""
import http.client
import json
import os
import socket
import sys
import tempfile
import threading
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


if __name__ == "__main__":
    unittest.main()
