"""Worker process: runs queued jobs one at a time and serves the plugin's HTTP API.

Pausing: the worker pauses when the stress gate says so, or when the user
pauses from the Jellyfin plugin (POST /pause). The gate is re-sampled at most
every `stress.sample_seconds`.

HTTP API (JSON, all requests need header `X-Jdg-Token: <api_token>`):
- POST /jobs      body: list of {item_id, kind, path, series_id?, season?,
                  episode?, season_complete?}. Adds jobs in the order given.
- GET  /status    queue counts and pause state.
- POST /pause     user pause. Also flushes any waiting library refresh.
- POST /resume    user resume.
- POST /retry-errors   requeue jobs that failed.

The API binds to 127.0.0.1 unless `worker.api_host` says otherwise.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
import urllib.request
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import db
from .config import Config
from .pipeline import Job, Tools, process_job
from .refresh import RefreshPolicy
from .stress import Sample, StressGate, Thresholds, count_playback_sessions, read_cpu_temp_c, read_load_per_core

log = logging.getLogger("jdg.worker")


def refresh_jellyfin_library(url: str, api_key: str, timeout: float = 10.0) -> None:
    """Ask Jellyfin to rescan its libraries. Failures are logged, not raised,
    because a missed refresh only delays the item appearing."""
    if not api_key:
        log.warning("no Jellyfin api_key configured; skipping library refresh")
        return
    req = urllib.request.Request(
        url.rstrip("/") + "/Library/Refresh", method="POST",
        headers={"X-Emby-Token": api_key},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout):
            pass
        log.info("requested Jellyfin library refresh")
    except OSError as exc:
        log.error("library refresh failed: %s", exc)


@dataclass
class State:
    user_paused: bool = False
    stress_paused: bool = False
    lock: threading.Lock = field(default_factory=threading.Lock)


class Worker:
    def __init__(self, cfg: Config, conn, *, refresh=None, tools: Tools | None = None):
        self.cfg = cfg
        self.conn = conn
        self.state = State()
        self.db_lock = threading.RLock()  # the connection is shared by the loop and API threads
        self.policy = RefreshPolicy()
        self.gate = StressGate(Thresholds(
            load_high=cfg.stress.load_high, load_low=cfg.stress.load_low,
            temp_high_c=cfg.stress.temp_high_c, temp_low_c=cfg.stress.temp_low_c,
            hold_seconds=cfg.stress.hold_seconds,
            pause_on_playback=cfg.stress.pause_on_playback,
        ))
        self._last_sample = 0.0
        self._refresh = refresh or (lambda: refresh_jellyfin_library(
            cfg.jellyfin.url, cfg.jellyfin.api_key))
        self.tools = tools or Tools(ffmpeg=cfg.paths.ffmpeg, ffprobe=cfg.paths.ffprobe)
        self._stop = threading.Event()

    # --- pause logic -------------------------------------------------

    def _sample_if_due(self) -> None:
        now = time.monotonic()
        if now - self._last_sample < self.cfg.stress.sample_seconds:
            return
        self._last_sample = now
        sessions = 0
        if self.cfg.stress.pause_on_playback and self.cfg.jellyfin.api_key:
            try:
                sessions = count_playback_sessions(self.cfg.jellyfin.url, self.cfg.jellyfin.api_key)
            except OSError as exc:
                log.warning("could not read Jellyfin sessions: %s", exc)
        temp = read_cpu_temp_c()
        sample = Sample(read_load_per_core(), temp, sessions)
        with self.state.lock:
            self.state.stress_paused = self.gate.update(sample, now)

    def should_pause(self) -> bool:
        self._sample_if_due()
        with self.state.lock:
            return self.state.user_paused or self.state.stress_paused

    def pause_by_user(self) -> bool:
        with self.state.lock:
            self.state.user_paused = True
        return self._refresh_if(self.policy.on_user_pause())

    def resume_by_user(self) -> None:
        with self.state.lock:
            self.state.user_paused = False

    def _refresh_if(self, needed: bool) -> bool:
        if needed:
            self._refresh()
        return needed

    # --- main loop ---------------------------------------------------

    def run_forever(self) -> None:
        with self.db_lock:
            n = db.requeue_interrupted(self.conn)
        if n:
            log.info("requeued %d interrupted job(s)", n)
        scratch = Path(self.cfg.paths.scratch_dir)
        while not self._stop.is_set():
            if self.should_pause():
                time.sleep(1.0)
                continue
            with self.db_lock:
                row = db.next_queued(self.conn)
            if row is None:
                time.sleep(2.0)
                continue
            self._run_one(row, scratch)

    def _run_one(self, row, scratch: Path) -> None:
        item_id = row["item_id"]
        with self.db_lock:
            db.mark(self.conn, item_id, "running")
        job = Job(
            item_id=item_id, kind=row["kind"], path=Path(row["path"]),
            season_complete=bool(row["season_complete"]),
        )
        try:
            result = process_job(
                job,
                scratch_dir=scratch,
                tools=self.tools,
                should_pause=self.should_pause,
                refresh_policy=self.policy,
                on_refresh=self._refresh,
                poll_seconds=1.0,
                subtitles=self.cfg.subtitles,
                subs_python=self.cfg.subtitles.python,
            )
            with self.db_lock:
                db.mark_done(
                    self.conn, item_id, original_bytes=result.original_bytes,
                    output_bytes=result.output_bytes, final_path=result.final_path)
        except Exception as exc:  # noqa: BLE001 - one bad job must not stop the worker
            log.error("job %s failed: %s", item_id, exc)
            with self.db_lock:
                db.mark(self.conn, item_id, "error", str(exc)[:2000])

    def stats(self) -> dict:
        """Storage saved, counting only processed files that still exist.

        If the library share has no contents (not mounted), the figures can't
        be trusted: every file would look deleted. That case is reported as
        unavailable instead of zero."""
        share = Path(self.cfg.paths.library_share)
        try:
            share_ok = share.is_dir() and any(share.iterdir())
        except OSError:
            share_ok = False
        if not share_ok:
            return {"available": False, "reason": f"library share {share} is not mounted or empty"}
        with self.db_lock:
            figures = db.storage_stats(self.conn, lambda p: os.path.exists(p))
        return {"available": True, **figures}

    def stop(self) -> None:
        self._stop.set()


def make_handler(worker: Worker, token: str):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):  # keep stdlib access logs quiet
            log.debug(fmt, *args)

        def _reply(self, code: int, body: dict | list) -> None:
            data = json.dumps(body).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _authorised(self) -> bool:
            if not token or self.headers.get("X-Jdg-Token") != token:
                self._reply(401, {"error": "unauthorised"})
                return False
            return True

        def _body(self):
            length = int(self.headers.get("Content-Length") or 0)
            return json.loads(self.rfile.read(length).decode("utf-8") or "null")

        def do_GET(self):  # noqa: N802
            if not self._authorised():
                return
            if self.path == "/stats":
                self._reply(200, worker.stats())
            elif self.path == "/status":
                with worker.state.lock:
                    paused = {"user": worker.state.user_paused, "stress": worker.state.stress_paused}
                with worker.db_lock:
                    counts = db.counts(worker.conn)
                self._reply(200, {"counts": counts, "paused": paused})
            else:
                self._reply(404, {"error": "not found"})

        def do_POST(self):  # noqa: N802
            if not self._authorised():
                return
            try:
                if self.path == "/jobs":
                    jobs = self._body()
                    if not isinstance(jobs, list):
                        return self._reply(400, {"error": "expected a list of jobs"})
                    with worker.db_lock:
                        added = db.enqueue(worker.conn, jobs)
                    return self._reply(200, {"added": added})
                if self.path == "/pause":
                    refreshed = worker.pause_by_user()
                    return self._reply(200, {"paused": True, "refreshed": refreshed})
                if self.path == "/resume":
                    worker.resume_by_user()
                    return self._reply(200, {"paused": False})
                if self.path == "/retry-errors":
                    with worker.db_lock:
                        return self._reply(200, {"requeued": db.retry_errors(worker.conn)})
                return self._reply(404, {"error": "not found"})
            except (ValueError, KeyError, TypeError) as exc:
                return self._reply(400, {"error": str(exc)})

    return Handler


def serve_api(worker: Worker, host: str, port: int, token: str) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer((host, port), make_handler(worker, token))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
