"""Command line: `python3 -m jdg --config /etc/jdg/jdg.toml`."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from . import db
from .config import load_config
from .worker import Worker, serve_api


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="jdg", description="JellyDownGrader worker")
    parser.add_argument("--config", type=Path, default=None, help="path to jdg.toml")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    cfg = load_config(args.config)
    if not cfg.worker.api_token:
        print("refusing to start: [worker] api_token is empty", file=sys.stderr)
        return 1

    conn = db.connect(Path(cfg.paths.state_db))
    worker = Worker(cfg, conn)
    serve_api(worker, cfg.worker.api_host, cfg.worker.api_port, cfg.worker.api_token)
    logging.getLogger("jdg").info(
        "API on %s:%d, state %s", cfg.worker.api_host, cfg.worker.api_port, cfg.paths.state_db)
    try:
        worker.run_forever()
    except KeyboardInterrupt:
        worker.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
