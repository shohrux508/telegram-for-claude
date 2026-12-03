"""The worker's front door: core's key, and the accounts core allows for this request."""

from __future__ import annotations

import hmac

import structlog
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Receive, Scope, Send

from telegram_mcp.hosted.scope import accounts_scope, parse_accounts_header

MIN_KEY_LENGTH = 32
PUBLIC_PATHS = frozenset({"/healthz"})


class WorkerConfigError(ValueError):
    """The worker cannot start with this configuration; the message says why."""


def check_worker_key(key: str) -> None:
    if not key:
        raise WorkerConfigError(
            "TELEGRAM_MCP_WORKER_KEY is not set. The worker never runs without a key: "
            "generate one (openssl rand -hex 32) and give the same value to core as TG_WORKER_KEY."
        )
    if len(key) < MIN_KEY_LENGTH:
        raise WorkerConfigError(
            f"TELEGRAM_MCP_WORKER_KEY is too short: use at least {MIN_KEY_LENGTH} characters "
            "(openssl rand -hex 32)."
        )


async def _not_found(send: Send) -> None:
    await send(
        {"type": "http.response.start", "status": 404, "headers": [(b"content-length", b"0")]}
    )
    await send({"type": "http.response.body", "body": b""})


class WorkerAuthMiddleware:
    """Everything but `GET /healthz` needs `Authorization: Bearer <worker key>`.

    A missing or wrong key gets an empty 404, so a scanner cannot tell a worker is
    there. A good request runs with the accounts from `X-TG-Accounts` in scope;
    `X-TG-Person` only goes into the logs.
    """

    def __init__(self, app: ASGIApp, key: str) -> None:
        check_worker_key(key)
        self._app = app
        self._expected = f"Bearer {key}".encode()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self._app(scope, receive, send)
            return
        if scope["type"] == "http" and scope["method"] == "GET" and scope["path"] in PUBLIC_PATHS:
            await self._app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        given = headers.get("authorization", "").encode("latin-1")
        if not hmac.compare_digest(given, self._expected) or scope["type"] != "http":
            await _not_found(send)
            return
        accounts = parse_accounts_header(headers.get("x-tg-accounts"))
        person = headers.get("x-tg-person", "")
        with (
            accounts_scope(accounts),
            structlog.contextvars.bound_contextvars(person=person if person.isdigit() else None),
        ):
            await self._app(scope, receive, send)
