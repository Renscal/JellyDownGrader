"""Checks that must all pass before an original file may be deleted.

`check_output` takes the ffprobe result of the new file and the source
duration, and returns the list of failed checks (empty means pass). The rules
are pure so they can be tested without media files.

ffprobe/decode execution lives in `probe_file` and `full_decode_ok`.
"""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass


@dataclass(frozen=True)
class Stream:
    index: int
    codec_type: str
    codec_name: str
    default: bool
    width: int | None = None
    height: int | None = None


@dataclass(frozen=True)
class Probe:
    duration: float | None
    streams: list[Stream]
    format_name: str

    @property
    def video(self) -> list[Stream]:
        return [s for s in self.streams if s.codec_type == "video"]

    @property
    def audio(self) -> list[Stream]:
        return [s for s in self.streams if s.codec_type == "audio"]

    @property
    def subtitle(self) -> list[Stream]:
        return [s for s in self.streams if s.codec_type == "subtitle"]


def parse_probe(raw: str) -> Probe:
    """Parse `ffprobe -of json -show_streams -show_format` output."""
    data = json.loads(raw)
    streams = []
    for s in data.get("streams", []):
        streams.append(Stream(
            index=int(s["index"]),
            codec_type=s.get("codec_type", ""),
            codec_name=s.get("codec_name", ""),
            default=bool(s.get("disposition", {}).get("default", 0)),
            width=s.get("width"),
            height=s.get("height"),
        ))
    fmt = data.get("format", {})
    try:
        duration = float(fmt["duration"])
    except (KeyError, TypeError, ValueError):
        duration = None  # missing or "N/A"
    return Probe(
        duration=duration,
        streams=streams,
        format_name=fmt.get("format_name", ""),
    )


def check_output(probe: Probe, source_duration: float | None, *,
                 target_height: int = 720, duration_tolerance: float = 0.01) -> list[str]:
    """Return a list of failed checks. An empty list means the output passed."""
    failures: list[str] = []

    if not probe.video:
        failures.append("no video stream")
    else:
        v = probe.video[0]
        if v.height != target_height:
            failures.append(f"height is {v.height}, expected {target_height}")
        if v.codec_name != "h264":
            failures.append(f"video codec is {v.codec_name}, expected h264")

    if len(probe.audio) != 1:
        failures.append(f"expected 1 audio track, found {len(probe.audio)}")
    else:
        a = probe.audio[0]
        if not a.default:
            failures.append("the audio track must be default")
        if a.codec_name != "aac":
            failures.append(f"audio codec is {a.codec_name}, expected aac")

    if source_duration and probe.duration:
        allowed = source_duration * duration_tolerance
        if abs(probe.duration - source_duration) > allowed:
            failures.append(
                f"duration {probe.duration:.1f}s differs from source {source_duration:.1f}s "
                f"by more than {duration_tolerance:.0%}"
            )
    elif probe.duration is None:
        failures.append("output duration unknown")

    return failures


def probe_file(ffprobe: str, path: str, timeout: float = 120) -> Probe:
    proc = subprocess.run(
        [ffprobe, "-v", "error", "-print_format", "json",
         "-show_streams", "-show_format", "--", path],
        capture_output=True, text=True, timeout=timeout,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"ffprobe failed on {path}: {proc.stderr.strip()}")
    return parse_probe(proc.stdout)


def full_decode_ok(ffmpeg: str, path: str, timeout: float | None = None) -> tuple[bool, str]:
    """Decode the whole file and report any error output. Catches corruption
    that a header-only probe would miss."""
    proc = subprocess.run(
        [ffmpeg, "-nostdin", "-v", "error", "-i", path, "-map", "0", "-f", "null", "-"],
        capture_output=True, text=True, timeout=timeout,
    )
    stderr = proc.stderr.strip()
    return (proc.returncode == 0 and not stderr), stderr
