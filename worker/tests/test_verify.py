import json
import unittest

from jdg.verify import check_output, parse_probe


def probe_json(*, height=720, codec="h264", audio=2, default0=True, default1=False,
               duration="5400.0", subs=0):
    streams = [{"index": 0, "codec_type": "video", "codec_name": codec,
                "width": 1280, "height": height, "disposition": {"default": 1}}]
    for i in range(audio):
        streams.append({
            "index": 1 + i, "codec_type": "audio", "codec_name": "aac",
            "disposition": {"default": int(default0 if i == 0 else default1)},
        })
    for i in range(subs):
        streams.append({"index": 10 + i, "codec_type": "subtitle",
                        "codec_name": "webvtt", "disposition": {"default": 0}})
    return json.dumps({"streams": streams,
                       "format": {"duration": duration, "format_name": "mov,mp4"}})


class ParseProbeTests(unittest.TestCase):
    def test_parses_streams_and_duration(self):
        p = parse_probe(probe_json())
        self.assertEqual(len(p.video), 1)
        self.assertEqual(len(p.audio), 2)
        self.assertAlmostEqual(p.duration, 5400.0)
        self.assertTrue(p.audio[0].default)
        self.assertFalse(p.audio[1].default)


class CheckOutputTests(unittest.TestCase):
    def test_good_output_passes(self):
        p = parse_probe(probe_json())
        self.assertEqual(check_output(p, 5400.0), [])

    def test_wrong_height_fails(self):
        p = parse_probe(probe_json(height=1080))
        self.assertTrue(any("height" in f for f in check_output(p, 5400.0)))

    def test_non_h264_fails(self):
        p = parse_probe(probe_json(codec="hevc"))
        self.assertTrue(any("h264" in f for f in check_output(p, 5400.0)))

    def test_missing_second_audio_track_fails(self):
        p = parse_probe(probe_json(audio=1))
        self.assertTrue(any("2 audio tracks" in f for f in check_output(p, 5400.0)))

    def test_new_track_marked_default_fails(self):
        p = parse_probe(probe_json(default0=False, default1=True))
        self.assertTrue(any("default" in f for f in check_output(p, 5400.0)))

    def test_both_tracks_default_fails(self):
        p = parse_probe(probe_json(default0=True, default1=True))
        self.assertTrue(any("default" in f for f in check_output(p, 5400.0)))

    def test_duration_outside_one_percent_fails(self):
        p = parse_probe(probe_json(duration="5300.0"))
        self.assertTrue(any("duration" in f for f in check_output(p, 5400.0)))

    def test_duration_within_one_percent_passes(self):
        p = parse_probe(probe_json(duration="5380.0"))
        self.assertEqual(check_output(p, 5400.0), [])

    def test_missing_output_duration_fails(self):
        p = parse_probe(probe_json(duration="N/A"))
        self.assertTrue(any("duration unknown" in f for f in check_output(p, 5400.0)))


if __name__ == "__main__":
    unittest.main()
