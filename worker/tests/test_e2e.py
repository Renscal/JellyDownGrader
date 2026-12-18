"""End-to-end: encode a generated clip with the real ffmpeg, then verify it.

Skipped automatically when ffmpeg/ffprobe can't be found. Set
JDG_FFMPEG and JDG_FFPROBE to point at a specific build.
"""

import os
import shutil
import subprocess
import tempfile
import unittest

from jdg.encode import MOVIE_PROFILE, build_encode_cmd, loudnorm_measure_cmd, parse_loudnorm_measure
from jdg.verify import check_output, full_decode_ok, probe_file

FFMPEG = os.environ.get("JDG_FFMPEG") or shutil.which("ffmpeg")
FFPROBE = os.environ.get("JDG_FFPROBE") or shutil.which("ffprobe")


@unittest.skipUnless(FFMPEG and FFPROBE, "ffmpeg/ffprobe not available")
class EndToEndTests(unittest.TestCase):
    def test_encode_and_verify_generated_clip(self):
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, "src.mkv")
            dest = os.path.join(d, "out.mp4")
            subprocess.run([
                FFMPEG, "-hide_banner", "-v", "error", "-y",
                "-f", "lavfi", "-i", "testsrc=size=1920x1080:rate=24",
                "-f", "lavfi", "-i", "sine=f=440:sample_rate=48000",
                "-t", "4", "-map", "0:v", "-map", "1:a",
                "-c:v", "libx264", "-preset", "ultrafast",
                "-c:a", "ac3", "-b:a", "384k", src,
            ], check=True)

            measure = loudnorm_measure_cmd(src, MOVIE_PROFILE, 0)
            measure[0] = FFMPEG
            stderr = subprocess.run(measure, capture_output=True, text=True).stderr
            measured = parse_loudnorm_measure(stderr)

            cmd = build_encode_cmd(src, dest, MOVIE_PROFILE, source_fps=24.0,
                                   measured_loudness=measured)
            cmd[0] = FFMPEG
            proc = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(proc.returncode, 0, proc.stderr)

            probe = probe_file(FFPROBE, dest)
            source_duration = probe_file(FFPROBE, src).duration
            self.assertEqual(check_output(probe, source_duration), [])

            ok, err = full_decode_ok(FFMPEG, dest)
            self.assertTrue(ok, err)


if __name__ == "__main__":
    unittest.main()
