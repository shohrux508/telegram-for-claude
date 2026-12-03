"""Telegram account sessions: one Telethon client per logged-in account."""

from __future__ import annotations

import asyncio
import contextlib
import re
import sqlite3
from pathlib import Path
from typing import TYPE_CHECKING, Any

import structlog
from telethon import TelegramClient
from telethon.sessions import SQLiteSession, StringSession

from telegram_mcp import __version__
from telegram_mcp.config import Settings

if TYPE_CHECKING:
    from telegram_mcp.hosted.session_store import SessionStore
    from telegram_mcp.policy import ChatPolicy

log = structlog.get_logger(__name__)

_ACCOUNT_NAME = re.compile(r"[A-Za-z0-9_-]{1,32}")
_SESSION_SUFFIX = ".session"
_NUMERIC_ID = re.compile(r"-?\d+")

# Above this Telethon raises FloodWaitError instead of silently sleeping, so a
# tool call never hangs for minutes without the model knowing why.
_FLOOD_SLEEP_THRESHOLD = 10
# How long a process waits for another one to finish writing the session file.
_SESSION_BUSY_TIMEOUT_S = 30.0


class SharedSQLiteSession(SQLiteSession):  # type: ignore[misc]  # Telethon has no types
    """Telethon's session file, made safe to share between processes.

    Claude runs one server per window and the settings page is one more process,
    all on the same session file. Stock Telethon writes every entity it sees but
    commits only on disconnect, so the first process holds the write lock for its
    whole life and every other one fails with "database is locked". Here each
    write commits at once, the journal is WAL (readers never block), and a busy
    file is waited for instead of failing.
    """

    _conn: sqlite3.Connection | None

    def _cursor(self) -> Any:
        if self._conn is None:
            conn = sqlite3.connect(
                self.filename, check_same_thread=False, timeout=_SESSION_BUSY_TIMEOUT_S
            )
            with contextlib.suppress(sqlite3.Error):
                conn.execute("PRAGMA journal_mode=WAL")
            self._conn = conn
        return self._conn.cursor()

    def process_entities(self, tlo: Any) -> None:
        super().process_entities(tlo)
        self.save()


class TelegramMCPError(Exception):
    """An anticipated failure whose message is safe and useful to show to the model."""


def validate_account_name(name: str) -> str:
    if not _ACCOUNT_NAME.fullmatch(name):
        raise TelegramMCPError(
            f"Invalid account name {name!r}: use 1-32 latin letters, digits, '_' or '-'."
        )
    return name


def parse_chat_ref(chat: str | int) -> str | int:
    """Normalize a chat reference: numeric strings become ids, the rest stays a string.

    A phone number must keep its leading '+', otherwise it is read as a numeric id.
    """
    if isinstance(chat, int):
        return chat
    ref = chat.strip()
    if not ref:
        raise TelegramMCPError("Chat reference is empty.")
    if _NUMERIC_ID.fullmatch(ref):
        return int(ref)
    return ref


