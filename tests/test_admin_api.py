"""/admin: core logs accounts in by phone and code, lists and removes them (T-16)."""

from __future__ import annotations

import asyncio
import base64
import logging
from collections.abc import AsyncIterator
from typing import Any

import httpx2
import pytest
import structlog
from fakes import FakeLoginClient
from pydantic import SecretStr
from starlette.applications import Starlette
from telethon.sessions import StringSession

from telegram_mcp.config import Settings
from telegram_mcp.hosted.app import build_http_app
from telegram_mcp.hosted.logins import LoginRegistry, mask_phone
from telegram_mcp.hosted.scope import ScopedAccountManager
from telegram_mcp.hosted.session_store import open_store
from telegram_mcp.log import redact_secrets

KEY = "k" * 40
PHONE = "+998 90 123 45 67"
DIGITS = "998901234567"
AUTH = {"Authorization": f"Bearer {KEY}"}


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def worker_settings(settings: Settings) -> Settings:
    return settings.model_copy(
        update={
            "worker_key": SecretStr(KEY),
            "session_key": SecretStr(base64.b64encode(bytes(32)).decode()),
        }
    )


@pytest.fixture
def clients(monkeypatch: pytest.MonkeyPatch) -> dict[str, FakeLoginClient]:
    """Every client the worker makes is a fake; an account named `secure` has 2FA."""
    made: dict[str, FakeLoginClient] = {}

    def build(self: ScopedAccountManager, name: str) -> FakeLoginClient:
        client = FakeLoginClient(needs_password=name == "secure")
        client.authorized = self.has_session(name)
        made[name] = client
        return client

    monkeypatch.setattr(ScopedAccountManager, "build_client", build)
    return made


@pytest.fixture
async def app(worker_settings: Settings, clients: dict[str, Any]) -> AsyncIterator[Starlette]:
    app = build_http_app(worker_settings)
    # The lifespan holds an anyio task group: enter and leave it in one task of its own.
    ready, stop = asyncio.Event(), asyncio.Event()

    async def serve() -> None:
        async with app.router.lifespan_context(app):
            ready.set()
            await stop.wait()

    task = asyncio.create_task(serve())
    await ready.wait()
    yield app
    stop.set()
    await task


@pytest.fixture
def clock(app: Starlette) -> Clock:
    clock = Clock()
    registry: LoginRegistry = app.state.logins
    registry.clock = clock
    return clock


@pytest.fixture
async def http(app: Starlette) -> AsyncIterator[httpx2.AsyncClient]:
    transport = httpx2.ASGITransport(app=app)
    async with httpx2.AsyncClient(
        transport=transport, base_url="http://127.0.0.1", headers=AUTH
    ) as client:
        yield client


async def _start(http: httpx2.AsyncClient, name: str = "mama") -> str:
    response = await http.post("/admin/logins", json={"name": name, "phone": PHONE})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "code_sent"
    assert len(body["login_id"]) >= 40
    return str(body["login_id"])


ACCOUNT = {
    "name": "mama",
    "user_id": 1000,
    "first_name": "Mama",
    "username": "mama",
    "phone_masked": "+998 ** *** 45 67",
}


async def test_code_logs_in_and_the_account_is_saved(
    http: httpx2.AsyncClient, worker_settings: Settings, clients: dict[str, FakeLoginClient]
) -> None:
    login_id = await _start(http)
    response = await http.post(f"/admin/logins/{login_id}/code", json={"code": "12345"})
    assert response.status_code == 200
    assert response.json() == {"status": "done", "account": ACCOUNT}
    assert open_store(worker_settings).names() == ["mama"]
    assert clients["mama"].connected  # handed over to the account manager, not dropped
    listed = await http.get("/admin/accounts")
    assert listed.json() == [ACCOUNT]
    again = await http.post(f"/admin/logins/{login_id}/code", json={"code": "12345"})
    assert again.status_code == 404 and again.json() == {"error": "unknown_login"}


