"""Which accounts the current request may touch, as core said in `X-TG-Accounts`."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

from telegram_mcp.accounts import AccountManager, TelegramMCPError

# Unset means no header: the request sees no accounts at all.
_allowed: ContextVar[frozenset[str]] = ContextVar("tg_accounts", default=frozenset())


def parse_accounts_header(value: str | None) -> frozenset[str]:
    if not value:
        return frozenset()
    return frozenset(part.strip() for part in value.split(",") if part.strip())


def allowed_accounts() -> frozenset[str]:
    return _allowed.get()


@contextmanager
def accounts_scope(names: frozenset[str]) -> Iterator[None]:
    token = _allowed.set(names)
    try:
        yield
    finally:
        _allowed.reset(token)


class ScopedAccountManager(AccountManager):
    """AccountManager that shows each request only the accounts in its scope.

    A name outside the scope fails exactly like a name that does not exist, so a
    person cannot even learn which other accounts the worker holds.
    """

    def all_accounts(self) -> list[str]:
        """Every account on the worker, for core's /admin only."""
        return super().list_accounts()

    def list_accounts(self) -> list[str]:
        allowed = allowed_accounts()
        return [name for name in super().list_accounts() if name in allowed]

    def resolve_account_name(self, account: str | None) -> str:
        accounts = self.list_accounts()
        if account:
            if account not in accounts:
                raise TelegramMCPError(f"unknown account: {account}")
            return account
        if len(accounts) == 1:
            return accounts[0]
        if not accounts:
            raise TelegramMCPError("No Telegram accounts are available to this user.")
        if self._settings.default_account in accounts:
            return self._settings.default_account
        raise TelegramMCPError(
            f"Several accounts are available ({', '.join(accounts)}): "
            "pass the `account` argument explicitly."
        )
