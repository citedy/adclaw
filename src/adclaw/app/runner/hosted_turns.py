"""Save accepted Host AI turns before streaming and replay completed responses."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import time_ns

from agentscope_runtime.engine.schemas.agent_schemas import (
    Message,
    MessageType,
    TextContent,
)

from ...constant import WORKING_DIR
from ...hosted.commit import commit_workspace
from ...hosted.workspace import WorkspaceUnavailable, hosted_workspace


class TurnConflict(ValueError):
    """The same request identifier was reused, or its outcome is uncertain."""


def _journal_directory(session_id: str, user_id: str) -> Path:
    key = json.dumps([session_id, user_id], separators=(",", ":")).encode()
    return WORKING_DIR / ".hosted-turns" / hashlib.sha256(key).hexdigest()


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", dir=WORKING_DIR.parent, encoding="utf-8", delete=False) as temp:
        temporary = Path(temp.name)
        try:
            json.dump(data, temp, ensure_ascii=False)
            temp.flush()
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


@dataclass
class HostedTurn:
    path: Path
    entry: dict
    replay: bool

    @property
    def answer(self) -> str | None:
        return self.entry["answer"]

    async def complete(self, answer: str) -> None:
        changed = {**self.entry, "answer": answer}
        try:
            await asyncio.to_thread(_write, self.path, changed)
        except OSError as error:
            raise WorkspaceUnavailable("Could not save hosted chat answer") from error
        await commit_workspace()
        self.entry = changed


_turn_lock = asyncio.Lock()


async def begin_turn(
    request_id: str, session_id: str, user_id: str, text: str,
) -> HostedTurn | None:
    if hosted_workspace() is None:
        return None
    if not all(isinstance(value, str) and value and len(value) <= 512 for value in (request_id, session_id, user_id)):
        raise TurnConflict("A request, session and user identifier are required")

    key = hashlib.sha256(request_id.encode()).hexdigest()
    path = _journal_directory(session_id, user_id) / (key + ".json")
    replay = None
    async with _turn_lock:
        try:
            if path.exists():
                entry = await asyncio.to_thread(_read, path)
                if entry["input"] != text:
                    raise TurnConflict("This chat request identifier is already in use")
                if entry["answer"] is None:
                    raise TurnConflict("This message was already accepted. Refresh the chat to check its status.")
                replay = HostedTurn(path=path, entry=entry, replay=True)
            else:
                entry = {"created_at": time_ns(), "input": text, "answer": None}
                await asyncio.to_thread(_write, path, entry)
        except (OSError, ValueError, KeyError) as error:
            if isinstance(error, TurnConflict):
                raise
            raise WorkspaceUnavailable("Could not save hosted chat message") from error
    await commit_workspace()
    return replay if replay is not None else HostedTurn(path=path, entry=entry, replay=False)


def _history_message(role: str, text: str) -> Message:
    message = Message(type=MessageType.MESSAGE, role=role)
    message.content = [TextContent(index=0, msg_id=message.id, text=text).completed()]
    return message.completed()


def hosted_history(session_id: str, user_id: str) -> list[Message]:
    directory = _journal_directory(session_id, user_id)
    records = sorted((_read(path) for path in directory.glob("*.json")), key=lambda item: item["created_at"])
    messages = []
    for entry in records:
        messages.append(_history_message("user", entry["input"]))
        if entry["answer"] is not None:
            messages.append(_history_message("assistant", entry["answer"]))
    return messages


def hosted_history_pairs(
    session_id: str, user_id: str, exclude_request_id: str | None = None,
) -> list[dict[str, str]]:
    """Completed earlier turns as plain chat messages, oldest first."""
    directory = _journal_directory(session_id, user_id)
    skip = hashlib.sha256(exclude_request_id.encode()).hexdigest() + ".json" if exclude_request_id else None
    records = sorted(
        (_read(path) for path in directory.glob("*.json") if path.name != skip),
        key=lambda item: item["created_at"],
    )
    messages = []
    for entry in records:
        if entry["answer"] is None:
            continue
        messages.append({"role": "user", "content": entry["input"]})
        messages.append({"role": "assistant", "content": entry["answer"]})
    return messages
