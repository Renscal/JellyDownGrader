"""Worker configuration, loaded from a TOML file. Every key is optional;
missing keys fall back to the defaults below (see README.md, "Configuration")."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path


@dataclass
class Paths:
    library_share: str = "/mnt/jellyfin-media"   # NFS/SMB mount of the Jellyfin library
    scratch_dir: str = "/var/tmp/jdg-scratch"    # local working copies on the worker
    state_db: str = "/var/lib/jdg/state.db"
    ffmpeg: str = "ffmpeg"                       # path to ffmpeg; use a private build if needed
    ffprobe: str = "ffprobe"


@dataclass
class Encoding:
    movie_crf: int = 24
    episode_crf: int = 25
    animation_crf: int = 25
    preset: str = "slower"
    max_fps: int = 30
    maxrate: str = "3M"
    bufsize: str = "6M"
    audio_bitrate: str = "192k"
    audio_channels: int = 2


@dataclass
class Subtitles:
    enabled: bool = True
    python: str = "python3"          # interpreter with faster-whisper installed
    whisper_model: str = "large-v3"
    device: str = "auto"             # "auto", "cuda" or "cpu"
    compute_type: str = "int8"
    original_language: str = "auto"  # "auto" detects the spoken language
    translate_to: list[str] = field(default_factory=lambda: ["da"])
    translation_model: str = "facebook/nllb-200-distilled-600M"


@dataclass
class Stress:
    load_high: float = 1.0
    load_low: float = 0.7
    temp_high_c: float = 85.0
    temp_low_c: float = 78.0
    hold_seconds: float = 60.0
    sample_seconds: float = 15.0
    pause_on_playback: bool = True


@dataclass
class Jellyfin:
    url: str = "http://jellyfin.local:8096"
    api_key: str = ""
    popularity_window_days: int = 7
    recent_series_days: int = 7


@dataclass
class Worker:
    api_host: str = "127.0.0.1"   # bind address for the plugin API
    api_port: int = 8787
    api_token: str = ""           # shared secret the plugin sends as X-Jdg-Token


@dataclass
class Config:
    paths: Paths = field(default_factory=Paths)
    encoding: Encoding = field(default_factory=Encoding)
    subtitles: Subtitles = field(default_factory=Subtitles)
    stress: Stress = field(default_factory=Stress)
    jellyfin: Jellyfin = field(default_factory=Jellyfin)
    worker: Worker = field(default_factory=Worker)


_SECTIONS = {
    "paths": Paths,
    "encoding": Encoding,
    "subtitles": Subtitles,
    "stress": Stress,
    "jellyfin": Jellyfin,
    "worker": Worker,
}


def _fill(cls, raw: dict):
    known = {f.name for f in fields(cls)}
    unknown = set(raw) - known
    if unknown:
        raise ValueError(f"unknown keys for [{cls.__name__}]: {sorted(unknown)}")
    return cls(**raw)


def load_config(path: Path | None) -> Config:
    """Load a TOML config. With no path, returns all defaults."""
    if path is None:
        return Config()
    with open(path, "rb") as fh:
        raw = tomllib.load(fh)
    unknown = set(raw) - set(_SECTIONS)
    if unknown:
        raise ValueError(f"unknown config sections: {sorted(unknown)}")
    kwargs = {name: _fill(cls, raw.get(name, {})) for name, cls in _SECTIONS.items()}
    return Config(**kwargs)
