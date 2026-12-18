import tempfile
import unittest
from pathlib import Path

from jdg.config import load_config


class ConfigTests(unittest.TestCase):
    def test_no_file_gives_defaults(self):
        cfg = load_config(None)
        self.assertEqual(cfg.encoding.movie_crf, 24)
        self.assertEqual(cfg.loudness.target_lufs, -23.0)
        self.assertEqual(cfg.subtitles.translate_to, ["da"])

    def test_partial_file_overrides_only_given_keys(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "jdg.toml"
            p.write_text('[encoding]\nmovie_crf = 22\n\n[loudness]\ntarget_lufs = -16.0\n')
            cfg = load_config(p)
            self.assertEqual(cfg.encoding.movie_crf, 22)
            self.assertEqual(cfg.encoding.episode_crf, 25)
            self.assertEqual(cfg.loudness.target_lufs, -16.0)

    def test_unknown_key_is_an_error(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "jdg.toml"
            p.write_text("[encoding]\nmovie_crff = 22\n")
            with self.assertRaises(ValueError):
                load_config(p)

    def test_unknown_section_is_an_error(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "jdg.toml"
            p.write_text("[nope]\nx = 1\n")
            with self.assertRaises(ValueError):
                load_config(p)


if __name__ == "__main__":
    unittest.main()
