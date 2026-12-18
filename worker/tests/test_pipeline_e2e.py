"""Real-media pipeline: encode, verify, stage, swap, refresh. Needs ffmpeg."""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from jdg import db
from jdg.config import Config
from jdg.pipeline import Job, Tools
from jdg.worker import Worker

FFMPEG = os.environ.get("JDG_FFMPEG") or shutil.which("ffmpeg")
FFPROBE = os.environ.get("JDG_FFPROBE") or shutil.which("ffprobe")


def make_clip(ff: str, path: Path, seconds: int = 3) -> None:
    subprocess.run([
        ff, "-hide_banner", "-v", "error", "-y",
        "-f", "lavfi", "-i", "testsrc=size=1920x1080:rate=24",
        "-f", "lavfi", "-i", "sine=f=440:sample_rate=48000",
        "-t", str(seconds), "-map", "0:v", "-map", "1:a",
        "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "ac3", "-b:a", "384k", str(path),
    ], check=True)


@unittest.skipUnless(FFMPEG and FFPROBE, "ffmpeg/ffprobe not available")
class PipelineEndToEnd(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.lib = self.root / "library"
        self.lib.mkdir()
        self.cfg = Config()
        # Tests must not depend on the machine's load: disable the stress gate.
        self.cfg.stress.load_high = 1e9
        self.cfg.stress.temp_high_c = 1e9
        self.cfg.stress.pause_on_playback = False
        # Subtitles need the separate faster-whisper environment; test_subs_e2e covers them.
        self.cfg.subtitles.enabled = False
        self.cfg.paths.scratch_dir = str(self.root / "scratch")
        self.cfg.paths.state_db = str(self.root / "state.db")
        self.conn = db.connect(Path(self.cfg.paths.state_db))
        self.refreshes = []
        self.worker = Worker(self.cfg, self.conn, refresh=lambda: self.refreshes.append(1),
                             tools=Tools(ffmpeg=FFMPEG, ffprobe=FFPROBE))

    def tearDown(self):
        self.conn.close()
        self._tmp.cleanup()

    def enqueue(self, path: Path, item_id: str, kind="movie", **kw):
        db.enqueue(self.conn, [{"item_id": item_id, "kind": kind, "path": str(path), **kw}])

    def test_movie_is_replaced_and_refreshed(self):
        src = self.lib / "Film (2020).mkv"
        make_clip(FFMPEG, src)
        original_bytes = src.read_bytes()
        self.enqueue(src, "m1")

        row = db.next_queued(self.conn)
        db.mark(self.conn, "m1", "running")
        self.worker._run_one(row, Path(self.cfg.paths.scratch_dir))

        self.assertEqual(db.counts(self.conn)["done"], 1, "job should finish")
        self.assertFalse(src.exists(), "original removed after swap")
        final = self.lib / "Film (2020).mp4"
        self.assertTrue(final.exists())
        self.assertEqual(len(self.refreshes), 1, "movies refresh after each one")
        self.assertNotEqual(final.read_bytes(), original_bytes)
        row = self.conn.execute("SELECT original_bytes, output_bytes, final_path FROM jobs").fetchone()
        self.assertEqual(row["original_bytes"], len(original_bytes))
        self.assertEqual(row["output_bytes"], final.stat().st_size)
        self.assertEqual(row["final_path"], str(final))

    def test_corrupt_source_fails_and_original_is_kept(self):
        src = self.lib / "broken.mkv"
        src.write_bytes(b"this is not a video" * 1000)
        self.enqueue(src, "bad")
        row = db.next_queued(self.conn)
        db.mark(self.conn, "bad", "running")
        self.worker._run_one(row, Path(self.cfg.paths.scratch_dir))

        counts = db.counts(self.conn)
        self.assertEqual(counts["error"], 1)
        self.assertTrue(src.exists(), "original must survive a failed job")
        self.assertEqual(src.read_bytes(), b"this is not a video" * 1000)
        self.assertEqual(self.refreshes, [])
        self.assertEqual(list(self.lib.glob(".jdg-new-*")), [])

    def test_episode_waits_for_season_then_refreshes(self):
        for n in (1, 2):
            src = self.lib / f"Show - S01E0{n}.mkv"
            make_clip(FFMPEG, src, seconds=2)
            self.enqueue(src, f"e{n}", kind="episode", season=1, episode=n,
                         season_complete=(n == 2))

        for _ in range(2):
            row = db.next_queued(self.conn)
            db.mark(self.conn, row["item_id"], "running")
            self.worker._run_one(row, Path(self.cfg.paths.scratch_dir))

        self.assertEqual(db.counts(self.conn)["done"], 2)
        self.assertEqual(len(self.refreshes), 1, "one refresh, when the season completes")


if __name__ == "__main__":
    unittest.main()
