"""Logins started from core's Mini App: phone → code → (2FA password) → saved session.

Everything lives in memory for 10 minutes (docs/worker-api.md): the client holds
an in-memory StringSession and nothing touches the disk until Telegram accepts
the login. The phone number, the code and the password are never logged, never
written anywhere and never put into an error message (T-16).
"""

from __future__ import annotations

import asyncio
import contextlib
import re
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

import structlog
from telethon import functions
from telethon.errors import (
    FloodWaitError,
    PasswordHashInvalidError,
    PhoneCodeEmptyError,
    PhoneCodeExpiredError,
    PhoneCodeInvalidError,
    PhoneNumberBannedError,
    PhoneNumberInvalidError,
    PhoneNumberUnoccupiedError,
    RPCError,
    SessionPasswordNeededError,
)

from telegram_mcp.accounts import AccountManager

log = structlog.get_logger(__name__)

LOGIN_TTL_S = 600.0
_SWEEP_EVERY_S = 30.0
# How long an expired login id still answers `login_expired` instead of `unknown_login`.
_TOMBSTONE_S = 3600.0
_NAME = re.compile(r"[a-z0-9_-]{1,32}")
_PHONE = re.compile(r"\+?\d{7,15}")


class LoginError(Exception):
    """A contract error: HTTP status, `error` code and, for flood waits, seconds to wait."""

    def __init__(self, status: int, code: str, retry_after: int | None = None) -> None:
        super().__init__(code)
        self.status = status
        self.code = code
        self.retry_after = retry_after


def mask_phone(phone: str | None) -> str:
    """`+998 ** *** 12 34`: enough to recognize your own number, useless to anyone else."""
    digits = re.sub(r"\D", "", phone or "")
    if len(digits) < 4:
        return "****"
    tail = f"{digits[-4:-2]} {digits[-2:]}"
    country = digits[:-9]
    return f"+{country} ** *** {tail}" if country else f"*** {tail}"


def normalize_phone(phone: str) -> str:
    compact = re.sub(r"[\s()\-.]", "", phone)
    if not _PHONE.fullmatch(compact):
        raise LoginError(400, "phone_invalid")
    return compact if compact.startswith("+") else f"+{compact}"


def check_name(name: str) -> str:
    if not _NAME.fullmatch(name):
        raise LoginError(400, "name_invalid")
    return name


async def describe_account(name: str, client: Any) -> dict[str, Any]:
    """The account object of the contract: `{name, user_id, first_name, username, phone_masked}`."""
    me = await client.get_me()
    return {
        "name": name,
        "user_id": me.id,
        "first_name": me.first_name,
        "username": me.username,
        "phone_masked": mask_phone(me.phone),
    }


@dataclass
class PendingLogin:
    login_id: str
    name: str
    phone: str = field(repr=False)
    client: Any = field(repr=False)
    phone_code_hash: str = field(repr=False)
    expires_at: float
    stage: Literal["code", "password"] = "code"
    hint: str = ""
    lock: asyncio.Lock = field(default_factory=asyncio.Lock, repr=False)


