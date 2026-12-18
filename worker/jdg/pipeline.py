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

import json
import sys
from pathlib import Path as _Path

from . import verify, subs as subtitles_mod
from .config import Subtitles
from .encode import ANIMATION_PROFILE, EPISODE_PROFILE, MOVIE_PROFILE, EncodeProfile, build_encode_cmd
from .refresh import RefreshPolicy
from .runner import CommandFailed, run_pausable
from .swap import STAGE_PREFIX, final_path, staging_path, swap_in

log = logging.getLogger("jdg.pipeline")


@dataclass
class Job:
    item_id: str
    kind: str                 # "movie" or "episode"
    path: Path
    season_complete: bool = False


@dataclass(frozen=True)
class ProcessResult:
    original_bytes: int
    output_bytes: int          # processed file plus subtitle sidecars
    final_path: str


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
    subtitles: Subtitles | None = None,
    subs_python: str = sys.executable,
    subs_cwd: str = str(_Path(__file__).resolve().parents[1]),
) -> "ProcessResult":
    """Run one job and return its storage figures. Raises on any failure; the
    original is untouched in that case."""
    if not job.path.is_file():
        raise FileNotFoundError(f"source missing: {job.path}")
    original_bytes = job.path.stat().st_size

    scratch_dir.mkdir(parents=True, exist_ok=True)
    work = scratch_dir / f"{job.item_id}.mp4"
    work.unlink(missing_ok=True)
    to_clean: list[Path] = []
    sidecar_finals: list[Path] = []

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

        # 3. Subtitles: transcribe the original (read-only) and translate.
        subtitle_files: list[tuple[str, Path]] = []
        if subtitles is not None and subtitles.enabled:
            subtitle_files = _make_subtitles(
                job, subtitles, scratch_dir, python=subs_python, cwd=subs_cwd,
                should_pause=should_pause, poll_seconds=poll_seconds)

        # 4. Stage next to the original on the share, then check the copies.
        staged = staging_path(job.path)
        _copy_fsync(work, staged)
        if staged.stat().st_size != work.stat().st_size:
            raise CommandFailed("staged copy size differs from verified output")
        sidecars: list[tuple[Path, Path]] = []
        for lang, vtt in subtitle_files:
            staged_vtt = job.path.parent / f"{STAGE_PREFIX}{job.path.stem}.{lang}.vtt"
            _copy_fsync(vtt, staged_vtt)
            to_clean.append(staged_vtt)
            final_vtt = final_path(job.path).with_name(f"{final_path(job.path).stem}.{lang}.vtt")
            sidecars.append((staged_vtt, final_vtt))
        to_clean.append(staged)

        # 5. Swap. The original is replaced only now.
        swap_in(job.path, staged, [], sidecars=sidecars)
        sidecar_finals = [final for _, final in sidecars]
    finally:
        work.unlink(missing_ok=True)
        for leftover in to_clean:
            leftover.unlink(missing_ok=True)

    # 6. Refresh only as the policy allows.
    if job.kind == "movie":
        refresh_now = refresh_policy.on_movie_done()
    else:
        refresh_now = refresh_policy.on_episode_done(job.item_id, job.season_complete)
    if refresh_now:
        on_refresh()
    output_bytes = final_path(job.path).stat().st_size
    for vtt in sidecar_finals:
        output_bytes += vtt.stat().st_size
    log.info("done %s", job.path.name)
    return ProcessResult(original_bytes, output_bytes, str(final_path(job.path)))


def _make_subtitles(job: Job, subs: Subtitles, scratch: Path, *, python: str, cwd: str,
                    should_pause: Callable[[], bool], poll_seconds: float) -> list[tuple[str, Path]]:
    """Transcribe the original in its spoken language, then translate for each
    target language that differs from it. Runs in the subtitle environment so
    it can be paused. Returns (language, vtt_path) pairs in scratch."""
    lang_arg = subs.original_language or "auto"
    run = run_pausable(
        [python, "-m", "jdg.subs_cli", "transcribe", str(job.path),
         subs.whisper_model, subs.device, subs.compute_type, lang_arg],
        should_pause=should_pause, poll_seconds=poll_seconds, capture_stdout=True, cwd=cwd,
    )
    if run.returncode != 0:
        raise CommandFailed(f"transcription failed: {run.stderr[-500:]}")
    data = json.loads(run.stdout)
    source = data["language"]
    cues = [subtitles_mod.Cue(c["start"], c["end"], c["text"]) for c in data["cues"]]
    if not any(c.text.strip() for c in cues):
        raise CommandFailed("no speech found; refusing an empty subtitle track")

    outputs: list[tuple[str, Path]] = []
    src_vtt = scratch / f"{job.item_id}.{source}.vtt"
    subtitles_mod.write_vtt(str(src_vtt), cues)
    outputs.append((source, src_vtt))

    for target in subs.translate_to:
        if not subtitles_mod.needs_translation(source, target):
            continue
        run = run_pausable(
            [python, "-m", "jdg.subs_cli", "translate", subs.translation_model, source, target],
            should_pause=should_pause, poll_seconds=poll_seconds, capture_stdout=True, cwd=cwd,
            input_text=json.dumps([{"start": c.start, "end": c.end, "text": c.text} for c in cues]),
        )
        if run.returncode != 0:
            raise CommandFailed(f"translation to {target} failed: {run.stderr[-500:]}")
        translated = [subtitles_mod.Cue(c["start"], c["end"], c["text"])
                      for c in json.loads(run.stdout)["cues"]]
        vtt = scratch / f"{job.item_id}.{target}.vtt"
        subtitles_mod.write_vtt(str(vtt), translated)
        outputs.append((target, vtt))
    return outputs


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
