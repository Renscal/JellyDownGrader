"""Processes one job: encode, verify, stage, swap, then refresh policy.

The original is only read during the job. It is replaced by `swap.swap_in`
after every check passes, and only then is the library refresh considered.
"""

from __future__ import annotations

import logging
import os
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import verify
from .encode import ANIMATION_PROFILE, EPISODE_PROFILE, MOVIE_PROFILE, EncodeProfile, build_encode_cmd
from .refresh import RefreshPolicy
from .runner import CommandFailed, run_pausable
from .swap import staging_path, swap_in

log = logging.getLogger("jdg.pipeline")


@dataclass
class Job:
    item_id: str
    kind: str                 # "movie" or "episode"
    path: Path
    season_complete: bool = False


@dataclass
class Tools:
    ffmpeg: str = "ffmpeg"
    ffprobe: str = "ffprobe"


def profile_for(job: Job, animation: bool = False) -> EncodeProfile:
    if animation:
        return ANIMATION_PROFILE
    return MOVIE_PROFILE if job.kind == "movie" else EPISODE_PROFILE


def process_job(
    job: Job,
    *,
    scratch_dir: Path,
    tools: Tools,
    should_pause: Callable[[], bool],
    refresh_policy: RefreshPolicy,
    on_refresh: Callable[[], None],
    poll_seconds: float = 1.0,
    animation: bool = False,
) -> None:
    """Run one job. Raises on any failure; the original is untouched in that case."""
    if not job.path.is_file():
        raise FileNotFoundError(f"source missing: {job.path}")

    scratch_dir.mkdir(parents=True, exist_ok=True)
    work = scratch_dir / f"{job.item_id}.mp4"
    work.unlink(missing_ok=True)

    try:
        # 1. Encode (reads the original, writes only to scratch).
        profile = profile_for(job, animation)
        source_probe = verify.probe_file(tools.ffprobe, str(job.path))
        fps = None
        if source_probe.video:
            fps = _frame_rate(tools, str(job.path))
        cmd = build_encode_cmd(
            str(job.path), str(work), profile,
            has_audio=bool(source_probe.audio), source_fps=fps, ffmpeg=tools.ffmpeg,
        )
        result = run_pausable(cmd, should_pause=should_pause, poll_seconds=poll_seconds)
        if result.returncode != 0:
            raise CommandFailed(f"encode failed: {result.stderr}")

        # 2. Verify the scratch output.
        out_probe = verify.probe_file(tools.ffprobe, str(work))
        failures = verify.check_output(out_probe, source_probe.duration)
        ok, decode_err = verify.full_decode_ok(tools.ffmpeg, str(work))
        if not ok:
            failures.append(f"full decode failed: {decode_err[:200]}")
        if failures:
            raise CommandFailed(f"verification failed: {failures}")

        # 3. Stage next to the original on the share, then check the copy.
        staged = staging_path(job.path)
        _copy_fsync(work, staged)
        if staged.stat().st_size != work.stat().st_size:
            raise CommandFailed("staged copy size differs from verified output")

        # 4. Swap. The original is replaced only now.
        swap_in(job.path, staged, [])
    finally:
        work.unlink(missing_ok=True)

    # 5. Refresh only as the policy allows.
    if job.kind == "movie":
        refresh_now = refresh_policy.on_movie_done()
    else:
        refresh_now = refresh_policy.on_episode_done(job.item_id, job.season_complete)
    if refresh_now:
        on_refresh()
    log.info("done %s", job.path.name)


def _frame_rate(tools: Tools, path: str) -> float | None:
    import subprocess
    proc = subprocess.run(
        [tools.ffprobe, "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=avg_frame_rate", "-of", "default=nk=1:nw=1", path],
        capture_output=True, text=True,
    )
    raw = proc.stdout.strip()
    if not raw or "/" not in raw:
        return None
    num, den = raw.split("/", 1)
    try:
        return float(num) / float(den) if float(den) else None
    except ValueError:
        return None


def _copy_fsync(src: Path, dst: Path) -> None:
    tmp = dst.with_suffix(dst.suffix + ".part")
    with open(src, "rb") as r, open(tmp, "wb") as w:
        shutil.copyfileobj(r, w, length=8 * 1024 * 1024)
        w.flush()
        os.fsync(w.fileno())
    os.replace(tmp, dst)
