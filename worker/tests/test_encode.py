import unittest

from jdg.encode import (
    ANIMATION_PROFILE,
    EPISODE_PROFILE,
    MOVIE_PROFILE,
    build_encode_cmd,
    video_filters,
)


class EncodeCommandTests(unittest.TestCase):
    def test_profile_values(self):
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

    def test_single_aac_audio_track_is_the_default(self):
        cmd = build_encode_cmd("in.mkv", "out.mp4", MOVIE_PROFILE, source_fps=24.0)
        joined = " ".join(cmd)
        self.assertIn("-map 0:a:0 -c:a aac -b:a 192k -ac 2", joined)
        self.assertIn("-disposition:a:0 default", joined)
        self.assertEqual(cmd.count("-map"), 2)  # exactly one video and one audio stream

    def test_no_second_audio_track_or_loudness_filter(self):
        cmd = build_encode_cmd("in.mkv", "out.mp4", MOVIE_PROFILE)
        joined = " ".join(cmd)
        self.assertNotIn("0:a:1", joined)
        self.assertNotIn("loudnorm", joined)

    def test_stream_settings(self):
        cmd = build_encode_cmd("in.mkv", "out.mp4", MOVIE_PROFILE)
        joined = " ".join(cmd)
        self.assertIn("-profile:v high -level 4.0", joined)
        self.assertIn("-sn -dn", joined)
        self.assertIn("-movflags +faststart", joined)
        self.assertEqual(cmd[-2:], ["--", "out.mp4"])

    def test_encode_cmd_without_audio_maps_no_audio(self):
        cmd = build_encode_cmd("in.mkv", "out.mp4", MOVIE_PROFILE, has_audio=False)
        self.assertNotIn("0:a:0", cmd)

    def test_custom_ffmpeg_binary_is_used(self):
        path = "/home/you/.local/bin/ffmpeg"
        self.assertEqual(build_encode_cmd("in.mkv", "out.mp4", MOVIE_PROFILE, ffmpeg=path)[0], path)


if __name__ == "__main__":
    unittest.main()
