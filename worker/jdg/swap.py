"""Replacing an original with its processed version.

Lifecycle rule: the original stays in place, unchanged and playable, for the
whole job. The worker only reads it. The processed file is written under a
staging name next to the original, and only once it has passed verification
is it moved into the final path in one atomic step.

Cases:
- Final path == original path (e.g. movie.mp4 -> movie.mp4): one atomic
  os.replace. There is never a moment with no file at that path.
- Final path differs (e.g. movie.mkv -> movie.mp4): the staged file is moved
  to the final path first, then the original is removed. Between those two
  steps both files exist briefly. Jellyfin may list the item twice until the
  library refresh runs, but the item is never missing.

A staged file that is never swapped in (crash, failed check) is removed on
the next start by `recover_staged`. The original is never touched by recovery.
"""

from __future__ import annotations

import os
from pathlib import Path

STAGE_PREFIX = ".jdg-new-"
FINAL_SUFFIX = ".mp4"


class SwapError(Exception):
    pass


def staging_path(original: Path) -> Path:
    """Hidden staging name in the same directory, so the final move is an
    atomic rename on the same filesystem."""
    return original.parent / f"{STAGE_PREFIX}{original.stem}{FINAL_SUFFIX}"


def final_path(original: Path) -> Path:
    return original.with_suffix(FINAL_SUFFIX)


def swap_in(original: Path, staged: Path, verification_failures: list[str]) -> Path:
    """Replace `original` with `staged`. Refuses to run unless verification
    passed. Returns the final path of the processed file."""
    if verification_failures:
        raise SwapError(f"refusing to replace original: {verification_failures}")
    if not original.is_file():
        raise SwapError(f"original missing: {original}")
    if not staged.is_file() or staged.stat().st_size == 0:
        raise SwapError(f"staged file missing or empty: {staged}")

    final = final_path(original)
    if final == original:
        os.replace(staged, original)  # atomic overwrite, no gap
        return final

    if final.exists():
        raise SwapError(f"target already exists, not overwriting: {final}")
    os.replace(staged, final)   # atomic: the new file appears first
    original.unlink()           # then the old one goes
    return final


def recover_staged(directory: Path) -> list[Path]:
    """Remove every staged file in `directory`. Call only at worker start-up,
    when no job is in flight: any staged file left over is from an interrupted
    run that was never swapped in. Originals are never touched. Returns the
    removed paths."""
    removed: list[Path] = []
    for path in directory.glob(f"{STAGE_PREFIX}*"):
        if path.is_file():
            path.unlink(missing_ok=True)
            removed.append(path)
    return removed
