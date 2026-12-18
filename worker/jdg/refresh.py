"""When the Jellyfin library is refreshed after a swap.

Rules:
- Movies: refresh after each movie finishes.
- Episodes: refresh only when a whole season is finished, or when the user
  pauses the pipeline from the Jellyfin plugin. Stress pauses do not count.

A refresh picks up every processed file, so once one is triggered the pending
list is cleared.

Pure policy: the caller reports events and acts on the boolean it gets back.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class RefreshPolicy:
    pending_episodes: set[str] = field(default_factory=set)

    def on_movie_done(self) -> bool:
        """A movie was swapped in. Returns True if the library should refresh now."""
        self.pending_episodes.clear()
        return True

    def on_episode_done(self, episode_id: str, season_complete: bool) -> bool:
        """An episode was swapped in. `season_complete` is True when this was
        the last unprocessed episode of its season. Returns True to refresh now."""
        self.pending_episodes.add(episode_id)
        if season_complete:
            self.pending_episodes.clear()
            return True
        return False

    def on_user_pause(self) -> bool:
        """The user paused the pipeline in Jellyfin. Refresh if anything is
        waiting for a refresh."""
        if not self.pending_episodes:
            return False
        self.pending_episodes.clear()
        return True