async def test_code_then_password(http: httpx2.AsyncClient, worker_settings: Settings) -> None:
    login_id = await _start(http, "secure")
    code = await http.post(f"/admin/logins/{login_id}/code", json={"code": "12345"})
    assert code.json() == {"status": "password_needed", "hint": "cat's name"}
    wrong = await http.post(f"/admin/logins/{login_id}/password", json={"password": "nope"})
    assert wrong.status_code == 400 and wrong.json() == {"error": "password_invalid"}
    right = await http.post(
        f"/admin/logins/{login_id}/password", json={"password": FakeLoginClient.PASSWORD}
    )
    assert right.json()["status"] == "done"
    assert right.json()["account"]["name"] == "secure"
    assert open_store(worker_settings).names() == ["secure"]


async def test_wrong_code_can_be_retried(http: httpx2.AsyncClient) -> None:
    login_id = await _start(http)
    wrong = await http.post(f"/admin/logins/{login_id}/code", json={"code": "99999"})
    assert wrong.status_code == 400 and wrong.json() == {"error": "code_invalid"}
    right = await http.post(f"/admin/logins/{login_id}/code", json={"code": "12345"})
    assert right.json()["status"] == "done"


async def test_expired_code_ends_the_login(http: httpx2.AsyncClient) -> None:
    login_id = await _start(http)
    expired = await http.post(f"/admin/logins/{login_id}/code", json={"code": "00000"})
    assert expired.status_code == 400 and expired.json() == {"error": "code_expired"}
    after = await http.post(f"/admin/logins/{login_id}/code", json={"code": "12345"})
    assert after.status_code == 404


async def test_login_expires_after_ten_minutes(
    http: httpx2.AsyncClient, app: Starlette, clock: Clock, clients: dict[str, FakeLoginClient]
) -> None:
    login_id = await _start(http)
    clock.now += 601
    response = await http.post(f"/admin/logins/{login_id}/code", json={"code": "12345"})
    assert response.status_code == 400 and response.json() == {"error": "login_expired"}

    other = await _start(http, "papa")
    clock.now += 601
    await app.state.logins.sweep()
    assert len(app.state.logins) == 0
    assert not clients["papa"].connected
    swept = await http.post(f"/admin/logins/{other}/code", json={"code": "12345"})
    assert swept.json() == {"error": "login_expired"}


async def test_taken_name_is_409(http: httpx2.AsyncClient, worker_settings: Settings) -> None:
    open_store(worker_settings).save("mama", StringSession())
    response = await http.post("/admin/logins", json={"name": "mama", "phone": PHONE})
    assert response.status_code == 409 and response.json() == {"error": "name_taken"}


async def test_starting_again_replaces_the_pending_login(
    http: httpx2.AsyncClient, app: Starlette
) -> None:
    first = await _start(http)
    second = await _start(http)
    assert len(app.state.logins) == 1
    stale = await http.post(f"/admin/logins/{first}/code", json={"code": "12345"})
    assert stale.status_code == 404
    fresh = await http.post(f"/admin/logins/{second}/code", json={"code": "12345"})
    assert fresh.json()["status"] == "done"


async def test_flood_wait_is_429_with_retry_after(
    http: httpx2.AsyncClient, monkeypatch: pytest.MonkeyPatch, app: Starlette
) -> None:
    app.state.logins._new_client = lambda name: FakeLoginClient(flood_on_send=120)
    response = await http.post("/admin/logins", json={"name": "mama", "phone": PHONE})
    assert response.status_code == 429
    assert response.json() == {"error": "flood_wait", "retry_after": 120}


@pytest.mark.parametrize(
    ("body", "status", "error"),
    [
        ({"name": "mama", "phone": "+7 999 000 00 00"}, 400, "phone_invalid"),
        ({"name": "mama", "phone": "not a phone"}, 400, "phone_invalid"),
        ({"name": "Mama", "phone": PHONE}, 400, "name_invalid"),
        ({"name": "x" * 33, "phone": PHONE}, 400, "name_invalid"),
        ({"name": "mama"}, 400, "bad_request"),
    ],
)
async def test_bad_login_requests(
    http: httpx2.AsyncClient, body: dict[str, str], status: int, error: str
) -> None:
    response = await http.post("/admin/logins", json=body)
    assert response.status_code == status
    assert response.json() == {"error": error}


