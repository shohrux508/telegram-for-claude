"""Encrypted Telegram sessions for the worker (T-17, docs/worker-api.md «Хранение на VPS»).

Each account is a Telethon StringSession sealed with AES-GCM under
TELEGRAM_MCP_SESSION_KEY in `sessions/<name>.session.enc`. The account name is
the associated data, so a file renamed to another account does not open. A copy
of the disk or a backup without the key gives nothing; losing the key means
every account logs in again.
"""

from __future__ import annotations

import base64
import binascii
import contextlib
import os
import tempfile
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from telethon.sessions import StringSession

from telegram_mcp.accounts import TelegramMCPError, validate_account_name
from telegram_mcp.config import Settings

SUFFIX = ".session.enc"
_MAGIC = b"TGS1"
_NONCE_BYTES = 12
_KEY_BYTES = 32


class SessionStoreError(TelegramMCPError):
    """A session cannot be read or the key is unusable. Never carries session contents."""


def decode_session_key(value: str) -> bytes:
    """TELEGRAM_MCP_SESSION_KEY is 32 random bytes in base64."""
    if not value:
        raise SessionStoreError(
            "TELEGRAM_MCP_SESSION_KEY is not set. Generate one with: python -c "
            '"import os,base64;print(base64.b64encode(os.urandom(32)).decode())"'
        )
    try:
        key = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError):
        key = b""
    if len(key) != _KEY_BYTES:
        raise SessionStoreError("TELEGRAM_MCP_SESSION_KEY must be 32 bytes in base64.")
    return key


def _aad(name: str) -> bytes:
    return f"telegram-mcp/session/{name}".encode()


class SessionStore:
    def __init__(self, directory: Path, key: bytes) -> None:
        if len(key) != _KEY_BYTES:
            raise SessionStoreError("The session key must be 32 bytes.")
        self._dir = directory
        self._aes = AESGCM(key)

    def path(self, name: str) -> Path:
        return self._dir / f"{validate_account_name(name)}{SUFFIX}"

    def names(self) -> list[str]:
        if not self._dir.is_dir():
            return []
        found = (p.name.removesuffix(SUFFIX) for p in self._dir.glob(f"*{SUFFIX}"))
        return sorted(name for name in found if _valid(name))

    def exists(self, name: str) -> bool:
        return self.path(name).is_file()

    def load(self, name: str) -> StringSession:
        path = self.path(name)
        try:
            blob = path.read_bytes()
        except FileNotFoundError as exc:
            raise SessionStoreError(f"No saved session for account {name!r}.") from exc
        if len(blob) <= len(_MAGIC) + _NONCE_BYTES or not blob.startswith(_MAGIC):
            raise SessionStoreError(f"The session file of account {name!r} is damaged.")
        nonce = blob[len(_MAGIC) : len(_MAGIC) + _NONCE_BYTES]
        try:
            plain = self._aes.decrypt(nonce, blob[len(_MAGIC) + _NONCE_BYTES :], _aad(name))
        except InvalidTag as exc:
            raise SessionStoreError(
                f"Cannot decrypt the session of account {name!r}: wrong "
                "TELEGRAM_MCP_SESSION_KEY or a damaged file."
            ) from exc
        try:
            return StringSession(plain.decode("ascii"))
        except ValueError as exc:
            raise SessionStoreError(f"The session file of account {name!r} is damaged.") from exc

    def save(self, name: str, session: StringSession) -> None:
        """Replace the account's file atomically: a crash leaves the old one whole."""
        path = self.path(name)
        nonce = os.urandom(_NONCE_BYTES)
        sealed = self._aes.encrypt(nonce, session.save().encode("ascii"), _aad(name))
        self._dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd, tmp = tempfile.mkstemp(dir=self._dir, prefix=f".{name}.", suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as file:
                os.chmod(tmp, 0o600)
                file.write(_MAGIC + nonce + sealed)
                file.flush()
                os.fsync(file.fileno())
            os.replace(tmp, path)
        except BaseException:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(tmp)
            raise

    def delete(self, name: str) -> None:
        self.path(name).unlink(missing_ok=True)


def open_store(settings: Settings) -> SessionStore:
    """The worker's store, from TELEGRAM_MCP_SESSION_KEY; refuses a missing or bad key."""
    key = decode_session_key(settings.session_key.get_secret_value())
    return SessionStore(settings.sessions_dir, key)


def _valid(name: str) -> bool:
    try:
        validate_account_name(name)
    except TelegramMCPError:
        return False
    return True