class LoginRegistry:
    def __init__(
        self,
        manager: AccountManager,
        *,
        new_client: Callable[[str], Any] | None = None,
        clock: Callable[[], float] = time.monotonic,
        ttl: float = LOGIN_TTL_S,
    ) -> None:
        self._manager = manager
        self._new_client = new_client or manager.build_client
        self.clock = clock  # replaceable, for tests
        self._ttl = ttl
        self._logins: dict[str, PendingLogin] = {}
        self._expired: dict[str, float] = {}

    # -- the four steps of the contract --

    async def start(self, name: str, phone: str) -> PendingLogin:
        check_name(name)
        number = normalize_phone(phone)
        if self._manager.has_session(name):
            raise LoginError(409, "name_taken")
        # One login per name: starting again (the person reopened the form) replaces the old one.
        for other in [p for p in self._logins.values() if p.name == name]:
            await self._drop(other)
        client = self._new_client(name)
        login_id = secrets.token_urlsafe(32)
        try:
            await client.connect()
            sent = await client.send_code_request(number)
        except BaseException as exc:
            await _disconnect(client)
            raise _translate(exc, login_id) from None
        login = PendingLogin(
            login_id=login_id,
            name=name,
            phone=number,
            client=client,
            phone_code_hash=sent.phone_code_hash,
            expires_at=self.clock() + self._ttl,
        )
        self._logins[login_id] = login
        log.info("admin.login_started", login_id=login_id, account=name, phone=mask_phone(number))
        return login

    async def submit_code(self, login_id: str, code: str) -> dict[str, Any]:
        login = await self._live(login_id)
        async with login.lock:
            if login.stage == "password":
                return {"status": "password_needed", "hint": login.hint}
            try:
                await login.client.sign_in(
                    phone=login.phone, code=code.strip(), phone_code_hash=login.phone_code_hash
                )
            except SessionPasswordNeededError:
                login.stage = "password"
                login.hint = await _password_hint(login.client)
                log.info("admin.login_password_needed", login_id=login_id)
                return {"status": "password_needed", "hint": login.hint}
            except BaseException as exc:
                error = _translate(exc, login_id)
                if error.code == "code_expired":
                    await self._drop(login)
                raise error from None
            return {"status": "done", "account": await self._finish(login)}

    async def submit_password(self, login_id: str, password: str) -> dict[str, Any]:
        login = await self._live(login_id)
        async with login.lock:
            if login.stage != "password":
                raise LoginError(400, "password_invalid")
            try:
                await login.client.sign_in(password=password)
            except BaseException as exc:
                raise _translate(exc, login_id) from None
            return {"status": "done", "account": await self._finish(login)}

    async def cancel(self, login_id: str) -> None:
        login = self._logins.get(login_id)
        if login is None:
            raise LoginError(404, "unknown_login")
        await self._drop(login)
        log.info("admin.login_cancelled", login_id=login_id)

    # -- housekeeping --

    async def sweep(self) -> None:
        now = self.clock()
        for login in [p for p in self._logins.values() if p.expires_at <= now]:
            await self._drop(login, expired=True)
        for login_id in [i for i, until in self._expired.items() if until <= now]:
            del self._expired[login_id]

    async def run_sweeper(self) -> None:
        while True:
            await asyncio.sleep(_SWEEP_EVERY_S)
            await self.sweep()

    async def close(self) -> None:
        for login in list(self._logins.values()):
            await self._drop(login)

    def __len__(self) -> int:
        return len(self._logins)

    async def _live(self, login_id: str) -> PendingLogin:
        login = self._logins.get(login_id)
        if login is not None and login.expires_at <= self.clock():
            # Expired between two sweeps.
            await self._drop(login, expired=True)
            raise LoginError(400, "login_expired")
        if login is None:
            if login_id in self._expired:
                raise LoginError(400, "login_expired")
            raise LoginError(404, "unknown_login")
        return login

    async def _finish(self, login: PendingLogin) -> dict[str, Any]:
        account = await describe_account(login.name, login.client)
        self._manager.persist(login.name, login.client)
        self._logins.pop(login.login_id, None)
        await self._manager.adopt(login.name, login.client)
        log.info("admin.login_done", login_id=login.login_id, account=login.name)
        return account

    async def _drop(self, login: PendingLogin, *, expired: bool = False) -> None:
        self._logins.pop(login.login_id, None)
        if expired:
            self._expired[login.login_id] = self.clock() + _TOMBSTONE_S
            log.info("admin.login_expired", login_id=login.login_id)
        await _disconnect(login.client)


async def _disconnect(client: Any) -> None:
    with contextlib.suppress(Exception):
        await client.disconnect()


async def _password_hint(client: Any) -> str:
    try:
        password = await client(functions.account.GetPasswordRequest())
    except (RPCError, ConnectionError):
        return ""
    return str(password.hint or "")


def _translate(exc: BaseException, login_id: str) -> LoginError:
    """Telethon's failure → the contract's error. Never echoes what the person typed."""
    if isinstance(exc, LoginError):
        return exc
    if isinstance(exc, FloodWaitError):
        return LoginError(429, "flood_wait", retry_after=int(exc.seconds))
    if isinstance(
        exc, (PhoneNumberInvalidError, PhoneNumberBannedError, PhoneNumberUnoccupiedError)
    ):
        return LoginError(400, "phone_invalid")
    if isinstance(exc, (PhoneCodeInvalidError, PhoneCodeEmptyError)):
        return LoginError(400, "code_invalid")
    if isinstance(exc, PhoneCodeExpiredError):
        return LoginError(400, "code_expired")
    if isinstance(exc, PasswordHashInvalidError):
        return LoginError(400, "password_invalid")
    if isinstance(exc, (ConnectionError, OSError, asyncio.TimeoutError)):
        log.warning("admin.login_unreachable", login_id=login_id, error=type(exc).__name__)
        return LoginError(503, "telegram_unavailable")
    if isinstance(exc, RPCError):
        log.warning("admin.login_rejected", login_id=login_id, error=type(exc).__name__)
        return LoginError(400, "telegram_error")
    if isinstance(exc, Exception):
        log.error("admin.login_failed", login_id=login_id, error=type(exc).__name__)
        return LoginError(500, "internal_error")
    raise exc
