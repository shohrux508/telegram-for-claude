"""`telegram-mcp serve-http`: the worker core talks to (docs/worker-api.md)."""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from typing import Any

from mcp.server.transport_security import TransportSecuritySettings
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import PlainTextResponse, Response

from telegram_mcp.config import Settings
from telegram_mcp.hosted.admin import AdminApi
from telegram_mcp.hosted.auth import WorkerAuthMiddleware, WorkerConfigError, check_worker_key
from telegram_mcp.hosted.logins import LoginRegistry
from telegram_mcp.hosted.scope import ScopedAccountManager
from telegram_mcp.hosted.session_store import SessionStoreError, open_store
from telegram_mcp.server import build_server


def transport_security(hosts: list[str]) -> TransportSecuritySettings:
    """Host and Origin checks for /mcp, from TELEGRAM_MCP_HTTP_ALLOWED_HOSTS."""
    allowed_hosts = [pattern for host in hosts for pattern in (host, f"{host}:*")]
    allowed_origins = [
        f"{scheme}://{pattern}" for scheme in ("https", "http") for pattern in allowed_hosts
    ]
    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=allowed_hosts,
        allowed_origins=allowed_origins,
    )


async def _healthz(_: Request) -> Response:
    return PlainTextResponse("ok")


def build_http_app(settings: Settings) -> Starlette:
    """The worker app: MCP on /mcp, `GET /healthz`, all behind core's key.

    The MCP server's lifespan (closing the Telethon clients) is the app's lifespan,
    entered once at startup and left once at shutdown; every request reuses it.
    """
    key = settings.worker_key.get_secret_value()
    check_worker_key(key)
    # T-08: no message archive on the server until the owner decides otherwise.
    settings = settings.model_copy(update={"archive_mode": "off"})
    try:
        store = open_store(settings)
    except SessionStoreError as exc:
        raise WorkerConfigError(str(exc)) from exc
    manager = ScopedAccountManager(settings, store)
    server = build_server(settings, background_sync=False, manager=manager)

    server.custom_route("/healthz", methods=["GET"])(_healthz)
    logins = LoginRegistry(manager)
    for route in AdminApi(manager, logins).routes():
        server.custom_route(route.path, methods=sorted(route.methods or ()))(route.endpoint)

    app = server.streamable_http_app(
        streamable_http_path="/mcp",
        # A fresh MCP session per request: the accounts in scope come with each
        # request, and nothing is left over between people.
        stateless_http=True,
        json_response=True,
        transport_security=transport_security(settings.http_allowed_hosts),
        host=settings.http_host,
    )
    app.add_middleware(WorkerAuthMiddleware, key=key)
    app.state.logins = logins
    app.router.lifespan_context = _with_logins(app.router.lifespan_context, logins)
    return app


def _with_logins(
    inner: Callable[[Any], AbstractAsyncContextManager[Any]], logins: LoginRegistry
) -> Callable[[Any], AbstractAsyncContextManager[Any]]:
    """The SDK's lifespan plus the login sweeper; logins close before the accounts do."""

    @asynccontextmanager
    async def lifespan(app: Any) -> AsyncIterator[Any]:
        async with inner(app) as state:
            sweeper = asyncio.create_task(logins.run_sweeper())
            try:
                yield state
            finally:
                sweeper.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await sweeper
                await logins.close()

    return lifespan


def run_worker(settings: Settings) -> None:
    import uvicorn

    app = build_http_app(settings)
    uvicorn.run(
        app,
        host=settings.http_host,
        port=settings.http_port,
        log_level=settings.log_level.lower(),
        # The proxy in front (Caddy) adds nothing the worker needs.
        proxy_headers=False,
        server_header=False,
    )
