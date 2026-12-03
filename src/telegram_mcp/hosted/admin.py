"""`/admin`: core adds and removes accounts (docs/worker-api.md «Служебный API»).

Behind the same worker key as /mcp (auth.py). Not scoped by X-TG-Accounts:
only core's own backend calls it, on the owner's behalf.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

import structlog
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from telegram_mcp.hosted.logins import LoginError, LoginRegistry, check_name, describe_account
from telegram_mcp.hosted.scope import ScopedAccountManager, accounts_scope

log = structlog.get_logger(__name__)


def _error(exc: LoginError) -> JSONResponse:
    body: dict[str, Any] = {"error": exc.code}
    if exc.retry_after is not None:
        body["retry_after"] = exc.retry_after
    return JSONResponse(body, status_code=exc.status)


async def _body(request: Request, *fields: str) -> dict[str, str]:
    try:
        data = json.loads(await request.body())
    except (ValueError, UnicodeDecodeError):
        data = None
    if not isinstance(data, dict) or not all(isinstance(data.get(f), str) for f in fields):
        raise LoginError(400, "bad_request")
    return {f: data[f] for f in fields}


class AdminApi:
    def __init__(self, manager: ScopedAccountManager, logins: LoginRegistry) -> None:
        self._manager = manager
        self._logins = logins

    def routes(self) -> list[Route]:
        return [
            Route("/admin/accounts", self.list_accounts, methods=["GET"]),
            Route("/admin/accounts/{name}", self.delete_account, methods=["DELETE"]),
            Route("/admin/logins", self.start_login, methods=["POST"]),
            Route("/admin/logins/{login_id}/code", self.submit_code, methods=["POST"]),
            Route("/admin/logins/{login_id}/password", self.submit_password, methods=["POST"]),
            Route("/admin/logins/{login_id}", self.cancel_login, methods=["DELETE"]),
        ]

    async def list_accounts(self, _: Request) -> Response:
        names = self._manager.all_accounts()
        accounts = await asyncio.gather(*(self._describe(name) for name in names))
        return JSONResponse(list(accounts))

    async def _describe(self, name: str) -> dict[str, Any]:
        try:
            with accounts_scope(frozenset({name})):
                client = await self._manager.get(name)
            return await describe_account(name, client)
        except Exception as exc:
            # A revoked or unreadable session still shows up, so core can offer to remove it.
            log.warning("admin.account_unavailable", account=name, error=type(exc).__name__)
            return {
                "name": name,
                "user_id": None,
                "first_name": None,
                "username": None,
                "phone_masked": None,
            }

    async def delete_account(self, request: Request) -> Response:
        name = request.path_params["name"]
        try:
            check_name(name)
        except LoginError:
            return _error(LoginError(404, "unknown_account"))
        if name not in self._manager.all_accounts():
            return _error(LoginError(404, "unknown_account"))
        await self._manager.remove(name)
        return Response(status_code=204)

    async def start_login(self, request: Request) -> Response:
        try:
            body = await _body(request, "name", "phone")
            login = await self._logins.start(body["name"], body["phone"])
        except LoginError as exc:
            return _error(exc)
        return JSONResponse({"login_id": login.login_id, "status": "code_sent"})

    async def submit_code(self, request: Request) -> Response:
        try:
            body = await _body(request, "code")
            result = await self._logins.submit_code(request.path_params["login_id"], body["code"])
        except LoginError as exc:
            return _error(exc)
        return JSONResponse(result)

    async def submit_password(self, request: Request) -> Response:
        try:
            body = await _body(request, "password")
            result = await self._logins.submit_password(
                request.path_params["login_id"], body["password"]
            )
        except LoginError as exc:
            return _error(exc)
        return JSONResponse(result)

    async def cancel_login(self, request: Request) -> Response:
        try:
            await self._logins.cancel(request.path_params["login_id"])
        except LoginError as exc:
            return _error(exc)
        return Response(status_code=204)
