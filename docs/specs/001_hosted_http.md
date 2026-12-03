# 001 — Серверный режим: `telegram-mcp serve-http` по Streamable HTTP

**Агент:** Claude Code, Opus — цепочка А.
**Решения:** T-02, T-05, T-06, T-08, T-10.

Зачем: тот же набор инструментов, но по HTTP, чтобы им пользовался удалённый коннектор Claude.
В этой спеке — без OAuth и только на loopback; OAuth — 002, деплой — 003.

## Шаги
1. `src/telegram_mcp/config.py` — настройки серверного режима: `http_host` (по умолчанию `127.0.0.1`),
   `http_port` (`8080`), `public_url` (пусто; https-адрес сервера без `/mcp`). Валидация `public_url`:
   только `https://`, без хвостового `/`. В `EDITABLE_KEYS` не добавлять — страница настройки их не правит.
   `.env.example` — блок «Серверный режим (VPS)» с этими переменными.
2. `src/telegram_mcp/hosted/__init__.py`, `hosted/app.py` — `build_http_app(settings) -> Starlette`:
   сервер из `server.build_server(settings)`, его `streamable_http_app()` на `/mcp`, плюс `GET /healthz` → `ok`.
   Lifespan сервера (закрытие клиентов Telethon, фоновая синхронизация архива) должен работать под
   uvicorn ровно один раз — проверить, как SDK отдаёт lifespan из `streamable_http_app`.
3. Защита транспорта: `TransportSecuritySettings` SDK — разрешённые Host и Origin: хост из `public_url`,
   `127.0.0.1`, `localhost`. Режим сессий — по умолчанию SDK (stateful); если с ним что-то мешает — записать в лог.
4. `src/telegram_mcp/cli.py` — подкоманда `serve-http`: uvicorn на `http_host:http_port`. `serve` не трогать:
   это stdio, его передаёт Claude Desktop (`app/claude_config.py`). Если `http_host` не loopback
   (`127.0.0.1`, `::1`, `localhost`) — отказ с текстом «без OAuth слушать снаружи нельзя (T-06)».
   002 снимет запрет, когда настроен OAuth.
5. T-05: `save_draft` регистрируется и при `read_only=true` — вынести его регистрацию из `writing.register`
   в отдельную функцию, `server.build_server` вызывает её всегда. Остальные пишущие — как раньше.
   Поправить README («Режим только для чтения») и текст на странице настройки (`app/page.html`, `app/web.py`),
   если там сказано, что в этом режиме ничего не пишется.
6. Тесты `tests/test_hosted_http.py` (на `tests/fakes.py`, без сети):
   - через ASGI-клиент к `build_http_app`: `initialize` → `tools/list` → вызов одного инструмента чтения;
   - `GET /healthz` → 200 `ok`;
   - чужой `Host` отклоняется;
   - `serve-http` с `http_host=0.0.0.0` без OAuth завершается с ошибкой;
   - при `read_only=true` есть `save_draft`, нет `send_message`.
7. T-10: `accounts.py` — `device_model="Unofficial Telegram for Claude"`; поправить тест, если он проверяет имя.
8. `src/telegram_mcp/hosted/README.md` — паспорт модуля 5–12 строк: что это, вход (`serve-http`),
   переменные, чего пока нет (OAuth — 002).

## Готово, когда
DoD из rules.md; `uv run telegram-mcp serve-http` отвечает на `http://127.0.0.1:8080/mcp` (проверено тестом
или MCP Inspector — записать в лог); лог `docs/log/`; спека в `specs/done/`; дальше по цепочке — 002.
