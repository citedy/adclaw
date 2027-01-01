"""Acknowledge hosted mutations only after the durable workspace confirms them."""
from __future__ import annotations

import asyncio
import threading

from .workspace import hosted_workspace, WorkspaceUnavailable

_checkpoint_failed = threading.Event()
# Two quick retries absorb a transient storage error before the workspace is
# marked unhealthy (None marks the last attempt).
COMMIT_RETRY_DELAYS = (0.5, 1.5, None)


def workspace_ready() -> bool:
    return not _checkpoint_failed.is_set()


async def commit_workspace() -> None:
    from .workspace import WorkspaceFenced

    workspace = hosted_workspace()
    if workspace is None:
        return
    if _checkpoint_failed.is_set():
        raise WorkspaceUnavailable("Workspace is recovering its last confirmed revision")
    for delay in COMMIT_RETRY_DELAYS:
        try:
            await asyncio.to_thread(workspace.checkpoint)
            return
        except WorkspaceFenced:
            _checkpoint_failed.set()
            raise
        except WorkspaceUnavailable:
            if delay is None:
                _checkpoint_failed.set()
                raise
            await asyncio.sleep(delay)


async def checkpoint_periodically(interval: float = 30.0) -> None:
    """Persist background writes (cron, channels, memory, tools) between requests.

    A failed periodic checkpoint is retried next round and never poisons the
    app: nothing in it was acknowledged. A fenced workspace (the container was
    replaced) does poison it, so the supervisor stops serving stale data.
    """
    from .workspace import WorkspaceFenced

    while True:
        await asyncio.sleep(interval)
        workspace = hosted_workspace()
        if workspace is None or _checkpoint_failed.is_set():
            continue
        try:
            await asyncio.to_thread(workspace.checkpoint)
        except WorkspaceFenced:
            _checkpoint_failed.set()
        except WorkspaceUnavailable:
            continue


class HostedWorkspaceCommitMiddleware:
    """Defer the response for writes whose work completes in the handler."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if (
            scope["type"] != "http"
            or not scope["path"].startswith("/api/")
            or hosted_workspace() is None
        ):
            await self.app(scope, receive, send)
            return

        async def unavailable():
            body = b'{"detail":"Workspace storage unavailable. Try again after the workspace recovers."}'
            await send({
                "type": "http.response.start",
                "status": 503,
                "headers": [(b"content-type", b"application/json"), (b"cache-control", b"no-store")],
            })
            await send({"type": "http.response.body", "body": body})

        if not workspace_ready():
            await unavailable()
            return

        if scope["method"] in {"GET", "HEAD", "OPTIONS"} or scope["path"] == "/api/agent/process":
            await self.app(scope, receive, send)
            return

        rejected = False

        async def commit_before_response(message):
            nonlocal rejected
            if message["type"] == "http.response.start" and 200 <= message["status"] < 300:
                try:
                    await commit_workspace()
                except WorkspaceUnavailable:
                    rejected = True
                    await unavailable()
            if not rejected:
                await send(message)

        await self.app(scope, receive, commit_before_response)
