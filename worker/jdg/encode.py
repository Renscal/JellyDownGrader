"""ffmpeg command builder for the browser-safe 720p H.264 MP4 output.

Everything here returns argument lists; nothing runs ffmpeg. The caller (the
worker) runs the command and checks the result.

Output:
- video: H.264 High 4.0, 8-bit 4:2:0, scaled to the target height
- one audio track: the original audio converted to AAC-LC stereo, default
- no embedded subtitles (they are written as WebVTT sidecars)

Every stream is browser-playable, so playback needs no server-side transcode.
"""

from __future__ import annotations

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
    audio_bitrate: str = "192k"
    audio_channels: int = 2


MOVIE_PROFILE = EncodeProfile(crf=24, tune="film")
EPISODE_PROFILE = EncodeProfile(crf=25, tune="film")
ANIMATION_PROFILE = EncodeProfile(crf=25, tune="animation")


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
    ffmpeg: str = "ffmpeg",
) -> list[str]:
    """Full encode to MP4 with faststart: one video stream, one AAC audio
    stream marked default, no subtitles or other streams."""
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
            "-map", "0:a:0",
            "-c:a", "aac", "-b:a", profile.audio_bitrate,
            "-ac", str(profile.audio_channels),
            "-disposition:a:0", "default",
        ]
    cmd += ["-movflags", "+faststart", "--", dest]
    return cmd