class AccountManager:
    """Owns the Telethon clients and connects them lazily, on first use.

    Sessions are plain Telethon files in the data folder, or, when
    TELEGRAM_MCP_SESSION_KEY is set (the worker), the encrypted store.
    """

    def __init__(self, settings: Settings, store: SessionStore | None = None) -> None:
        self._settings = settings
        if store is None and settings.worker_sessions:
            from telegram_mcp.hosted.session_store import open_store

            store = open_store(settings)
        self._store = store
        self._clients: dict[str, Any] = {}
        self._lock = asyncio.Lock()

    @property
    def store(self) -> SessionStore | None:
        return self._store

    def session_path(self, account: str) -> Path:
        if self._store is not None:
            return self._store.path(account)
        return self._settings.sessions_dir / f"{validate_account_name(account)}{_SESSION_SUFFIX}"

    def has_session(self, account: str) -> bool:
        return self.session_path(account).is_file()

    def list_accounts(self) -> list[str]:
        if self._store is not None:
            return self._store.names()
        sessions_dir = self._settings.sessions_dir
        if not sessions_dir.is_dir():
            return []
        return sorted(path.stem for path in sessions_dir.glob(f"*{_SESSION_SUFFIX}"))

    def resolve_account_name(self, account: str | None) -> str:
        """Pick the account to use: explicit name, the default, or the only one logged in."""
        if account:
            return validate_account_name(account)
        accounts = self.list_accounts()
        default = self._settings.default_account
        if default in accounts or not accounts:
            return default
        if len(accounts) == 1:
            return accounts[0]
        raise TelegramMCPError(
            f"Several accounts are logged in ({', '.join(accounts)}) and none is named "
            f"{default!r}: pass the `account` argument explicitly."
        )

    def build_client(self, account: str) -> Any:
        """Create a client without connecting it. Must be called inside a running loop.

        With the store, an account without a saved session starts from an empty one
        (a new login); call `persist` once it is authorized.
        """
        if not self._settings.api_configured:
            raise TelegramMCPError(
                "No Telegram API ID is configured. The user must open the Telegram for Claude "
                "settings and fill in the API ID under 'Advanced'."
            )
        session: Any
        if self._store is not None:
            session = self._store.load(account) if self._store.exists(account) else StringSession()
        else:
            path = self.session_path(account)
            path.parent.mkdir(parents=True, exist_ok=True)
            session = SharedSQLiteSession(str(path))
        return TelegramClient(
            session,
            self._settings.api_id,
            self._settings.api_hash.get_secret_value(),
            # The server only issues requests; skipping the update stream keeps it idle.
            receive_updates=False,
            flood_sleep_threshold=_FLOOD_SLEEP_THRESHOLD,
            device_model="Unofficial Telegram for Claude",
            app_version=__version__,
        )

    def persist(self, account: str, client: Any) -> None:
        """Write the client's current session back to the store (no-op for plain files).

        Telethon changes a session on its own (another data center, a new auth key),
        so this runs after connecting and before disconnecting.
        """
        if self._store is not None:
            self._store.save(account, client.session)

    def forget(self, account: str) -> None:
        """Delete the account's saved session. Does not log it out on Telegram's side."""
        self.session_path(account).unlink(missing_ok=True)

    async def get(self, account: str | None = None) -> Any:
        """Return a connected, authorized client for the account."""
        name = self.resolve_account_name(account)
        async with self._lock:
            client = self._clients.get(name)
            if client is None:
                client = await self._connect(name)
                self._clients[name] = client
            elif not client.is_connected():
                await client.connect()
            return client

    async def _connect(self, name: str) -> Any:
        if not self.has_session(name):
            raise TelegramMCPError(_login_hint(name, "is not logged in"))
        client = self.build_client(name)
        await client.connect()
        if not await client.is_user_authorized():
            await client.disconnect()
            raise TelegramMCPError(_login_hint(name, "has an expired or revoked session"))
        self.persist(name, client)
        log.info("account_connected", account=name)
        return client

    async def adopt(self, account: str, client: Any) -> None:
        """Take over a client that has just logged in, instead of connecting anew."""
        async with self._lock:
            previous = self._clients.pop(account, None)
            self._clients[account] = client
        if previous is not None and previous is not client:
            with contextlib.suppress(Exception):
                await previous.disconnect()

    async def remove(self, account: str) -> None:
        """Log the account out on Telegram's side and delete its saved session.

        Logging out is best effort (the session may already be revoked); the saved
        session is deleted either way.
        """
        async with self._lock:
            client = self._clients.pop(account, None)
        try:
            if client is None and self.has_session(account):
                client = self.build_client(account)
            if client is not None:
                if not client.is_connected():
                    await client.connect()
                await client.log_out()
        except Exception:
            log.warning("account_logout_failed", account=account, exc_info=True)
            if client is not None:
                with contextlib.suppress(Exception):
                    await client.disconnect()
        finally:
            self.forget(account)
        log.info("account_removed", account=account)

    async def close(self) -> None:
        async with self._lock:
            clients, self._clients = self._clients, {}
        for name, client in clients.items():
            try:
                self.persist(name, client)
            except Exception:
                log.warning("account_persist_failed", account=name, exc_info=True)
            try:
                await client.disconnect()
            except Exception:
                log.warning("account_disconnect_failed", account=name, exc_info=True)


def _login_hint(account: str, problem: str) -> str:
    return (
        f"Telegram account {account!r} {problem}. The user must log in again: open the "
        f"Telegram for Claude settings, or run `telegram-mcp login --account {account}`."
    )


def _is_address(ref: str) -> bool:
    """True for references that name a peer directly rather than by dialog title."""
    lowered = ref.lower()
    return (
        lowered in ("me", "self")
        or ref.startswith(("@", "+"))
        or "t.me/" in lowered
        or "telegram.me/" in lowered
        or "telegram.dog/" in lowered
    )


async def resolve_chat(client: Any, chat: str | int, policy: ChatPolicy) -> Any:
    """Turn a chat reference into a Telethon input peer, refusing hidden chats.

    Accepts a numeric id, @username, t.me link, +phone, "me", or a dialog title.
    Every tool reaches a chat through here, which is what makes the policy binding.
    """
    peer = await _resolve_peer(client, chat)
    policy.ensure_visible(peer)
    return peer


async def _resolve_peer(client: Any, chat: str | int) -> Any:
    ref = parse_chat_ref(chat)

    if isinstance(ref, int):
        try:
            return await client.get_input_entity(ref)
        except ValueError:
            # Unknown to the session cache: loading the dialog list fills the
            # cache with every chat the account is in.
            await client.get_dialogs(limit=None)
        try:
            return await client.get_input_entity(ref)
        except ValueError as exc:
            raise TelegramMCPError(
                f"No chat with id {ref} is known to this account. "
                "Use list_chats or find_chats to get a valid id."
            ) from exc

    if _is_address(ref):
        try:
            return await client.get_input_entity(ref)
        except ValueError as exc:
            raise TelegramMCPError(f"Cannot resolve {ref!r}: {exc}") from exc

    # Anything else is a dialog title. It is never tried as a public username:
    # a chat titled "Family" must not resolve to whoever owns @family.
    dialogs = await client.get_dialogs(limit=None)
    needle = ref.casefold()
    exact = [d for d in dialogs if (d.name or "").casefold() == needle]
    if len(exact) == 1:
        return exact[0].input_entity
    candidates = exact or [d for d in dialogs if needle in (d.name or "").casefold()]
    if not candidates:
        raise TelegramMCPError(
            f"Cannot find a chat matching {ref!r}. Use list_chats or find_chats to look it up."
        )
    listed = "; ".join(f"{d.name} (id {d.id})" for d in candidates[:15])
    raise TelegramMCPError(f"{ref!r} is ambiguous, pass the numeric id instead. Matches: {listed}")
