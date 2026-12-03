"""The worker's encrypted sessions (T-17): sealed, bound to the account name, written atomically."""

from __future__ import annotations

import base64
import os
import stat
import sys
from pathlib import Path

import pytest
from pydantic import SecretStr
from telethon.crypto import AuthKey
from telethon.sessions import StringSession

from telegram_mcp.accounts import AccountManager
from telegram_mcp.config import Settings
from telegram_mcp.hosted.session_store import (
    SessionStore,
    SessionStoreError,
    decode_session_key,
    open_store,
)

KEY = bytes(range(32))


def _session() -> StringSession:
    session = StringSession()
    session.set_dc(2, "149.154.167.51", 443)
    session.auth_key = AuthKey(os.urandom(256))
    return session


@pytest.fixture
def store(tmp_path: Path) -> SessionStore:
    return SessionStore(tmp_path / "sessions", KEY)


def test_a_saved_session_reads_back(store: SessionStore) -> None:
    original = _session()
    store.save("mama", original)
    assert store.load("mama").save() == original.save()
    assert store.names() == ["mama"]
    assert store.exists("mama") and not store.exists("papa")


def test_file_holds_no_plain_session(store: SessionStore) -> None:
    original = _session()
    store.save("mama", original)
    blob = store.path("mama").read_bytes()
    assert original.save().encode() not in blob
    assert original.auth_key.key not in blob


def test_every_write_uses_a_fresh_nonce(store: SessionStore) -> None:
    session = _session()
    store.save("mama", session)
    first = store.path("mama").read_bytes()
    store.save("mama", session)
    assert store.path("mama").read_bytes() != first


def test_wrong_key_is_an_error_naming_the_account(store: SessionStore, tmp_path: Path) -> None:
    original = _session()
    store.save("mama", original)
    other = SessionStore(tmp_path / "sessions", bytes(32))
    with pytest.raises(SessionStoreError, match="'mama'.*TELEGRAM_MCP_SESSION_KEY") as error:
        other.load("mama")
    assert original.save() not in str(error.value)


def test_a_file_renamed_to_another_account_does_not_open(store: SessionStore) -> None:
    store.save("mama", _session())
    store.path("mama").rename(store.path("papa"))
    with pytest.raises(SessionStoreError, match="'papa'"):
        store.load("papa")


@pytest.mark.parametrize("content", [b"", b"TGS1short", b"garbage" * 20])
def test_damaged_file_is_an_error(store: SessionStore, content: bytes) -> None:
    store.save("mama", _session())
    store.path("mama").write_bytes(content)
    with pytest.raises(SessionStoreError, match="'mama'"):
        store.load("mama")


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permissions")
def test_file_is_private(store: SessionStore) -> None:
    store.save("mama", _session())
    assert stat.S_IMODE(store.path("mama").stat().st_mode) == 0o600


def test_a_crash_mid_write_keeps_the_old_file(
    store: SessionStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    old = _session()
    store.save("mama", old)

    def crash(fd: int) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(os, "fsync", crash)
    with pytest.raises(OSError, match="disk full"):
        store.save("mama", _session())
    monkeypatch.undo()
    assert store.load("mama").save() == old.save()
    assert sorted(p.name for p in store.path("mama").parent.iterdir()) == ["mama.session.enc"]


def test_names_skip_temporary_and_foreign_files(store: SessionStore) -> None:
    store.save("mama", _session())
    directory = store.path("mama").parent
    (directory / ".papa.x.tmp").write_bytes(b"x")
    (directory / "papa.session").write_bytes(b"x")
    (directory / "bad name.session.enc").write_bytes(b"x")
    assert store.names() == ["mama"]


def test_delete(store: SessionStore) -> None:
    store.save("mama", _session())
    store.delete("mama")
    store.delete("mama")
    assert store.names() == []


@pytest.mark.parametrize("value", ["", "not base64!", base64.b64encode(b"x" * 16).decode(), "QUJD"])
def test_bad_session_keys_are_refused(value: str) -> None:
    with pytest.raises(SessionStoreError, match="TELEGRAM_MCP_SESSION_KEY"):
        decode_session_key(value)


def test_a_good_session_key_decodes() -> None:
    assert decode_session_key(base64.b64encode(KEY).decode()) == KEY


# -- AccountManager in worker mode --


@pytest.fixture
def worker_settings(settings: Settings) -> Settings:
    return settings.model_copy(update={"session_key": SecretStr(base64.b64encode(KEY).decode())})


def test_manager_with_a_session_key_uses_only_the_store(worker_settings: Settings) -> None:
    worker_settings.sessions_dir.mkdir(parents=True)
    (worker_settings.sessions_dir / "plain.session").touch()
    open_store(worker_settings).save("mama", _session())
    manager = AccountManager(worker_settings)
    assert manager.store is not None
    assert manager.list_accounts() == ["mama"]
    assert manager.has_session("mama") and not manager.has_session("plain")


def test_manager_without_a_session_key_keeps_plain_files(settings: Settings) -> None:
    settings.sessions_dir.mkdir(parents=True)
    (settings.sessions_dir / "plain.session").touch()
    manager = AccountManager(settings)
    assert manager.store is None
    assert manager.list_accounts() == ["plain"]


async def test_client_gets_the_stored_session_and_changes_are_written_back(
    worker_settings: Settings,
) -> None:
    store = open_store(worker_settings)
    original = _session()
    store.save("mama", original)
    manager = AccountManager(worker_settings)

    client = manager.build_client("mama")
    assert isinstance(client.session, StringSession)
    assert client.session.save() == original.save()

    client.session.set_dc(4, "149.154.167.91", 443)  # Telethon moved the account to another DC
    manager.persist("mama", client)
    assert store.load("mama").dc_id == 4

    fresh = manager.build_client("newcomer")
    assert fresh.session.save() == ""
    manager.forget("mama")
    assert manager.list_accounts() == []


async def test_closing_writes_the_latest_session_back(worker_settings: Settings) -> None:
    store = open_store(worker_settings)
    store.save("mama", _session())
    manager = AccountManager(worker_settings)
    client = manager.build_client("mama")
    client.session.set_dc(5, "91.108.56.130", 443)
    manager._clients["mama"] = client
    await manager.close()
    assert store.load("mama").dc_id == 5
