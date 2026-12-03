# 003 — Воркер: служебный API `/admin` — вход по номеру и коду
**Зачем.** Бот core даёт человеку Mini App «Добавить аккаунт»; номер, код и пароль 2FA из формы приходят сюда (T-16).

**Что сделано.**
1. Реестр входов — сделано: `src/telegram_mcp/hosted/logins.py`. `login_id` = `secrets.token_urlsafe(32)`, клиент со StringSession в памяти, `phone_code_hash`, срок 600 с, фоновая очистка раз в 30 с с `disconnect`, «надгробия» истёкших id на час (чтобы отвечать `login_expired`, а не `unknown_login`). Один вход на имя.
2. Поток — сделано: имя `[a-z0-9_-]{1,32}` и не занято в store → `send_code_request` → `code_sent`; `code` → `sign_in`; `SessionPasswordNeededError` → `password_needed` + `hint` из `account.GetPassword`; `password` → `sign_in(password=…)`. Успех → `store.save`, клиент — в `AccountManager.adopt`. Ошибки Telethon → коды контракта.
3. Роуты — сделано: `hosted/admin.py`, подключены через `custom_route` сервера, за middleware ключа из 001. `DELETE /admin/accounts/{name}` → `AccountManager.remove`: `log_out()` (по возможности) и удаление из store, клиент уходит из менеджера. Очистка входов — в lifespan приложения (`app.py: _with_logins`), закрывается раньше аккаунтов.
4. Секреты — сделано: `log.redact_secrets` (structlog-процессор: `phone`, `code`, `password`, `phone_code_hash`, `session`; уже замаскированный номер пропускает); номер в логах только `mask_phone` → `+998 ** *** 45 67`; ошибки — только код, без текста Telethon.
5. Тесты — `tests/test_admin_api.py`, 26; фейк входа — `tests/fakes.py: FakeLoginClient`.
6. `hosted/README.md` — дополнен.

**Таблица ручек контракта.**
| Ручка / ответ | Тест |
| --- | --- |
| `GET /admin/accounts` → список `{name, user_id, first_name, username, phone_masked}` | есть (`test_code_logs_in…`, `test_admin_ignores_x_tg_accounts`) |
| `POST /admin/logins` → `{login_id, status: code_sent}` | есть |
| `POST …/code` → `done` + account | есть |
| `POST …/code` → `password_needed` + hint | есть |
| `POST …/password` → `done` + account | есть |
| `DELETE /admin/logins/{id}` → 204 | есть |
| `DELETE /admin/accounts/{name}` → 204, `log_out` + файл стёрт | есть |
| 409 `name_taken` | есть |
| 400 `phone_invalid` / `code_invalid` / `code_expired` / `password_invalid` / `login_expired` | есть все пять |
| 429 `flood_wait` + `retry_after` | есть |
| 404 `unknown_login` / `unknown_account` | есть оба |
| без ключа / неверный ключ → пустой 404 | есть |
| нет номера, кода, пароля в логах | есть (structlog + stdlib logging) |

**Отклонения от спеки.**
- Повторный `POST /admin/logins` с тем же именем, пока прошлый вход жив, не 409, а заменяет прошлый вход. Выбрал, потому что человек закрыл Mini App и открыл снова — иначе он ждал бы 10 минут; имя всё равно выбирает core. 409 — только если имя занято сохранённой сессией.
- `GET /admin/accounts`: аккаунт с отозванной или нечитаемой сессией не роняет список — приходит с `null` в полях, чтобы core мог предложить удалить.

**Проверки.** ruff format/check — чисто; mypy strict — 0 (49 файлов); pytest — 181 passed (было 155).

**Вопросы к архитектору.**
1. В контракте нет кодов для случаев, которые core не должен вызывать, но может: невалидное имя, тело не JSON / нет поля, Telegram недоступен, прочие ошибки Telegram. Выбрал: 400 `name_invalid`, 400 `bad_request`, 503 `telegram_unavailable`, 400 `telegram_error`, 500 `internal_error`. `worker-api.md` не менял (он меняется только вместе с core). Предлагаю дописать эти коды в контракт обоих репо.
2. Аккаунт с отозванной сессией в `GET /admin/accounts` — `null` в полях. Можно вместо этого поле `status: "ok" | "revoked"` — но это изменение контракта. Предлагаю оставить `null`, пока core не попросит.

**Предложения.**
- `SessionPasswordNeeded` без `hint` отдаёт `""`; Mini App стоит показывать «подсказки нет».
- Ограничить число одновременных входов (например, 20) — защита памяти, если ключ core утечёт.
