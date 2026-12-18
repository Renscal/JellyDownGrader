import unittest

from jdg.encode import (
    ANIMATION_PROFILE,
    EPISODE_PROFILE,
    MOVIE_PROFILE,
    build_encode_cmd,
    loudnorm_filter,
    loudnorm_measure_cmd,
    parse_loudnorm_measure,
    video_filters,
)

LOUDNORM_STDERR = """
[Parsed_loudnorm_0 @ 0x55] Summary:
{
\t"input_i" : "-18.42",
\t"input_tp" : "-0.71",
\t"input_lra" : "9.10",
\t"input_thresh" : "-29.02",
\t"output_i" : "-23.01",
\t"target_offset" : "-0.50"
}
"""


class EncodeCommandTests(unittest.TestCase):
    def test_movie_profile_values(self):
        self.assertEqual(MOVIE_PROFILE.crf, 24)
        self.assertEqual(MOVIE_PROFILE.tune, "film")
        self.assertEqual(EPISODE_PROFILE.crf, 25)
        self.assertEqual(ANIMATION_PROFILE.tune, "animation")

    def test_video_filters_scale_and_format_without_fps_cap_for_24p(self):
        self.assertEqual(
            video_filters(MOVIE_PROFILE, 23.976),
            "scale=-2:720:flags=lanczos,format=yuv420p",
        )

    def test_video_filters_cap_50_fps_to_30(self):
        self.assertEqual(
            video_filters(MOVIE_PROFILE, 50.0),
            "scale=-2:720:flags=lanczos,format=yuv420p,fps=30",
        )

    def test_encode_cmd_keeps_original_audio_default_and_adds_normalised_track(self):
        cmd = build_encode_cmd("in.mkv", "out.mp4", MOVIE_PROFILE, source_fps=24.0)
        joined = " ".join(cmd)
        self.assertIn("-map 0:a:0 -map 0:a:0", joined)
        self.assertIn("-c:a:0 copy -disposition:a:0 default", joined)
        self.assertIn("-c:a:1 aac -b:a:1 128k -ac:a:1 2", joined)
        self.assertIn("-disposition:a:1 0", joined)
        self.assertIn("-profile:v high -level 4.0", joined)
        self.assertIn("-sn -dn", joined)
        self.assertIn("-movflags +faststart", joined)
        self.assertEqual(cmd[-2:], ["--", "out.mp4"])

    def test_encode_cmd_without_audio_maps_no_audio(self):
        cmd = build_encode_cmd("in.mkv", "out.mp4", MOVIE_PROFILE, has_audio=False)
        self.assertNotIn("0:a:0", cmd)

    def test_loudnorm_single_pass_uses_target_only(self):
        f = loudnorm_filter(MOVIE_PROFILE)
        self.assertEqual(f, "loudnorm=I=-23.0:TP=-2.0:LRA=11.0:print_format=summary")

    def test_loudnorm_second_pass_uses_measurements(self):
        measured = parse_loudnorm_measure(LOUDNORM_STDERR)
        f = loudnorm_filter(MOVIE_PROFILE, measured)
        self.assertIn("measured_I=-18.42", f)
        self.assertIn("measured_TP=-0.71", f)
        self.assertIn("offset=-0.50", f)
        self.assertIn("linear=true", f)

    def test_measure_cmd_targets_requested_audio_track(self):
        cmd = loudnorm_measure_cmd("in.mkv", MOVIE_PROFILE, audio_index=1)
        self.assertIn("0:a:1", cmd)
        self.assertIn("print_format=json", " ".join(cmd))

    def test_custom_ffmpeg_binary_is_used_for_both_commands(self):
        path = "/home/you/.local/bin/ffmpeg"
        enc = build_encode_cmd("in.mkv", "out.mp4", MOVIE_PROFILE, ffmpeg=path)
        meas = loudnorm_measure_cmd("in.mkv", MOVIE_PROFILE, ffmpeg=path)
        self.assertEqual(enc[0], path)
        self.assertEqual(meas[0], path)

    def test_parse_rejects_output_without_measurement(self):
        with self.assertRaises(ValueError):
            parse_loudnorm_measure("no json here")


if __name__ == "__main__":
    unittest.main()
