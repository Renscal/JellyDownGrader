import tempfile
import unittest
from pathlib import Path

from jdg import db
from jdg.config import Config
from jdg.worker import Worker


class StorageStatsTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.conn = db.connect(self.dir / "state.db")

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def done(self, item, original, output, final):
        db.enqueue(self.conn, [{"item_id": item, "kind": "movie", "path": f"/lib/{item}.mkv"}])
        db.mark_done(self.conn, item, original_bytes=original, output_bytes=output, final_path=str(final))

    def test_saving_counts_only_files_that_still_exist(self):
        kept = self.dir / "a.mp4"
        kept.write_bytes(b"x")
        gone = self.dir / "b.mp4"          # never created: deleted from the server
        self.done("a", 1000, 400, kept)
        self.done("b", 5000, 1000, gone)
        stats = db.storage_stats(self.conn, lambda p: Path(p).exists())
        self.assertEqual(stats, {"processed": 1, "original_bytes": 1000,
                                 "output_bytes": 400, "saved_bytes": 600})

    def test_deleting_a_processed_file_removes_its_saving(self):
        f = self.dir / "a.mp4"
        f.write_bytes(b"x")
        self.done("a", 1000, 400, f)
        exists = lambda p: Path(p).exists()  # noqa: E731
        self.assertEqual(db.storage_stats(self.conn, exists)["saved_bytes"], 600)
        f.unlink()
        self.assertEqual(db.storage_stats(self.conn, exists)["saved_bytes"], 0)

    def test_unfinished_jobs_are_not_counted(self):
        db.enqueue(self.conn, [{"item_id": "q", "kind": "movie", "path": "/lib/q.mkv"}])
        self.assertEqual(db.storage_stats(self.conn, lambda p: True)["processed"], 0)

    def test_worker_reports_unavailable_when_share_is_empty(self):
        cfg = Config()
        cfg.paths.library_share = str(self.dir / "share")
        (self.dir / "share").mkdir()
        worker = Worker(cfg, self.conn, refresh=lambda: None)
        stats = worker.stats()
        self.assertFalse(stats["available"])

    def test_worker_reports_figures_when_share_has_files(self):
        share = self.dir / "share"
        share.mkdir()
        processed = share / "a.mp4"
        processed.write_bytes(b"x")
        self.done("a", 1000, 400, processed)
        cfg = Config()
        cfg.paths.library_share = str(share)
        worker = Worker(cfg, self.conn, refresh=lambda: None)
        stats = worker.stats()
        self.assertTrue(stats["available"])
        self.assertEqual(stats["saved_bytes"], 600)


if __name__ == "__main__":
    unittest.main()
