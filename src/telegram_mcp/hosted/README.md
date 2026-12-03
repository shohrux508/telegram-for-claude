# hosted — воркер на VPS

`telegram-mcp serve-http`: те же инструменты по HTTP, но клиент один — core (`apps/tg`).
Контракт — `docs/worker-api.md`, решения T-12, T-13.

- `app.py` — `build_http_app(settings)`: MCP (stateless, JSON) на `/mcp`, `GET /healthz`; `run_worker` — uvicorn.
  Архив на воркере выключен всегда (T-08). Lifespan сервера = lifespan приложения, один раз.
- `auth.py` — middleware: всё, кроме `GET /healthz`, — только с `Authorization: Bearer <TELEGRAM_MCP_WORKER_KEY>`
  (`hmac.compare_digest`), иначе пустой 404. Ключ пустой или короче 32 — воркер не стартует.
- `scope.py` — `X-TG-Accounts` → contextvar на время запроса; `ScopedAccountManager` видит только эти
  аккаунты, чужое имя — `unknown account: <имя>`. Без заголовка — ноль аккаунтов. `X-TG-Person` — только в логи.
- Host/Origin для `/mcp` — из `TELEGRAM_MCP_HTTP_ALLOWED_HOSTS`.
- `session_store.py` — сессии воркера (T-17): `data/sessions/<name>.session.enc`, StringSession под AES-GCM
  ключом `TELEGRAM_MCP_SESSION_KEY` (32 байта, base64), имя аккаунта — в AAD, свежий nonce, запись атомарная,
  права 600. `AccountManager` берёт store сам, если ключ задан; после подключения и при остановке пишет сессию
  обратно. Нет ключа — воркер не стартует. **Ключ потерян — сессии не вернуть: все входят заново.**
  Запасной вход по SSH: `telegram-mcp login --account <имя>` с теми же переменными — пишет в store.
- `admin.py`, `logins.py` — служебный API `/admin` (T-16), за тем же ключом, без `X-TG-Accounts`:
  `GET /admin/accounts`, `POST /admin/logins` → `…/code` → `…/password`, `DELETE /admin/logins/{id}`,
  `DELETE /admin/accounts/{name}` (выход в Telegram + удаление файла). Ручки и ошибки — `docs/worker-api.md`.
  Вход живёт 10 минут в памяти (StringSession, на диск — только после успеха), фоновая очистка раз в 30 с.
  Номер, код, пароль — не в логах (`log.redact_secrets`), не на диске, не в ошибках; в логах `login_id` и маска.
