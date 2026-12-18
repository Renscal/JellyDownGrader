"""Stress gate: decides when the worker should pause.

The decision logic (`StressGate`) is pure and tested. The sampler functions
read the real machine: load average, CPU temperature and Jellyfin sessions.

Rules:
- Pause immediately when any high threshold is crossed, or when Jellyfin has
  active playback sessions (if `pause_on_playback` is set).
- Resume only after every low threshold has held for `hold_seconds`
  continuously (hysteresis, so the worker doesn't flap around a limit).
"""

from __future__ import annotations

import json
import os
import urllib.request
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Sample:
    load_per_core: float          # 5-minute load average divided by core count
    cpu_temp_c: float | None      # hottest thermal zone, None if unavailable
    playback_sessions: int        # active Jellyfin playback sessions


@dataclass(frozen=True)
class Thresholds:
    load_high: float = 1.0
    load_low: float = 0.7
    temp_high_c: float = 85.0
    temp_low_c: float = 78.0
    hold_seconds: float = 60.0
    pause_on_playback: bool = True


class StressGate:
    """Feed samples with a timestamp; `paused` tells the worker what to do."""

    def __init__(self, thresholds: Thresholds):
        self.t = thresholds
        self.paused = False
        self._calm_since: float | None = None

    def _is_high(self, s: Sample) -> bool:
        if s.load_per_core > self.t.load_high:
            return True
        if s.cpu_temp_c is not None and s.cpu_temp_c >= self.t.temp_high_c:
            return True
        return self.t.pause_on_playback and s.playback_sessions > 0

    def _is_calm(self, s: Sample) -> bool:
        if s.load_per_core > self.t.load_low:
            return False
        if s.cpu_temp_c is not None and s.cpu_temp_c > self.t.temp_low_c:
            return False
        return not (self.t.pause_on_playback and s.playback_sessions > 0)

    def update(self, sample: Sample, now: float) -> bool:
        """Return True if the worker should be paused after this sample."""
        if self._is_high(sample):
            self.paused = True
            self._calm_since = None
        elif self.paused:
            if self._is_calm(sample):
                if self._calm_since is None:
                    self._calm_since = now
                elif now - self._calm_since >= self.t.hold_seconds:
                    self.paused = False
                    self._calm_since = None
            else:
                self._calm_since = None
        return self.paused


def read_load_per_core() -> float:
    """5-minute load average divided by the core count. os.getloadavg() returns
    (1-, 5-, 15-minute) in that order, so index 1 is the 5-minute value."""
    return os.getloadavg()[1] / (os.cpu_count() or 1)


def read_cpu_temp_c() -> float | None:
    """Hottest thermal zone in millidegrees under /sys, converted to °C."""
    temps: list[float] = []
    for zone in Path("/sys/class/thermal").glob("thermal_zone*/temp"):
        try:
            temps.append(int(zone.read_text().strip()) / 1000.0)
        except (OSError, ValueError):
            continue
    return max(temps) if temps else None


def count_playback_sessions(base_url: str, api_key: str, timeout: float = 5.0) -> int:
    """Count Jellyfin sessions that are currently playing something."""
    req = urllib.request.Request(
        base_url.rstrip("/") + "/Sessions",
        headers={"X-Emby-Token": api_key},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        sessions = json.loads(resp.read().decode("utf-8"))
    return sum(1 for s in sessions if s.get("NowPlayingItem"))
