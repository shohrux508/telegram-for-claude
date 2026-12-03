# 001 — Воркер: `telegram-mcp serve-http` с ключом и аккаунтами из заголовка

**Агент:** Claude Code, Opus — цепочка А.
**Решения:** T-02, T-05, T-10, T-12, T-13. **Контракт:** docs/worker-api.md (разделы «Доступ», «MCP»).

Зачем: те же инструменты по HTTP, но только для core, и каждый человек видит только свои аккаунты.

## Шаги
1. `config.py` — `http_host` (`127.0.0.1`), `http_port` (`8080`), `worker_key` (SecretStr, пусто по умолчанию),
   `http_allowed_hosts` (список, разбор как у `hidden_chats`; по умолчанию `127.0.0.1,localhost`).
   В `EDITABLE_KEYS` не добавлять. `.env.example` — блок «Воркер (VPS)».
2. `hosted/__init__.py`, `hosted/app.py` — `build_http_app(settings) -> Starlette`: сервер из `server.build_server`,
   его `streamable_http_app()` на `/mcp`, `GET /healthz` → `ok`. Lifespan сервера (закрытие клиентов Telethon)
   срабатывает под uvicorn ровно один раз — проверить, как его отдаёт SDK.
3. `hosted/auth.py` — middleware: всё, кроме `/healthz`, требует `Authorization: Bearer <worker_key>`;
   сравнение `hmac.compare_digest`; нет или неверный → 404 с пустым телом. `TransportSecuritySettings` SDK —
   Host и Origin из `http_allowed_hosts`.
4. Аккаунты из заголовка: `X-TG-Accounts` разбирается в middleware и кладётся в contextvar на время запроса.
   `AccountManager` (или обёртка над ним в `hosted/`) отдаёт `list_accounts` и `get(name)` только по этому
   списку; имя вне списка — та же ошибка, что у несуществующего; один аккаунт и вызов без `account` → он.
   Без contextvar (stdio, локальный режим) — всё как сейчас. `X-TG-Person` — только в structlog-контекст.
5. `cli.py` — подкоманда `serve-http`: uvicorn на `http_host:http_port`; `worker_key` пустой или короче 32
   символов → отказ с понятным текстом. `serve` не трогать: это stdio, его передаёт Claude Desktop.
6. T-05: `save_draft` регистрируется и при `read_only=true` (отдельная функция регистрации, `build_server` зовёт
   её всегда). Поправить README «Режим только для чтения» и текст `app/page.html` («ничего не …»).
7. T-10: `accounts.py` — `device_model="Unofficial Telegram for Claude"`; поправить тест, если он проверяет имя.
8. Тесты `tests/test_hosted_http.py` на `tests/fakes.py`, ASGI-клиент, без сети:
   - без ключа и с неверным — 404 на `/mcp`; `/healthz` — 200 без ключа;
   - с ключом: initialize → tools/list → вызов инструмента чтения;
   - `X-TG-Accounts: a` при аккаунтах a и b: `list_accounts` видит только a, вызов с `account=b` → «unknown account»;
     без заголовка — ноль аккаунтов;
   - чужой Host отклоняется; `serve-http` без ключа падает;
   - при `read_only=true` есть `save_draft`, нет `send_message`.
9. `hosted/README.md` — паспорт модуля 5–12 строк.

## Готово, когда
DoD из rules.md; лог; спека в `specs/done/`; дальше по цепочке — 002. Цепочка Б и 009 ждут этой спеки.
