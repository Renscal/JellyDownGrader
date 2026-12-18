"""Queue ordering rules.

Priority:
1. Movies, newest-added first.
2. Series, one at a time, episodes in season/episode order.
   - If any series was added in the last `recent_days`, series are ordered
     newest-added first.
   - Otherwise (no recent additions) series are ordered by 7-day play count,
     newest-added as tiebreak.

Pure functions only: no I/O, so the rules are easy to test.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta


@dataclass(frozen=True)
class Movie:
    id: str
    date_added: datetime
    done: bool = False


@dataclass(frozen=True)
class Episode:
    id: str
    series_id: str
    season: int
    episode: int
    done: bool = False


@dataclass(frozen=True)
class Series:
    id: str
    date_added: datetime
    plays_7d: int = 0


@dataclass
class Library:
    movies: list[Movie] = field(default_factory=list)
    series: list[Series] = field(default_factory=list)
    episodes: list[Episode] = field(default_factory=list)


def _series_order(series: list[Series], now: datetime, recent_days: int) -> list[Series]:
    cutoff = now - timedelta(days=recent_days)
    if any(s.date_added >= cutoff for s in series):
        return sorted(series, key=lambda s: s.date_added, reverse=True)
    return sorted(series, key=lambda s: (-s.plays_7d, -s.date_added.timestamp()))


def build_queue(library: Library, now: datetime, recent_days: int = 7) -> list[str]:
    """Return the ids of pending items in processing order."""
    queue: list[str] = []

    for movie in sorted(library.movies, key=lambda m: m.date_added, reverse=True):
        if not movie.done:
            queue.append(movie.id)

    by_series: dict[str, list[Episode]] = {}
    for ep in library.episodes:
        by_series.setdefault(ep.series_id, []).append(ep)

    for series in _series_order(library.series, now, recent_days):
        for ep in sorted(by_series.get(series.id, []), key=lambda e: (e.season, e.episode)):
            if not ep.done:
                queue.append(ep.id)

    return queue
