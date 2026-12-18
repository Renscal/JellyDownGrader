import json
import unittest

from jdg.verify import check_output, parse_probe


def probe_json(*, height=720, codec="h264", audio=1, audio_codec="aac", default=True,
               duration="5400.0", subs=0):
    streams = [{"index": 0, "codec_type": "video", "codec_name": codec,
                "width": 1280, "height": height, "disposition": {"default": 1}}]
    for i in range(audio):
        streams.append({
            "index": 1 + i, "codec_type": "audio", "codec_name": audio_codec,
            "disposition": {"default": int(default)},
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
        self.assertEqual(len(p.audio), 1)
        self.assertAlmostEqual(p.duration, 5400.0)
        self.assertTrue(p.audio[0].default)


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

    def test_two_audio_tracks_fails(self):
        p = parse_probe(probe_json(audio=2))
        self.assertTrue(any("1 audio track" in f for f in check_output(p, 5400.0)))

    def test_no_audio_fails(self):
        p = parse_probe(probe_json(audio=0))
        self.assertTrue(any("1 audio track" in f for f in check_output(p, 5400.0)))

    def test_audio_not_default_fails(self):
        p = parse_probe(probe_json(default=False))
        self.assertTrue(any("default" in f for f in check_output(p, 5400.0)))

    def test_non_aac_audio_fails(self):
        p = parse_probe(probe_json(audio_codec="ac3"))
        self.assertTrue(any("aac" in f for f in check_output(p, 5400.0)))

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
