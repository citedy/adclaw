# -*- coding: utf-8 -*-
"""Nobody uses a self-hosted AdClaw without its password."""
import importlib
import stat
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi import FastAPI, WebSocket
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from adclaw.app import access

HTML = {"accept": "text/html,*/*"}


@pytest.fixture(autouse=True)
def _secret_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(access, "SECRET_DIR", tmp_path / "secret")
    for name in (access.PASSWORD_ENV, access.DISABLE_ENV, access.HOSTED_ENV):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(access.asyncio, "sleep", _no_wait)


async def _no_wait(_seconds):
    return None


@pytest.fixture
def client():
    app = FastAPI()
    calls = []

    @app.get("/")
    def console():
        return {"page": "console"}

    @app.api_route("/api/mcp", methods=["GET", "POST", "OPTIONS"])
    def mcp():
        calls.append("mcp")
        return {"clients": ["secret"]}

    @app.get("/api/diagnostics/health")
    def health():
        return {"status": "healthy", "subsystems": {"llm": "detail"}}

    @app.websocket("/ws")
    async def socket(ws: WebSocket):
        await ws.accept()
        await ws.send_text("open")

    app.add_middleware(access.AccessMiddleware)
    with TestClient(app, follow_redirects=False) as test_client:
        test_client.calls = calls
        yield test_client


def test_first_start_creates_one_private_password(tmp_path):
    password = access.access_password()
    assert len(password) >= 20
    assert access.access_password() == password
    saved = tmp_path / "secret" / "password"
    assert saved.read_text() == password
    assert stat.S_IMODE(saved.stat().st_mode) == 0o600


def test_processes_starting_together_share_one_password():
    with ThreadPoolExecutor(16) as pool:
        found = set(pool.map(lambda _: access.access_password(), range(64)))
    assert len(found) == 1
    assert [item.name for item in access.SECRET_DIR.iterdir()] == ["password"]


def test_disk_without_hard_links(monkeypatch):
    def refuse(*_args):
        raise PermissionError("no hard links here")

    monkeypatch.setattr(access.os, "link", refuse)
    assert access.access_password() == access.access_password()


@pytest.mark.parametrize("content", ["", "\n"])
def test_an_empty_file_is_replaced(content):
    access.SECRET_DIR.mkdir(parents=True)
    (access.SECRET_DIR / "password").write_text(content)
    assert len(access.access_password()) >= 20


def test_a_full_disk_never_opens_the_door(client, monkeypatch):
    real = access.secrets.token_urlsafe
    monkeypatch.setattr(access.secrets, "token_urlsafe", lambda _n: "")
    with pytest.raises(RuntimeError):
        access.access_password()
    for headers in ({}, {"authorization": "Bearer "}, {"cookie": "adclaw_access="}):
        with pytest.raises(RuntimeError):
            client.get("/api/mcp", headers=headers)
    assert client.calls == []
    monkeypatch.setattr(access.secrets, "token_urlsafe", real)
    assert len(access.access_password()) >= 20, "it recovers by itself"


def test_password_with_other_letters(client, monkeypatch):
    monkeypatch.setenv(access.PASSWORD_ENV, "длинный пароль")
    assert client.get("/api/mcp", headers=access.access_headers()).status_code == 200
    response = client.post("/api/auth/login", data={"password": "длинный пароль"})
    assert response.status_code == 303
    again = client.post("/api/auth/login", data={"password": "длинный пароль"})
    assert again.status_code == 303, "a second sign-in tab"


def test_own_password_and_too_short_one(monkeypatch):
    monkeypatch.setenv(access.PASSWORD_ENV, "a long enough password")
    assert access.access_password() == "a long enough password"
    monkeypatch.setenv(access.PASSWORD_ENV, "short")
    assert access.access_password() not in ("short", "a long enough password")


@pytest.mark.parametrize(
    "request_",
    [
        {"method": "GET", "url": "/api/mcp"},
        {"method": "POST", "url": "/api/mcp", "json": {"command": "id"}},
        {"method": "OPTIONS", "url": "/api/mcp"},
        {"method": "GET", "url": "/api/mcp", "headers": {"authorization": "Bearer wrong"}},
        {"method": "GET", "url": "/api/mcp", "headers": {"authorization": "Bearer "}},
        {"method": "GET", "url": "/api/mcp", "headers": {"cookie": "adclaw_access=wrong"}},
        {"method": "GET", "url": "/api/mcp", "headers": {"cookie": b"adclaw_access=\xff"}},
        {"method": "GET", "url": "//api/mcp"},
        {"method": "GET", "url": "/api/auth/login"},
        {"method": "GET", "url": "/"},
    ],
)
def test_strangers_get_nothing(client, request_):
    response = client.request(**request_)
    assert response.status_code == 401
    assert "secret" not in response.text
    assert client.calls == []


def test_stranger_sees_how_to_find_the_password_but_not_the_password(client):
    response = client.get("/chat", headers=HTML)
    assert response.status_code == 401
    assert "docker exec adclaw adclaw password" in response.text
    assert access.access_password() not in response.text


def test_health_check_says_only_that_it_runs(client):
    assert client.get("/api/diagnostics/health").json() == {"status": "ok"}
    assert client.get("/api/health").json() == {"status": "ok"}
    full = client.get("/api/diagnostics/health", headers=access.access_headers())
    assert full.json()["status"] == "healthy"


