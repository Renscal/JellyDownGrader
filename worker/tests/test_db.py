import tempfile
import unittest
from pathlib import Path

from jdg import db


class DbTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.conn = db.connect(Path(self._tmp.name) / "state.db")

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def job(self, item, kind="movie", **kw):
        return {"item_id": item, "kind": kind, "path": f"/lib/{item}.mkv", **kw}

    def test_jobs_run_in_enqueue_order(self):
        db.enqueue(self.conn, [self.job("a"), self.job("b"), self.job("c")])
        self.assertEqual(db.next_queued(self.conn)["item_id"], "a")
        db.mark(self.conn, "a", "done")
        self.assertEqual(db.next_queued(self.conn)["item_id"], "b")

    def test_enqueue_is_idempotent_for_known_items(self):
        self.assertEqual(db.enqueue(self.conn, [self.job("a")]), 1)
        self.assertEqual(db.enqueue(self.conn, [self.job("a")]), 0)

    def test_interrupted_running_jobs_are_requeued_on_start(self):
        db.enqueue(self.conn, [self.job("a")])
        db.mark(self.conn, "a", "running")
        self.assertEqual(db.requeue_interrupted(self.conn), 1)
        self.assertEqual(db.next_queued(self.conn)["item_id"], "a")

    def test_errors_can_be_retried(self):
        db.enqueue(self.conn, [self.job("a")])
        db.mark(self.conn, "a", "error", "boom")
        self.assertIsNone(db.next_queued(self.conn))
        self.assertEqual(db.retry_errors(self.conn), 1)
        self.assertEqual(db.next_queued(self.conn)["item_id"], "a")

    def test_counts(self):
        db.enqueue(self.conn, [self.job("a"), self.job("b")])
        db.mark(self.conn, "a", "done")
        self.assertEqual(db.counts(self.conn), {"queued": 1, "running": 0, "done": 1, "error": 0})

    def test_invalid_kind_rejected(self):
        with self.assertRaises(ValueError):
            db.enqueue(self.conn, [self.job("x", kind="trailer")])


if __name__ == "__main__":
    unittest.main()
