# -*- coding: utf-8 -*-
from __future__ import annotations

import json
import os
from typing import Any
from urllib.parse import urlsplit

import click
import httpx


DEFAULT_BASE_URL = "http://127.0.0.1:8088"


def client(base_url: str) -> httpx.Client:
    """Create HTTP client with /api prefix added to all requests."""
    # Ensure base_url ends with /api
    base = base_url.rstrip("/")
    if not base.endswith("/api"):
        base = f"{base}/api"
    from ..app.access import access_headers
    from ..config.utils import read_last_api

    # Never send this computer's password to another one.
    here = {"127.0.0.1", "localhost", "::1", "0.0.0.0", (read_last_api() or ("",))[0]}
    remote = os.environ.get("ADCLAW_REMOTE_PASSWORD")
    if urlsplit(base).hostname in here:
        headers = access_headers()
    elif remote:
        headers = {"Authorization": f"Bearer {remote}".encode()}
    else:
        headers = {}
    return httpx.Client(base_url=base, timeout=30.0, headers=headers)


def print_json(data: Any) -> None:
    click.echo(json.dumps(data, ensure_ascii=False, indent=2))
