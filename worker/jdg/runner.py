"""Runs an external command (ffmpeg, whisper) and can pause it.

Pausing sends SIGSTOP to the process group, so ffmpeg keeps its progress and
resumes exactly where it stopped when SIGCONT is sent. The process runs in
its own session so the signal reaches its children too.
"""

from __future__ import annotations

import os
import signal
import subprocess
import time
from dataclasses import dataclass
from typing import Callable


@dataclass
class RunResult:
    returncode: int
    stderr: str
    paused_seconds: float
    stdout: str = ""


class CommandFailed(Exception):
    pass


def run_pausable(
    args: list[str],
    *,
    should_pause: Callable[[], bool],
    poll_seconds: float = 1.0,
    timeout: float | None = None,
    capture_stdout: bool = False,
    cwd: str | None = None,
    input_text: str | None = None,
) -> RunResult:
    """Run `args`. Whenever `should_pause()` is True the process group is
    stopped; it is resumed once `should_pause()` goes False."""
    proc = subprocess.Popen(
        args,
        stdout=subprocess.PIPE if capture_stdout else subprocess.DEVNULL,
        stdin=subprocess.PIPE if input_text is not None else subprocess.DEVNULL,
        stderr=subprocess.PIPE, text=True, start_new_session=True, cwd=cwd,
    )
    if input_text is not None:
        proc.stdin.write(input_text)
        proc.stdin.close()
    pgid = os.getpgid(proc.pid)
    stopped = False
    paused_total = 0.0
    started = time.monotonic()

    try:
        while True:
            try:
                proc.wait(timeout=poll_seconds)
                break
            except subprocess.TimeoutExpired:
                pass

            if timeout is not None and time.monotonic() - started > timeout:
                os.killpg(pgid, signal.SIGKILL)
                proc.wait()
                raise CommandFailed(f"timed out after {timeout}s: {args[0]}")

            want_pause = should_pause()
            if want_pause and not stopped:
                os.killpg(pgid, signal.SIGSTOP)
                stopped = True
                pause_started = time.monotonic()
            elif not want_pause and stopped:
                os.killpg(pgid, signal.SIGCONT)
                stopped = False
                paused_total += time.monotonic() - pause_started
    finally:
        if proc.poll() is None:
            os.killpg(pgid, signal.SIGKILL)
            proc.wait()

    stderr = ""
    if proc.stderr:
        stderr = proc.stderr.read()
        proc.stderr.close()
    stdout = ""
    if proc.stdout:
        stdout = proc.stdout.read()
        proc.stdout.close()
    return RunResult(proc.returncode, stderr.strip(), paused_total, stdout)
