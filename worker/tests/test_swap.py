import tempfile
import unittest
from pathlib import Path

from jdg.swap import (
    STAGE_PREFIX,
    SwapError,
    final_path,
    recover_staged,
    staging_path,
    swap_in,
)


class SwapTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def _file(self, name, data=b"x"):
        p = self.dir / name
        p.write_bytes(data)
        return p

    def test_original_is_untouched_while_staging(self):
        original = self._file("movie.mkv", b"ORIGINAL")
        staged = staging_path(original)
        staged.write_bytes(b"NEW")
        # Processing in progress: the original is still exactly as it was.
        self.assertEqual(original.read_bytes(), b"ORIGINAL")
        self.assertTrue(original.exists())

    def test_same_name_replace_is_atomic_overwrite(self):
        original = self._file("movie.mp4", b"ORIGINAL")
        staged = staging_path(original)
        staged.write_bytes(b"NEW")
        result = swap_in(original, staged, [])
        self.assertEqual(result, original)
        self.assertEqual(original.read_bytes(), b"NEW")
        self.assertFalse(staged.exists())

    def test_different_extension_creates_mp4_then_removes_original(self):
        original = self._file("movie.mkv", b"ORIGINAL")
        staged = staging_path(original)
        staged.write_bytes(b"NEW")
        result = swap_in(original, staged, [])
        self.assertEqual(result, self.dir / "movie.mp4")
        self.assertEqual(result.read_bytes(), b"NEW")
        self.assertFalse(original.exists())
        self.assertFalse(staged.exists())

    def test_refuses_to_swap_when_verification_failed(self):
        original = self._file("movie.mkv", b"ORIGINAL")
        staged = staging_path(original)
        staged.write_bytes(b"BAD")
        with self.assertRaises(SwapError):
            swap_in(original, staged, ["duration off"])
        self.assertEqual(original.read_bytes(), b"ORIGINAL")
        self.assertTrue(staged.exists())

    def test_refuses_empty_staged_file(self):
        original = self._file("movie.mkv", b"ORIGINAL")
        staged = staging_path(original)
        staged.write_bytes(b"")
        with self.assertRaises(SwapError):
            swap_in(original, staged, [])
        self.assertEqual(original.read_bytes(), b"ORIGINAL")

    def test_refuses_to_overwrite_a_different_existing_file(self):
        original = self._file("movie.mkv", b"ORIGINAL")
        self._file("movie.mp4", b"SOMETHING ELSE")
        staged = staging_path(original)
        staged.write_bytes(b"NEW")
        with self.assertRaises(SwapError):
            swap_in(original, staged, [])
        self.assertEqual(original.read_bytes(), b"ORIGINAL")
        self.assertEqual((self.dir / "movie.mp4").read_bytes(), b"SOMETHING ELSE")

    def test_missing_original_refused(self):
        staged = self.dir / (STAGE_PREFIX + "ghost.mp4")
        staged.write_bytes(b"NEW")
        with self.assertRaises(SwapError):
            swap_in(self.dir / "ghost.mkv", staged, [])

    def test_recover_removes_only_staged_leftovers(self):
        original = self._file("movie.mkv", b"ORIGINAL")
        leftover = staging_path(original)
        leftover.write_bytes(b"PARTIAL")
        removed = recover_staged(self.dir)
        self.assertEqual(removed, [leftover])
        self.assertFalse(leftover.exists())
        self.assertEqual(original.read_bytes(), b"ORIGINAL")

    def test_sidecars_move_with_the_video(self):
        original = self._file("movie.mkv", b"ORIGINAL")
        staged = staging_path(original)
        staged.write_bytes(b"NEW")
        side_staged = self.dir / (STAGE_PREFIX + "movie.en.vtt")
        side_staged.write_text("WEBVTT\n")
        side_final = self.dir / "movie.en.vtt"
        swap_in(original, staged, [], sidecars=[(side_staged, side_final)])
        self.assertEqual((self.dir / "movie.mp4").read_bytes(), b"NEW")
        self.assertTrue(side_final.exists())
        self.assertFalse(side_staged.exists())
        self.assertFalse(original.exists())

    def test_missing_sidecar_refuses_before_touching_original(self):
        original = self._file("movie.mkv", b"ORIGINAL")
        staged = staging_path(original)
        staged.write_bytes(b"NEW")
        with self.assertRaises(SwapError):
            swap_in(original, staged, [], sidecars=[(self.dir / "nope.vtt", self.dir / "movie.en.vtt")])
        self.assertEqual(original.read_bytes(), b"ORIGINAL")
        self.assertFalse((self.dir / "movie.mp4").exists())

    def test_paths(self):
        original = self.dir / "Show - S01E01.mkv"
        self.assertEqual(final_path(original), self.dir / "Show - S01E01.mp4")
        self.assertEqual(staging_path(original).name,
                         STAGE_PREFIX + "Show - S01E01.mp4")


if __name__ == "__main__":
    unittest.main()
