# -*- coding: utf-8 -*-
"""Password for the web console and the whole API of a self-hosted AdClaw."""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
import os
import secrets
import time
from collections import deque
from pathlib import Path
from http.cookies import CookieError, SimpleCookie
from urllib.parse import parse_qs

from starlette.datastructures import Headers
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse

from ..constant import SECRET_DIR

logger = logging.getLogger(__name__)

PASSWORD_ENV = "ADCLAW_PASSWORD"
DISABLE_ENV = "ADCLAW_AUTH"
HOSTED_ENV = "ADCLAW_WORKSPACE_STORAGE_URL"
MIN_PASSWORD_LENGTH = 12
MAX_FAILURES_PER_MINUTE = 20
LONG_PASSWORD_LENGTH = 24
LOGIN_PATH = "/api/auth/login"
HEALTH_PATHS = {"/api/health", "/api/diagnostics/health"}
_COOKIE = "adclaw_access"
_COOKIE_SECONDS = 30 * 24 * 3600
_MAX_FORM_BYTES = 4096
_MAX_ADDRESSES = 10_000
_TOO_MANY = "Too many wrong passwords. Try again in a minute."


def access_password() -> str | None:
    """Return the password, creating it on first use.

    None means that something in front of AdClaw checks access: AdClaw Host, or an
    owner who set ADCLAW_AUTH=off behind their own sign-in.
    """
    if os.environ.get(HOSTED_ENV) or os.environ.get(DISABLE_ENV) == "off":
        return None
    chosen = os.environ.get(PASSWORD_ENV, "").strip()
    if len(chosen) >= MIN_PASSWORD_LENGTH:
        return chosen
    path = SECRET_DIR / "password"
    saved = path.read_text(encoding="utf-8").strip() if path.exists() else ""
    if not saved:
        _create_password(path)
        saved = path.read_text(encoding="utf-8").strip()
    if len(saved) < MIN_PASSWORD_LENGTH:
        # An empty or cut file would be a password anyone can guess.
        raise RuntimeError(f"{path} holds no usable password. Free disk space and delete it.")
    return saved


def _create_password(path: Path) -> None:
    """Write aside, then link into place.

    Of two starting processes one wins, and the other reads a complete file.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    draft = path.with_name(f".password-{secrets.token_hex(4)}")
    try:
        with os.fdopen(os.open(draft, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as file:
            file.write(secrets.token_urlsafe(18))
        if path.exists() and not path.read_text(encoding="utf-8").strip():
            path.unlink()
        try:
            os.link(draft, path)
        except FileExistsError:
            pass
        except OSError:
            # A disk without hard links.
            os.replace(draft, path)
    finally:
        draft.unlink(missing_ok=True)


def report_access() -> None:
    """Say once, at the start, what the owner may not expect."""
    if access_password() is None:
        logger.warning("The console and the API do not ask for a password here.")
    elif 0 < len(os.environ.get(PASSWORD_ENV, "").strip()) < MIN_PASSWORD_LENGTH:
        logger.error(
            "%s is shorter than %d characters and is ignored. "
            "Run `adclaw password` to see the one in use.",
            PASSWORD_ENV,
            MIN_PASSWORD_LENGTH,
        )


def access_headers() -> dict[str, bytes]:
    """Authorization header for AdClaw's own calls to its API."""
    password = access_password()
    return {"Authorization": f"Bearer {password}".encode()} if password else {}


def _session(password: str) -> str:
    return hmac.new(password.encode(), b"adclaw-console", hashlib.sha256).hexdigest()


def _same(given: str, expected: str) -> bool:
    return hmac.compare_digest(given.encode(), expected.encode())


def _bearer(headers: Headers) -> str | None:
    scheme, _, token = headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer":
        return None
    # Header bytes arrive as latin-1; a password may have other letters.
    return token.strip().encode("latin-1").decode("utf-8", "replace")


def _signed_in(headers: Headers, password: str) -> bool:
    try:
        cookie = SimpleCookie(headers.get("cookie", "")).get(_COOKIE)
    except CookieError:
        return False
    return cookie is not None and _same(cookie.value, _session(password))


