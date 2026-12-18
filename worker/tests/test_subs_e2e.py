"""Real speech: Danish audio through faster-whisper in the subtitle environment.

Skipped unless JDG_SUBS_PYTHON points at an interpreter with faster-whisper,
and espeak-ng is installed to generate the speech.
"""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from jdg.pipeline import Job, Tools, process_job
from jdg.refresh import RefreshPolicy
from jdg.config import Subtitles

SUBS_PYTHON = os.environ.get("JDG_SUBS_PYTHON")
FFMPEG = os.environ.get("JDG_FFMPEG") or shutil.which("ffmpeg")
FFPROBE = os.environ.get("JDG_FFPROBE") or shutil.which("ffprobe")
ESPEAK = shutil.which("espeak-ng")
WORKER_DIR = Path(__file__).resolve().parents[1]


@unittest.skipUnless(SUBS_PYTHON and FFMPEG and FFPROBE and ESPEAK,
                     "needs JDG_SUBS_PYTHON, ffmpeg and espeak-ng")
class DanishSubtitleTest(unittest.TestCase):
    def test_danish_speech_becomes_danish_vtt_and_swaps_in(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            wav = root / "speech.wav"
            subprocess.run([ESPEAK, "-v", "da", "-s", "150", "-w", str(wav),
                            "Hej, velkommen til filmen. Det her er en prøve."], check=True)
            src = root / "Film (2024).mkv"
            subprocess.run([
                FFMPEG, "-hide_banner", "-v", "error", "-y",
                "-f", "lavfi", "-i", "testsrc=size=640x360:rate=24",
                "-i", str(wav), "-map", "0:v", "-map", "1:a",
                "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "ac3",
                "-shortest", str(src),
            ], check=True)

            subs = Subtitles(enabled=True, whisper_model="small", device="cpu",
                             compute_type="int8", original_language="da", translate_to=["da"])
            process_job(
                Job(item_id="m-da", kind="movie", path=src),
                scratch_dir=root / "scratch",
                tools=Tools(ffmpeg=FFMPEG, ffprobe=FFPROBE),
                should_pause=lambda: False,
                refresh_policy=RefreshPolicy(),
                on_refresh=lambda: None,
                subtitles=subs,
                subs_python=SUBS_PYTHON,
                subs_cwd=str(WORKER_DIR),
            )

            final = root / "Film (2024).mp4"
            vtt = root / "Film (2024).da.vtt"
            self.assertTrue(final.exists())
            self.assertFalse(src.exists())
            self.assertTrue(vtt.exists())
            text = vtt.read_text(encoding="utf-8").lower()
            self.assertTrue(text.startswith("webvtt"))
            self.assertIn("velkommen", text)


if __name__ == "__main__":
    unittest.main()
