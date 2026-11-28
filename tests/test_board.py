"""State logic and the hook endpoint (204 contract) of node/board/board.py. Stdlib only."""
import http.client
import json
import os
import sys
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


if __name__ == "__main__":
    unittest.main()