_LOGIN_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Sign in to AdClaw</title>
<style>
:root{{color-scheme:light dark}}
body{{font:16px/1.5 system-ui,sans-serif;max-width:30rem;margin:12vh auto;padding:0 1.25rem}}
label{{display:block;font-weight:600;margin-bottom:.35rem}}
input,button{{font:inherit;width:100%;box-sizing:border-box;padding:.65rem .8rem;border-radius:.5rem;border:1px solid #8886}}
button{{margin-top:.75rem;border:0;background:#171717;color:#fff;font-weight:600;cursor:pointer}}
pre{{overflow-x:auto;padding:.6rem .8rem;border-radius:.5rem;background:#8882;font-size:.875rem}}
.error{{color:#c62828;font-weight:600}}
@media (prefers-color-scheme:dark){{button{{background:#f5f5f5;color:#171717}}.error{{color:#ff8a80}}}}
</style></head><body>
<h1>Sign in to AdClaw</h1>
{error}
<form method="post" action="{action}">
<label for="password">Password</label>
<input id="password" name="password" type="password" autocomplete="current-password" autofocus required>
<button>Sign in</button>
</form>
<h2>Where is the password?</h2>
<p>AdClaw created it on this computer or server. To see it, run:</p>
<p>Docker</p><pre>docker exec adclaw adclaw password</pre>
<p>Installed with pip</p><pre>adclaw password</pre>
<p>Railway, Render and similar: look for “AdClaw password” in the service log, or set
your own in the <code>ADCLAW_PASSWORD</code> variable.</p>
</body></html>"""


def _login_page(error: str = "", status: int = 401) -> HTMLResponse:
    notice = f'<p class="error" role="alert">{error}</p>' if error else ""
    return HTMLResponse(
        _LOGIN_PAGE.format(error=notice, action=LOGIN_PATH),
        status_code=status,
        headers={"Cache-Control": "no-store", "X-Frame-Options": "DENY"},
    )


class AccessMiddleware:
    """Let nothing but the sign-in page and a bare health check through."""

    def __init__(self, app):
        self.app = app
        self._failures: dict[str, deque[float]] = {}

    def _check(self, scope, given: str, password: str) -> bool | None:
        """Compare a password. None: too many wrong ones from this address.

        Only a short password can be guessed. A long one is not limited, so nobody
        can lock its owner out. The address is the connection's own: a header with
        an address could be made up.
        """
        now = time.monotonic()
        address = (scope.get("client") or ("",))[0]
        failures = self._failures.get(address)
        if (
            len(password) < LONG_PASSWORD_LENGTH
            and failures is not None
            and len(failures) == MAX_FAILURES_PER_MINUTE
            and now - failures[0] < 60
        ):
            return None
        if _same(given, password):
            return True
        if failures is None:
            if len(self._failures) >= _MAX_ADDRESSES:
                self._failures.pop(next(iter(self._failures)))
            failures = self._failures[address] = deque(maxlen=MAX_FAILURES_PER_MINUTE)
        failures.append(now)
        return False

    async def __call__(self, scope, receive, send):
        password = access_password() if scope["type"] in ("http", "websocket") else None
        if password is None:
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        if scope["type"] == "http" and scope["path"] == LOGIN_PATH and scope["method"] == "POST":
            response = await self._sign_in(Request(scope, receive), password)
            await response(scope, receive, send)
            return
        token = _bearer(headers)
        checked = False if token is None else self._check(scope, token, password)
        if checked or _signed_in(headers, password):
            await self.app(scope, receive, send)
            return
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        request = Request(scope, receive)
        if checked is None:
            response = JSONResponse({"detail": _TOO_MANY}, 429, {"Retry-After": "60"})
        else:
            if token is not None:
                await asyncio.sleep(1)
            response = self._refuse(request)
        await response(scope, receive, send)

    @staticmethod
    def _refuse(request: Request):
        path = request.url.path
        if path in HEALTH_PATHS and request.method in ("GET", "HEAD"):
            return JSONResponse({"status": "ok"})
        if request.method == "GET" and "text/html" in request.headers.get("accept", ""):
            return _login_page()
        return JSONResponse(
            {"detail": "Sign in, or send the password as a Bearer token"},
            status_code=401,
            headers={"WWW-Authenticate": "Bearer"},
        )

    async def _sign_in(self, request: Request, password: str):
        body = b""
        async for chunk in request.stream():
            body += chunk
            if len(body) > _MAX_FORM_BYTES:
                return _login_page("That is not the password.")
        given = parse_qs(body.decode("utf-8", "replace")).get("password", [""])[0]
        checked = self._check(request.scope, given.strip(), password)
        if checked is None:
            return _login_page(_TOO_MANY, status=429)
        if not checked:
            await asyncio.sleep(1)
            return _login_page("That is not the password.")
        response = RedirectResponse("/", status_code=303)
        response.set_cookie(
            _COOKIE,
            _session(password),
            max_age=_COOKIE_SECONDS,
            httponly=True,
            samesite="strict",
            secure=request.headers.get("x-forwarded-proto", request.url.scheme) == "https",
        )
        return response
