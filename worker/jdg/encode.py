"""ffmpeg command builders for the browser-safe 720p H.264 MP4 output.

Everything here returns argument lists or parsed values; nothing runs ffmpeg.
The caller (worker) runs the commands and checks the results.

Output layout:
- video: H.264 High 4.0, 8-bit 4:2:0, scaled to the target height
- audio track 0: the original track, stream-copied, marked default
- audio track 1: loudness-normalised AAC stereo, not default
- no embedded subtitles (they are written as WebVTT sidecars)
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class EncodeProfile:
    height: int = 720
    crf: int = 24
    preset: str = "slower"
    tune: str = "film"           # "film" or "animation"
    max_fps: int = 30            # frame rates above this are reduced to it
    maxrate: str = "3M"
    bufsize: str = "6M"
    audio_bitrate: str = "128k"
    loudness_target_lufs: float = -23.0
    loudness_true_peak: float = -2.0
    loudness_lra: float = 11.0


MOVIE_PROFILE = EncodeProfile(crf=24, tune="film")
EPISODE_PROFILE = EncodeProfile(crf=25, tune="film")
ANIMATION_PROFILE = EncodeProfile(crf=25, tune="animation")


def loudnorm_filter(profile: EncodeProfile, measured: dict | None = None) -> str:
    """loudnorm filter string. With `measured` (from pass 1) it runs linear
    two-pass normalisation, which is more accurate than one pass."""
    parts = [
        f"I={profile.loudness_target_lufs}",
        f"TP={profile.loudness_true_peak}",
        f"LRA={profile.loudness_lra}",
    ]
    if measured:
        parts += [
            f"measured_I={measured['input_i']}",
            f"measured_TP={measured['input_tp']}",
            f"measured_LRA={measured['input_lra']}",
            f"measured_thresh={measured['input_thresh']}",
            f"offset={measured['target_offset']}",
            "linear=true",
        ]
    parts.append("print_format=summary")
    return "loudnorm=" + ":".join(parts)


def loudnorm_measure_cmd(src: str, profile: EncodeProfile, audio_index: int = 0,
                         ffmpeg: str = "ffmpeg") -> list[str]:
    """Pass 1: measure loudness of one audio track. The JSON summary is
    printed on stderr; parse it with parse_loudnorm_measure()."""
    return [
        ffmpeg, "-nostdin", "-hide_banner", "-v", "info",
        "-i", src,
        "-map", f"0:a:{audio_index}",
        "-af", (
            f"loudnorm=I={profile.loudness_target_lufs}"
            f":TP={profile.loudness_true_peak}"
            f":LRA={profile.loudness_lra}:print_format=json"
        ),
        "-vn", "-sn", "-f", "null", "-",
    ]


_JSON_BLOCK = re.compile(r"\{[^{}]*\"input_i\"[^{}]*\}", re.S)


def parse_loudnorm_measure(stderr: str) -> dict:
    """Extract the loudnorm JSON block from ffmpeg's stderr."""
    match = _JSON_BLOCK.search(stderr)
    if not match:
        raise ValueError("loudnorm measurement not found in ffmpeg output")
    data = json.loads(match.group(0))
    for key in ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset"):
        if key not in data:
            raise ValueError(f"loudnorm measurement missing {key}")
    return data


def video_filters(profile: EncodeProfile, source_fps: float | None) -> str:
    filters = [f"scale=-2:{profile.height}:flags=lanczos", "format=yuv420p"]
    if source_fps is not None and source_fps > profile.max_fps:
        filters.append(f"fps={profile.max_fps}")
    return ",".join(filters)


def build_encode_cmd(
    src: str,
    dest: str,
    profile: EncodeProfile,
    *,
    has_audio: bool = True,
    source_fps: float | None = None,
    measured_loudness: dict | None = None,
    ffmpeg: str = "ffmpeg",
) -> list[str]:
    """Pass 2: the full encode, muxed as MP4 with faststart."""
    cmd = [
        ffmpeg, "-nostdin", "-y", "-v", "error",
        "-i", src,
        "-map", "0:v:0",
        "-vf", video_filters(profile, source_fps),
        "-c:v", "libx264",
        "-profile:v", "high", "-level", "4.0",
        "-preset", profile.preset,
        "-crf", str(profile.crf),
        "-tune", profile.tune,
        "-maxrate", profile.maxrate, "-bufsize", profile.bufsize,
        "-x264-params", "aq-mode=3",
        "-sn", "-dn",
    ]
    if has_audio:
        cmd += [
            "-map", "0:a:0", "-map", "0:a:0",
            "-c:a:0", "copy", "-disposition:a:0", "default",
            "-c:a:1", "aac", "-b:a:1", profile.audio_bitrate, "-ac:a:1", "2",
            "-filter:a:1", loudnorm_filter(profile, measured_loudness),
            "-disposition:a:1", "0",
        ]
    cmd += ["-movflags", "+faststart", "--", dest]
    return cmd
