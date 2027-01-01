"""Supervise the hosted web process independently of its event loop."""

from __future__ import annotations

import argparse
import logging
import os
import signal
import subprocess
from threading import Event
from time import monotonic
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener

from ..hosted.workspace import hosted_workspace, WorkspaceFenced, WorkspaceUnavailable


logger = logging.getLogger(__name__)


def _healthy(port: int) -> bool:
    try:
        with build_opener(ProxyHandler({})).open(
            f"http://127.0.0.1:{port}/api/version", timeout=2
        ) as response:
            return response.status == 200
    except (URLError, OSError):
        return False


def _stop(process: subprocess.Popen) -> None:
    try:
        os.killpg(process.pid, signal.SIGTERM)
        process.wait(timeout=5)
    except ProcessLookupError:
        pass
    except subprocess.TimeoutExpired:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    process.wait(timeout=5)


def supervise(port: int, stopped: Event) -> int:
    """Restart the web server after crashes or consecutive failed probes."""
    delay = 1
    workspace = hosted_workspace()
    while not stopped.is_set():
        if workspace is not None:
            try:
                workspace.hydrate()
            except WorkspaceFenced:
                logger.warning("The hosted workspace container was replaced")
                return 1
            except (OSError, WorkspaceUnavailable):
                logger.warning("Could not restore the hosted workspace")
                stopped.wait(delay)
                delay = min(delay * 2, 60)
                continue
        process = subprocess.Popen(
            ["adclaw", "app", "--host", "0.0.0.0", "--port", str(port)],
            start_new_session=True,
        )
        logger.info("Hosted web process started pid=%d", process.pid)
        startup_deadline = monotonic() + 90
        ready_since = None
        failures = 0

        try:
            while process.poll() is None and not stopped.is_set():
                if _healthy(port):
                    if ready_since is None:
                        ready_since = monotonic()
                    elif monotonic() - ready_since >= 60:
                        delay = 1
                    failures = 0
                elif ready_since is not None:
                    failures += 1
                    if failures >= 3:
                        logger.warning("Hosted web process failed health checks")
                        break
                elif monotonic() >= startup_deadline:
                    logger.warning("Hosted web process did not become ready")
                    break
                stopped.wait(5 if ready_since is not None else 1)
        finally:
            _stop(process)

        if not stopped.is_set():
            logger.warning("Restarting hosted web process in %d seconds", delay)
            stopped.wait(delay)
            delay = min(delay * 2, 60)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8088)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("port must be between 1 and 65535")
    stopped = Event()

    def stop(_signum, _frame):
        stopped.set()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    try:
        return supervise(args.port, stopped)
    except subprocess.TimeoutExpired:
        logger.error("Unable to terminate hosted web process")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