async def test_cancel_login(
    http: httpx2.AsyncClient, clients: dict[str, FakeLoginClient], worker_settings: Settings
) -> None:
    login_id = await _start(http)
    response = await http.delete(f"/admin/logins/{login_id}")
    assert response.status_code == 204
    assert not clients["mama"].connected
    assert (await http.delete(f"/admin/logins/{login_id}")).json() == {"error": "unknown_login"}
    assert open_store(worker_settings).names() == []


async def test_delete_account_logs_out_and_erases_the_file(
    http: httpx2.AsyncClient, worker_settings: Settings, clients: dict[str, FakeLoginClient]
) -> None:
    store = open_store(worker_settings)
    store.save("papa", StringSession())
    response = await http.delete("/admin/accounts/papa")
    assert response.status_code == 204
    assert clients["papa"].logged_out
    assert store.names() == []
    missing = await http.delete("/admin/accounts/papa")
    assert missing.status_code == 404 and missing.json() == {"error": "unknown_account"}


async def test_deleted_account_disappears_from_mcp(
    http: httpx2.AsyncClient, worker_settings: Settings
) -> None:
    login_id = await _start(http)
    await http.post(f"/admin/logins/{login_id}/code", json={"code": "12345"})
    assert [a["name"] for a in (await http.get("/admin/accounts")).json()] == ["mama"]
    await http.delete("/admin/accounts/mama")
    assert (await http.get("/admin/accounts")).json() == []


async def test_admin_ignores_x_tg_accounts(
    http: httpx2.AsyncClient, worker_settings: Settings
) -> None:
    open_store(worker_settings).save("papa", StringSession())
    response = await http.get("/admin/accounts", headers={"X-TG-Accounts": "mama"})
    assert [a["name"] for a in response.json()] == ["papa"]


@pytest.mark.parametrize("auth", [{}, {"Authorization": "Bearer wrong"}])
async def test_admin_without_key_is_404(app: Starlette, auth: dict[str, str]) -> None:
    transport = httpx2.ASGITransport(app=app)
    async with httpx2.AsyncClient(
        transport=transport, base_url="http://127.0.0.1", headers=auth
    ) as http:
        for response in (
            await http.get("/admin/accounts"),
            await http.post("/admin/logins", json={"name": "mama", "phone": PHONE}),
            await http.delete("/admin/accounts/mama"),
        ):
            assert response.status_code == 404
            assert response.content == b""


async def test_no_phone_code_or_password_in_logs(
    http: httpx2.AsyncClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    with structlog.testing.capture_logs() as events:
        login_id = await _start(http, "secure")
        await http.post(f"/admin/logins/{login_id}/code", json={"code": "99999"})
        await http.post(f"/admin/logins/{login_id}/code", json={"code": FakeLoginClient.CODE})
        await http.post(f"/admin/logins/{login_id}/password", json={"password": "wrong-pass"})
        await http.post(
            f"/admin/logins/{login_id}/password", json={"password": FakeLoginClient.PASSWORD}
        )
    logged = repr(events) + caplog.text
    assert events, "the login flow should leave a trace"
    assert any(e.get("login_id") == login_id for e in events)
    for secret in (DIGITS, "123 45 67", FakeLoginClient.CODE, "99999", "wrong-pass", "cloud-pass"):
        assert secret not in logged, secret


def test_redaction_processor_strips_secret_fields() -> None:
    event = {"event": "x", "phone": "+998901234567", "code": "12345", "password": "p", "ok": 1}
    assert redact_secrets(None, "info", event) == {
        "event": "x",
        "phone": "[redacted]",
        "code": "[redacted]",
        "password": "[redacted]",
        "ok": 1,
    }
    masked = {"event": "x", "phone": "+998 ** *** 45 67"}
    assert redact_secrets(None, "info", masked)["phone"] == "+998 ** *** 45 67"


@pytest.mark.parametrize(
    ("phone", "masked"),
    [
        ("+998901234567", "+998 ** *** 45 67"),
        ("998901234567", "+998 ** *** 45 67"),
        ("79990001122", "+79 ** *** 11 22"),
        ("901234567", "*** 45 67"),
        (None, "****"),
    ],
)
def test_phone_mask(phone: str | None, masked: str) -> None:
    assert mask_phone(phone) == masked
