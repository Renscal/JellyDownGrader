import json
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from jdg import db
from jdg.config import Config
from jdg.worker import Worker, serve_api

TOKEN = "secret-token"


class ApiTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        conn = db.connect(Path(self._tmp.name) / "state.db")
        cfg = Config()
        self.refreshes = []
        self.worker = Worker(cfg, conn, refresh=lambda: self.refreshes.append(1))
        self.server = serve_api(self.worker, "127.0.0.1", 0, TOKEN)
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self._tmp.cleanup()

    def call(self, method, path, body=None, token=TOKEN):
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(self.base + path, data=data, method=method)
        if token is not None:
            req.add_header("X-Jdg-Token", token)
        if data is not None:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, json.loads(r.read() or b"null")
        except urllib.error.HTTPError as e:
            with e:
                return e.code, json.loads(e.read() or b"null")

    def test_rejects_missing_or_wrong_token(self):
        self.assertEqual(self.call("GET", "/status", token=None)[0], 401)
        self.assertEqual(self.call("GET", "/status", token="nope")[0], 401)

    def test_enqueue_and_status(self):
        code, body = self.call("POST", "/jobs", [{"item_id": "m1", "kind": "movie", "path": "/lib/m1.mkv"}])
        self.assertEqual((code, body), (200, {"added": 1}))
        code, body = self.call("GET", "/status")
        self.assertEqual(body["counts"]["queued"], 1)

    def test_bad_job_is_a_400_not_a_crash(self):
        code, _ = self.call("POST", "/jobs", [{"item_id": "x", "kind": "trailer", "path": "/a"}])
        self.assertEqual(code, 400)
        code, _ = self.call("POST", "/jobs", {"not": "a list"})
        self.assertEqual(code, 400)

    def test_user_pause_flushes_pending_refresh_and_resume_clears_pause(self):
        self.worker.policy.on_episode_done("e1", season_complete=False)
        code, body = self.call("POST", "/pause")
        self.assertEqual(code, 200)
        self.assertTrue(body["refreshed"])
        self.assertEqual(len(self.refreshes), 1)
        self.assertTrue(self.worker.should_pause())
        self.call("POST", "/resume")
        self.assertFalse(self.worker.state.user_paused)


if __name__ == "__main__":
    unittest.main()
