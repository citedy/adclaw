"""Authoritative config storage for hosted workspaces."""

from __future__ import annotations

import os
import re
from functools import lru_cache
from pathlib import Path
from time import time_ns
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request

from ..hosted.transport import storage_opener

_MAX_CONFIG_BYTES = 1024 * 1024
_REQUEST_TIMEOUT_SECONDS = 3
_ETAG = re.compile(r'"[0-9a-f]{32}"')


class ConfigStorageError(RuntimeError):
    """The hosted store did not acknowledge the requested operation."""


class ConfigStorageUnavailable(ConfigStorageError):
    """The durable store is temporarily unavailable."""


class ConfigStorageConflict(ConfigStorageError):
    """The configuration changed after this caller read it."""


class ConfigStorage:
    def __init__(self, url: str, token: str):
        parsed = urlsplit(url)
        is_loopback = parsed.hostname in {"127.0.0.1", "::1"}
        if (
            not parsed.hostname
            or any(ord(character) <= 32 for character in url)
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
            or not (
                parsed.scheme == "https"
                or (is_loopback and parsed.scheme == "http")
            )
            or not re.fullmatch(r"[0-9a-f]{64}", token)
        ):
            raise ConfigStorageError("Invalid hosted config storage settings")
        self._url = url
        self._token = token
        self._last_confirmed: tuple[bytes, str] | None = None

    def _request(
        self, method: str, data: bytes | None = None, **headers: str
    ) -> tuple[bytes, str]:
        request = Request(
            self._url,
            method=method,
            data=data,
            headers={"Authorization": f"Bearer {self._token}", **headers},
        )
        try:
            with storage_opener().open(
                request, timeout=_REQUEST_TIMEOUT_SECONDS
            ) as response:
                expected_status = 200 if method == "GET" else 204
                etag = response.headers.get("ETag", "")
                if response.status != expected_status or not _ETAG.fullmatch(
                    etag
                ):
                    raise ConfigStorageError("Invalid config storage response")
                content = response.read(_MAX_CONFIG_BYTES + 1)
        except HTTPError as error:
            if error.code == 412:
                raise ConfigStorageConflict(
                    "The configuration changed. Reload it and try again."
                ) from None
            if error.code >= 500 or error.code == 429:
                raise ConfigStorageUnavailable(
                    "Config storage is unavailable"
                ) from None
            raise ConfigStorageError(
                f"Config storage returned HTTP {error.code}"
            ) from None
        except (URLError, OSError) as error:
            raise ConfigStorageUnavailable(
                "Config storage is unavailable"
            ) from error
        if len(content) > _MAX_CONFIG_BYTES:
            raise ConfigStorageError("Stored configuration is too large")
        return content, etag

    def read(self) -> tuple[bytes, str]:
        try:
            confirmed = self._request("GET")
        except ConfigStorageUnavailable:
            if self._last_confirmed is None:
                raise
            return self._last_confirmed
        self._last_confirmed = confirmed
        return confirmed

    def write(self, content: bytes, revision: str | None) -> str:
        if len(content) > _MAX_CONFIG_BYTES:
            raise ConfigStorageError("Configuration is too large")
        condition = (
            {"If-Match": revision} if revision else {"If-None-Match": "*"}
        )
        deadline = time_ns() // 1_000_000 + _REQUEST_TIMEOUT_SECONDS * 1000
        _, etag = self._request(
            "PUT",
            content,
            **condition,
            **{
                "Content-Type": "application/json",
                "X-AdClaw-Write-Deadline-Ms": str(deadline),
            },
        )
        self._last_confirmed = (content, etag)
        return etag


@lru_cache(maxsize=1)
def _config_storage(url: str, token: str) -> ConfigStorage:
    return ConfigStorage(url, token)


def hosted_config_storage(config_path: Path, default_path: Path):
    """Use hosted storage only for this installation's canonical config."""
    if config_path != default_path:
        return None
    url = os.environ.get("ADCLAW_CONFIG_STORAGE_URL")
    token = os.environ.get("ADCLAW_CONFIG_STORAGE_TOKEN")
    if not url and not token:
        return None
    if not url or not token:
        raise ConfigStorageError("Incomplete hosted config storage settings")
    return _config_storage(url, token)
