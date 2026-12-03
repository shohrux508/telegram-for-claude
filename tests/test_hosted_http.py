"""The worker over HTTP: core's key, accounts from X-TG-Accounts, Host checks. No network."""

from __future__ import annotations

import base64
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx2
import pytest
from fakes import FakeTelegram
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.types import CallToolResult, TextContent
from pydantic import SecretStr
from starlette.applications import Starlette
from telethon.sessions import StringSession

from telegram_mcp import cli
from telegram_mcp.config import Settings
from telegram_mcp.hosted.app import build_http_app
from telegram_mcp.hosted.auth import WorkerConfigError
from telegram_mcp.hosted.scope import ScopedAccountManager
from telegram_mcp.hosted.session_store import open_store

KEY = "k" * 40
SESSION_KEY = base64.b64encode(bytes(range(32))).decode()
BASE = "http://127.0.0.1:8080"


@pytest.fixture
def worker_settings(settings: Settings) -> Settings:
    worker = settings.model_copy(
        update={"worker_key": SecretStr(KEY), "session_key": SecretStr(SESSION_KEY)}
    )
    store = open_store(worker)
    for name in ("a", "b"):
        store.save(name, StringSession())
    return worker


@pytest.fixture(autouse=True)
def _fake_telegram(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Every account connects to an in-memory Telegram; records who was connected."""
    connected: list[str] = []

    async def connect(self: ScopedAccountManager, name: str) -> Any:
        connected.append(name)
        return FakeTelegram({})

    monkeypatch.setattr(ScopedAccountManager, "_connect", connect)
    return connected


@asynccontextmanager
async def running(app: Starlette) -> AsyncIterator[None]:
    async with app.router.lifespan_context(app):
        yield


def http(app: Starlette, headers: dict[str, str] | None = None) -> httpx2.AsyncClient:
    return httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=app), base_url=BASE, headers=headers or {}
    )


def mcp_client(app: Starlette, accounts: str | None = "a,b", **extra: str) -> Client:
    headers = {"Authorization": f"Bearer {KEY}", **extra}
    if accounts is not None:
        headers["X-TG-Accounts"] = accounts
    return Client(streamable_http_client(f"{BASE}/mcp", http_client=http(app, headers)))


def _text(result: CallToolResult) -> str:
    (block,) = result.content
    assert isinstance(block, TextContent)
    return block.text


async def test_healthz_needs_no_key(worker_settings: Settings) -> None:
    app = build_http_app(worker_settings)
    async with running(app), http(app) as client:
        response = await client.get("/healthz")
    assert response.status_code == 200
    assert response.text == "ok"


@pytest.mark.parametrize("auth", [None, "Bearer wrong", f"Bearer {KEY}x", KEY])
async def test_mcp_without_the_right_key_is_an_empty_404(
    worker_settings: Settings, auth: str | None
) -> None:
    app = build_http_app(worker_settings)
    headers = {"Authorization": auth} if auth else {}
    async with running(app), http(app, headers) as client:
        mcp = await client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "ping"})
        healthz_post = await client.post("/healthz")
        other = await client.get("/admin/accounts")
    for response in (mcp, healthz_post, other):
        assert response.status_code == 404
        assert response.content == b""


async def test_core_lists_tools_and_reads_with_the_key(
    worker_settings: Settings, _fake_telegram: list[str]
) -> None:
    app = build_http_app(worker_settings)
    async with running(app), mcp_client(app, accounts="a") as client:
        names = {tool.name for tool in (await client.list_tools()).tools}
        result = await client.call_tool("list_accounts", {})
    assert {"list_accounts", "get_messages", "send_message", "save_draft"} <= names
    assert not result.is_error
    assert _text(result).splitlines()[0] == "a: 1000 | user | Me"
    assert _fake_telegram == ["a"]


async def test_a_person_sees_only_the_accounts_core_allows(
    worker_settings: Settings, _fake_telegram: list[str]
) -> None:
    app = build_http_app(worker_settings)
    async with running(app), mcp_client(app, accounts="a") as client:
        listing = _text(await client.call_tool("list_accounts", {}))
        foreign = await client.call_tool("get_messages", {"chat": "me", "account": "b"})
        missing = await client.call_tool("get_messages", {"chat": "me", "account": "zzz"})
    assert "a: " in listing and "b: " not in listing
    assert "Used when `account` is omitted: a" in listing
    assert foreign.is_error and _text(foreign).endswith("unknown account: b")
    assert missing.is_error and _text(missing).endswith("unknown account: zzz")
    assert "b" not in _fake_telegram


async def test_no_header_means_no_accounts(
    worker_settings: Settings, _fake_telegram: list[str]
) -> None:
    app = build_http_app(worker_settings)
    async with running(app), mcp_client(app, accounts=None) as client:
        listing = _text(await client.call_tool("list_accounts", {}))
        implicit = await client.call_tool("get_messages", {"chat": "me"})
        explicit = await client.call_tool("get_messages", {"chat": "me", "account": "a"})
    assert listing.startswith("No accounts are logged in")
    assert implicit.is_error
    assert explicit.is_error and _text(explicit).endswith("unknown account: a")
    assert _fake_telegram == []


async def test_scope_does_not_leak_between_requests(worker_settings: Settings) -> None:
    app = build_http_app(worker_settings)
    async with running(app):
        async with mcp_client(app, accounts="b") as client:
            first = _text(await client.call_tool("list_accounts", {}))
        async with mcp_client(app, accounts="a", **{"X-TG-Person": "42"}) as client:
            second = _text(await client.call_tool("list_accounts", {}))
    assert first.startswith("b: ") and "a: " not in first
    assert second.startswith("a: ") and "b: " not in second


async def test_foreign_host_is_rejected(worker_settings: Settings) -> None:
    app = build_http_app(worker_settings)
    headers = {"Authorization": f"Bearer {KEY}", "Host": "evil.example", "X-TG-Accounts": "a"}
    async with running(app), http(app, headers) as client:
        response = await client.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
            headers={"Accept": "application/json, text/event-stream"},
        )
    assert response.status_code in (400, 421)


async def test_allowed_host_from_settings_is_accepted(worker_settings: Settings) -> None:
    settings = worker_settings.model_copy(update={"http_allowed_hosts": ["tgw.example.uz"]})
    app = build_http_app(settings)
    transport = httpx2.ASGITransport(app=app)
    headers = {"Authorization": f"Bearer {KEY}", "X-TG-Accounts": "a"}
    async with (
        running(app),
        httpx2.AsyncClient(
            transport=transport, base_url="https://tgw.example.uz", headers=headers
        ) as http_client,
        Client(
            streamable_http_client("https://tgw.example.uz/mcp", http_client=http_client)
        ) as client,
    ):
        assert not (await client.call_tool("list_accounts", {})).is_error


async def test_server_lifespan_runs_once_for_many_requests(
    worker_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    closes: list[int] = []

    async def close(self: ScopedAccountManager) -> None:
        closes.append(1)

    monkeypatch.setattr(ScopedAccountManager, "close", close)
    app = build_http_app(worker_settings)
    async with running(app):
        for _ in range(3):
            async with mcp_client(app) as client:
                await client.call_tool("list_accounts", {})
        assert closes == []
    assert closes == [1]


async def test_read_only_worker_keeps_drafts_only(worker_settings: Settings) -> None:
    app = build_http_app(worker_settings.model_copy(update={"read_only": True}))
    async with running(app), mcp_client(app) as client:
        names = {tool.name for tool in (await client.list_tools()).tools}
    assert "save_draft" in names
    assert "send_message" not in names


async def test_worker_never_has_an_archive(worker_settings: Settings) -> None:
    app = build_http_app(worker_settings.model_copy(update={"archive_mode": "local"}))
    async with running(app), mcp_client(app) as client:
        names = {tool.name for tool in (await client.list_tools()).tools}
    assert not any(name.startswith("history_") for name in names)


@pytest.mark.parametrize("key", ["", "short-key"])
def test_worker_refuses_to_start_without_a_long_key(worker_settings: Settings, key: str) -> None:
    with pytest.raises(WorkerConfigError, match="TELEGRAM_MCP_WORKER_KEY"):
        build_http_app(worker_settings.model_copy(update={"worker_key": SecretStr(key)}))


@pytest.mark.parametrize("key", ["", "not base64!", base64.b64encode(b"short").decode()])
def test_worker_refuses_to_start_without_a_session_key(worker_settings: Settings, key: str) -> None:
    with pytest.raises(WorkerConfigError, match="TELEGRAM_MCP_SESSION_KEY"):
        build_http_app(worker_settings.model_copy(update={"session_key": SecretStr(key)}))


def test_serve_http_command_exits_without_a_key(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli, "_load_settings", lambda: settings)
    monkeypatch.setattr(sys, "argv", ["telegram-mcp", "serve-http"])
    with pytest.raises(SystemExit) as exit_info:
        cli.main()
    assert "TELEGRAM_MCP_WORKER_KEY is not set" in str(exit_info.value.code)


def test_allowed_hosts_parse_like_hidden_chats(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TELEGRAM_MCP_HTTP_ALLOWED_HOSTS", "tgw.example.uz; 127.0.0.1 ,")
    parsed = Settings(_env_file=None)  # type: ignore[call-arg]
    assert parsed.http_allowed_hosts == ["tgw.example.uz", "127.0.0.1"]
    monkeypatch.delenv("TELEGRAM_MCP_HTTP_ALLOWED_HOSTS")
    assert Settings(_env_file=None).http_allowed_hosts == ["127.0.0.1", "localhost"]  # type: ignore[call-arg]
