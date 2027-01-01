"""Durable workspace inventory and offline hydration for hosted containers."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from functools import lru_cache
import hashlib
from itertools import islice
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
from tempfile import TemporaryDirectory
from threading import RLock
from time import monotonic, time_ns
from typing import TypedDict
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request

from .transport import storage_opener
from ..constant import SECRET_DIR, WORKING_DIR

CHUNK_BYTES = 4 * 1024 * 1024
MANIFEST_BYTES = 8 * 1024 * 1024
REQUEST_SECONDS = 8
PARALLEL_FILES = 8
SQLITE_HEADER = b"SQLite format 3\x00"
DIGEST = re.compile(r"[0-9a-f]{64}")
HEAD_ETAG = re.compile(r'"[0-9a-f]{32}"')
STORAGE_URL_ENV = "ADCLAW_WORKSPACE_STORAGE_URL"
STORAGE_TOKEN_ENV = "ADCLAW_WORKSPACE_STORAGE_TOKEN"


class WorkspaceUnavailable(RuntimeError):
    """The durable workspace could not confirm a read or write."""


class WorkspaceFenced(WorkspaceUnavailable):
    """Another container owns the workspace."""


class WorkspaceFile(TypedDict):
    path: str
    bytes: int
    chunks: list[str]
    executable: bool


def _path_parts(path: str) -> tuple[str, ...]:
    parts = tuple(path.split("/"))
    if (
        len(parts) < 2
        or parts[0] not in {"working", "secret"}
        or any(part in {"", ".", ".."} for part in parts)
        or any(ord(char) < 32 or ord(char) == 127 or char == "\\" for char in path)
        or len(path.encode("utf-8")) > 4096
    ):
        raise WorkspaceUnavailable("Invalid durable workspace path")
    return parts


def _fingerprint(info: os.stat_result) -> tuple[int, ...]:
    return info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns, info.st_mode


def _sqlite_snapshot(source: Path, destination: Path) -> None:
    deadline = monotonic() + REQUEST_SECONDS

    def progress(_status, _remaining, _total):
        if monotonic() >= deadline:
            raise WorkspaceUnavailable("SQLite snapshot exceeded its deadline")

    try:
        with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True, timeout=1)) as reader:
            with closing(sqlite3.connect(destination, timeout=1)) as writer:
                reader.backup(writer, pages=128, progress=progress, sleep=0.05)
    except sqlite3.Error as error:
        raise WorkspaceUnavailable("Could not snapshot workspace SQLite") from error


def _walk_error(error: OSError) -> None:
    raise error


class Workspace:
    """Serialize checkpoints on the live container and use R2 CAS across containers."""

    def __init__(self, url: str, token: str, working: Path, secret: Path) -> None:
        parsed = urlsplit(url)
        is_local = parsed.hostname in {"127.0.0.1", "::1"}
        if (
            not parsed.hostname or parsed.username or parsed.password or parsed.query
            or parsed.fragment or any(ord(char) <= 32 for char in url)
            or not (parsed.scheme == "https" or (is_local and parsed.scheme == "http"))
            or not DIGEST.fullmatch(token)
        ):
            raise WorkspaceUnavailable("Invalid hosted workspace storage settings")
        if working == secret or working in secret.parents or secret in working.parents:
            raise WorkspaceUnavailable("Hosted workspace roots must be independent")
        self._url = url.rstrip("/")
        self._token = token
        self._roots = {"working": working, "secret": secret}
        self._opener = storage_opener()
        self._lock = RLock()
        self._etag: str | None = None
        self._confirmed: list[WorkspaceFile] | None = None
        self._known_chunks: set[str] = set()
        self._cache: dict[str, tuple[tuple[int, ...], WorkspaceFile]] = {}

    def _request(
        self, resource: str, limit: int, data: bytes | None = None, etag: str | None = None,
    ) -> tuple[bytes, str]:
        writing = data is not None
        headers = {
            "Authorization": f"Bearer {self._token}",
            "User-Agent": "AdClaw-Workspace/1.0",
        }
        if writing:
            headers["X-AdClaw-Write-Deadline-Ms"] = str(
                time_ns() // 1_000_000 + REQUEST_SECONDS * 1000
            )
        if etag:
            headers["If-Match"] = etag
        request = Request(self._url + "/" + resource, data=data, headers=headers, method="PUT" if writing else "GET")
        try:
            with self._opener.open(request, timeout=REQUEST_SECONDS) as response:
                if response.status != (204 if writing else 200):
                    raise WorkspaceUnavailable("Unexpected durable workspace response")
                contents = response.read(limit + 1)
                if len(contents) > limit:
                    raise WorkspaceUnavailable("Durable workspace response exceeds its limit")
                return contents, response.headers.get("ETag", "")
        except HTTPError as error:
            if error.code in {409, 412}:
                raise WorkspaceFenced("The workspace generation changed") from None
            raise WorkspaceUnavailable(f"Workspace storage returned HTTP {error.code}") from None
        except (OSError, URLError) as error:
            raise WorkspaceUnavailable("Workspace storage is unavailable") from error

    def _remember(self, files: list[WorkspaceFile] | None, etag: str) -> None:
        if not HEAD_ETAG.fullmatch(etag):
            raise WorkspaceUnavailable("Invalid durable workspace revision")
        self._etag = etag
        self._confirmed = files
        self._known_chunks = {chunk for file in files or () for chunk in file["chunks"]}

    def _read_head(self) -> tuple[list[WorkspaceFile] | None, str]:
        content, etag = self._request("head", MANIFEST_BYTES)
        try:
            head = json.loads(content)
            files = head["files"]
            if files is not None and not isinstance(files, list):
                raise ValueError("invalid inventory")
        except (ValueError, TypeError, KeyError, UnicodeError) as error:
            raise WorkspaceUnavailable("Invalid durable workspace manifest") from error
        return files, etag

    def _store_file(self, path: Path, name: str) -> WorkspaceFile | None:
        for _attempt in range(3):
            try:
                fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            except FileNotFoundError:
                return None
            with os.fdopen(fd, "rb") as stream:
                info = os.fstat(stream.fileno())
                if not stat.S_ISREG(info.st_mode):
                    raise WorkspaceUnavailable("Unsupported workspace file type")
                fingerprint = _fingerprint(info)
                is_sqlite = stream.read(len(SQLITE_HEADER)) == SQLITE_HEADER
                if is_sqlite:
                    wal = path.with_name(path.name + "-wal")
                    if wal.exists():
                        fingerprint += _fingerprint(wal.stat(follow_symlinks=False))
                cached = self._cache.get(name)
                if cached and cached[0] == fingerprint:
                    return cached[1]
                if is_sqlite:
                    # A live SQLite database and its WAL are one logical file.
                    with TemporaryDirectory(prefix="adclaw-sqlite-") as temporary:
                        snapshot = Path(temporary) / "sqlite"
                        _sqlite_snapshot(path, snapshot)
                        with snapshot.open("rb") as database:
                            file = self._store_contents(database, name, bool(info.st_mode & stat.S_IXUSR))
                else:
                    stream.seek(0)
                    file = self._store_contents(stream, name, bool(info.st_mode & stat.S_IXUSR))
                    if _fingerprint(os.fstat(stream.fileno())) != fingerprint:
                        continue
                if _fingerprint(path.stat(follow_symlinks=False)) != _fingerprint(info):
                    continue
                self._cache[name] = (fingerprint, file)
                return file
        raise WorkspaceUnavailable("A workspace file changed during its checkpoint")

    def _store_contents(self, stream, name: str, executable: bool) -> WorkspaceFile:
        file: WorkspaceFile = {"path": name, "bytes": 0, "chunks": [], "executable": executable}
        while contents := stream.read(CHUNK_BYTES):
            digest = hashlib.sha256(contents).hexdigest()
            if digest not in self._known_chunks:
                self._request("blobs/" + digest, 0, contents)
                self._known_chunks.add(digest)
            file["chunks"].append(digest)
            file["bytes"] += len(contents)
        return file

    def _inventory(self) -> list[WorkspaceFile]:
        files: list[WorkspaceFile] = []
        paths = self._inventory_paths()
        with ThreadPoolExecutor(max_workers=PARALLEL_FILES) as uploads:
            while batch := list(islice(paths, PARALLEL_FILES * 2)):
                files.extend(file for file in uploads.map(lambda entry: self._store_file(*entry), batch) if file is not None)
        return sorted(files, key=lambda file: file["path"])

    def _inventory_paths(self):
        for name, root in self._roots.items():
            if not root.is_dir() or root.is_symlink():
                raise WorkspaceUnavailable("Workspace data directory is missing")
            for directory, subdirectories, filenames in os.walk(root, onerror=_walk_error):
                parent = Path(directory)
                for subdirectory in subdirectories:
                    if (parent / subdirectory).is_symlink():
                        raise WorkspaceUnavailable("Unsupported workspace directory link")
                for filename in filenames:
                    path = parent / filename
                    if self._sqlite_sidecar(path):
                        continue
                    key = name + "/" + path.relative_to(root).as_posix()
                    _path_parts(key)
                    yield path, key

    @staticmethod
    def _sqlite_sidecar(path: Path) -> bool:
        for suffix in ("-wal", "-shm", "-journal"):
            if path.name.endswith(suffix):
                source = path.with_name(path.name.removesuffix(suffix))
                if source.is_file() and not source.is_symlink():
                    with source.open("rb") as stream:
                        return stream.read(len(SQLITE_HEADER)) == SQLITE_HEADER
        return False

    def checkpoint(self, *, seed: bool = False) -> None:
        """Publish a complete revision. Failed writes never acknowledge local data."""
        with self._lock:
            if self._etag is None:
                self._remember(*self._read_head())
            if self._confirmed is None and not seed:
                raise WorkspaceUnavailable("Workspace migration is incomplete")
            if self._confirmed is not None and seed:
                raise WorkspaceUnavailable("Workspace was already migrated")
            if not (self._roots["working"] / "config.json").is_file():
                raise WorkspaceUnavailable("Workspace configuration is missing")
            try:
                files = self._inventory()
            except OSError as error:
                raise WorkspaceUnavailable("Could not read workspace files") from error
            if self._confirmed == files:
                return
            data = json.dumps(files, ensure_ascii=False, separators=(",", ":")).encode()
            if len(data) > MANIFEST_BYTES:
                raise WorkspaceUnavailable("Workspace inventory is too large")
            try:
                _, revision = self._request("head", 0, data, self._etag)
            except WorkspaceFenced:
                raise
            except WorkspaceUnavailable:
                # A successful CAS can lose its HTTP response. A readback of
                # the exact attempted inventory is the only safe confirmation.
                confirmed, revision = self._read_head()
                if confirmed != files:
                    raise WorkspaceUnavailable("Workspace checkpoint was not confirmed") from None
            self._remember(files, revision)
            self._cache = {file["path"]: self._cache[file["path"]] for file in files}

    def _restore_file(self, roots: dict[str, Path], file: WorkspaceFile) -> None:
        parts = _path_parts(file["path"])
        target = roots[parts[0]].joinpath(*parts[1:])
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        size = file["bytes"]
        if type(size) is not int or size < 0 or type(file["executable"]) is not bool:
            raise WorkspaceUnavailable("Invalid durable workspace file")
        if not isinstance(file["chunks"], list) or len(file["chunks"]) != (size + CHUNK_BYTES - 1) // CHUNK_BYTES:
            raise WorkspaceUnavailable("Invalid durable workspace chunk inventory")
        with target.open("xb") as stream:
            for digest in file["chunks"]:
                if not isinstance(digest, str) or not DIGEST.fullmatch(digest):
                    raise WorkspaceUnavailable("Invalid durable workspace chunk identifier")
                chunk, _ = self._request("blobs/" + digest, CHUNK_BYTES)
                if len(chunk) != min(size, CHUNK_BYTES) or hashlib.sha256(chunk).hexdigest() != digest:
                    raise WorkspaceUnavailable("Durable workspace chunk integrity check failed")
                stream.write(chunk)
                size -= len(chunk)
        target.chmod(0o700 if file["executable"] and parts[0] == "working" else 0o600)

    def hydrate(self) -> None:
        """Restore a verified revision while all writers are stopped."""
        with self._lock:
            files, etag = self._read_head()
            if files is None or not HEAD_ETAG.fullmatch(etag):
                raise WorkspaceUnavailable("Workspace migration is incomplete")
            working, secret = self._roots.values()
            if working.parent != secret.parent:
                raise WorkspaceUnavailable("Hosted workspace roots need a common parent for restoration")
            with TemporaryDirectory(dir=working.parent, prefix=".adclaw-restore-") as staging:
                stage = Path(staging)
                roots = {name: stage / name for name in self._roots}
                for path in roots.values():
                    path.mkdir(mode=0o700)
                try:
                    with ThreadPoolExecutor(max_workers=PARALLEL_FILES) as downloads:
                        for _ in downloads.map(lambda file: self._restore_file(roots, file), files):
                            pass
                except (OSError, TypeError, KeyError, AttributeError) as error:
                    raise WorkspaceUnavailable("Invalid durable workspace revision") from error
                if self._read_head()[1] != etag:
                    raise WorkspaceFenced("The workspace changed while restoring")
                self._install(stage, roots)
            self._remember(files, etag)
            self._cache.clear()

    def _install(self, stage: Path, roots: dict[str, Path]) -> None:
        # Keep the root directories. OverlayFS can reject moving a directory
        # shipped in the container's read-only image layer with EXDEV.
        moves: list[tuple[Path, Path]] = []
        for root in self._roots.values():
            if root.is_symlink():
                raise WorkspaceUnavailable("Unexpected workspace root link")
            root.mkdir(mode=0o700, exist_ok=True)

        try:
            for name, root in self._roots.items():
                previous = stage / (name + "-previous")
                previous.mkdir(mode=0o700)
                for source in list(root.iterdir()):
                    target = previous / source.name
                    source.rename(target)
                    moves.append((source, target))
                for source in list(roots[name].iterdir()):
                    target = root / source.name
                    source.rename(target)
                    moves.append((source, target))
        except OSError:
            for source, target in reversed(moves):
                target.rename(source)
            raise


@lru_cache(maxsize=1)
def hosted_workspace() -> Workspace | None:
    url = os.environ.get(STORAGE_URL_ENV)
    token = os.environ.get(STORAGE_TOKEN_ENV)
    if not url and not token:
        return None
    if not url or not token:
        raise WorkspaceUnavailable("Incomplete hosted workspace settings")
    return Workspace(url, token, WORKING_DIR, SECRET_DIR)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["seed", "hydrate", "checkpoint"])
    args = parser.parse_args()
    workspace = hosted_workspace()
    if workspace is None:
        parser.error("hosted workspace storage is not configured")
    if args.action == "hydrate":
        workspace.hydrate()
    else:
        workspace.checkpoint(seed=args.action == "seed")


if __name__ == "__main__":
    main()