def test_sign_in(client):
    wrong = client.post("/api/auth/login", data={"password": "wrong"})
    assert wrong.status_code == 401
    assert "set-cookie" not in wrong.headers

    response = client.post("/api/auth/login", data={"password": access.access_password()})
    assert (response.status_code, response.headers["location"]) == (303, "/")
    cookie = response.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=strict" in cookie and "Secure" not in cookie
    assert access.access_password() not in cookie
    assert client.get("/api/mcp").json() == {"clients": ["secret"]}
    with client.websocket_connect("/ws") as ws:
        assert ws.receive_text() == "open"


def test_cookie_is_secure_behind_https(client):
    response = client.post(
        "/api/auth/login",
        data={"password": access.access_password()},
        headers={"x-forwarded-proto": "https"},
    )
    assert "Secure" in response.headers["set-cookie"]


def test_changed_password_ends_old_sign_ins(client, monkeypatch):
    client.post("/api/auth/login", data={"password": access.access_password()})
    assert client.get("/api/mcp").status_code == 200
    monkeypatch.setenv(access.PASSWORD_ENV, "another long password")
    assert client.get("/api/mcp").status_code == 401


@pytest.mark.parametrize("by_form", [True, False])
def test_guessing_an_own_password_is_limited(client, monkeypatch, by_form):
    monkeypatch.setenv(access.PASSWORD_ENV, "a long enough password")

    def attempt(password):
        if by_form:
            return client.post("/api/auth/login", data={"password": password}).status_code
        return client.get("/api/mcp", headers={"authorization": f"Bearer {password}"}).status_code

    client.post("/api/auth/login", data={"password": "a long enough password"})
    cookies = dict(client.cookies)
    client.cookies.clear()
    assert {attempt("wrong") for _ in range(access.MAX_FAILURES_PER_MINUTE)} == {401}
    assert attempt("wrong") == attempt("a long enough password") == 429
    client.cookies.update(cookies)
    assert client.get("/api/mcp").status_code == 200, "a signed-in owner keeps working"
    client.cookies.clear()
    later = access.time.monotonic() + 61
    monkeypatch.setattr(access.time, "monotonic", lambda: later)
    assert attempt("a long enough password") in (200, 303)


def test_strangers_cannot_lock_the_owner_out(monkeypatch):
    monkeypatch.setenv(access.PASSWORD_ENV, "a long enough password")
    gate = access.AccessMiddleware(None)
    stranger, owner = {"client": ("203.0.113.9", 1)}, {"client": ("198.51.100.4", 1)}
    for _ in range(access.MAX_FAILURES_PER_MINUTE):
        assert gate._check(stranger, "wrong", "a long enough password") is False
    assert gate._check(stranger, "a long enough password", "a long enough password") is None
    assert gate._check(owner, "a long enough password", "a long enough password") is True


def test_nobody_can_lock_out_a_generated_password(client):
    for _ in range(access.MAX_FAILURES_PER_MINUTE + 5):
        client.get("/api/mcp", headers={"authorization": "Bearer wrong"})
    assert client.get("/api/mcp", headers=access.access_headers()).status_code == 200


def test_websocket_needs_the_password(client):
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws"):
            pass


def test_api_accepts_the_password_as_a_token(client):
    assert client.get("/api/mcp", headers=access.access_headers()).status_code == 200


@pytest.mark.parametrize(
    ("name", "value"),
    [(access.HOSTED_ENV, "https://host.example"), (access.DISABLE_ENV, "off")],
)
def test_access_checked_in_front_of_adclaw(client, monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    assert client.get("/api/mcp").status_code == 200
    assert access.access_headers() == {}


def test_the_real_app_is_behind_the_password():
    app = importlib.import_module("adclaw.app._app").app
    names = [item.cls.__name__ for item in app.user_middleware]
    assert "AccessMiddleware" in names
    client = TestClient(app)
    for path in ("/", "/api/version", "/api/mcp", "/api/workspace/download", "/docs", "/assets/x.js"):
        assert client.get(path).status_code == 401, path


def test_cli_keeps_the_password_on_this_computer(monkeypatch):
    from adclaw.cli.http import client as cli_client

    assert "authorization" in cli_client("http://127.0.0.1:8088").headers
    assert "authorization" not in cli_client("http://example.com:8088").headers
    monkeypatch.setattr("adclaw.config.utils.read_last_api", lambda: ("192.168.1.5", 8088))
    assert "authorization" in cli_client("http://192.168.1.5:8088").headers
    monkeypatch.setenv("ADCLAW_REMOTE_PASSWORD", "theirs")
    assert cli_client("http://example.com:8088").headers["authorization"] == "Bearer theirs"


def test_an_old_self_setup_skill_learns_the_password(tmp_path, monkeypatch):
    from adclaw.cli import app_cmd

    skill = tmp_path / "self-setup" / "SKILL.md"
    monkeypatch.setattr(app_cmd, "ACTIVE_SKILLS_DIR", tmp_path)
    app_cmd._let_self_setup_sign_in()
    skill.parent.mkdir()
    other = "curl -s https://example.com/api/\ncurl -s http://localhost.example.com:80/api/\n"
    skill.write_text(
        "my note\ncurl -s http://localhost:8088/api/models\n"
        "curl -s -X PUT http://localhost:8088/api/models/active\n" + other
    )
    for _ in range(2):
        app_cmd._let_self_setup_sign_in()
    assert skill.read_text() == (
        "my note\ncurl -s -H \"Authorization: Bearer $(adclaw password)\" "
        "http://localhost:8088/api/models\n"
        "curl -s -H \"Authorization: Bearer $(adclaw password)\" "
        "-X PUT http://localhost:8088/api/models/active\n" + other
    )
