# 003 — Воркер: служебный API `/admin` — вход по номеру и коду

**Агент:** Claude Code, Opus — цепочка А (после 002).
**Решения:** T-16, T-17, T-13. **Контракт:** docs/worker-api.md, «Служебный API» — таблица ручек и ошибки ровно оттуда.

Зачем: бот core даёт человеку Mini App «Добавить аккаунт»; номер, код и пароль 2FA из формы приходят сюда.

## Шаги
1. `hosted/logins.py` — реестр входов в памяти: `login_id` (32 байта случайности), имя, клиент Telethon без
   сессии на диске (StringSession в памяти), `phone_code_hash`, срок 10 минут; фоновая очистка истёкших
   с `disconnect`. Один вход на имя одновременно.
2. Поток: `POST /admin/logins` → проверить имя (`[a-z0-9_-]{1,32}`, не занято в store) → `send_code_request` →
   `code_sent`. `.../code` → `sign_in(phone, code)`; `SessionPasswordNeededError` → `password_needed` + подсказка
   пароля; `.../password` → `sign_in(password=…)`. Успех → `session_store.save`, клиент переходит в
   `AccountManager`, ответ `done` с объектом аккаунта. Ошибки Telethon → коды из контракта (`PhoneCodeInvalid`,
   `PhoneCodeExpired`, `PasswordHashInvalid`, `FloodWait` → 429 с `retry_after`).
3. `hosted/admin.py` — роуты Starlette под `/admin` за тем же ключом (middleware из 001); `GET /admin/accounts`;
   `DELETE /admin/logins/{id}`; `DELETE /admin/accounts/{name}` — `log_out()` в Telegram, затем `delete` в store;
   аккаунт пропадает из `AccountManager`.
4. Секреты: номер, код, пароль — не в логах (structlog-процессор, который режет эти поля, + тест), не на диске,
   не в тексте ошибок. В логах — `login_id` и маска номера `+998 ** *** 12 34`.
5. Тесты `tests/test_admin_api.py` с фейковым клиентом входа (в `tests/fakes.py`): код → done; код → пароль → done;
   неверный код; истёкший вход; занятое имя → 409; FloodWait → 429; удаление аккаунта зовёт `log_out` и стирает
   файл; без ключа — 404; в захваченных логах нет ни номера, ни кода, ни пароля.
6. `hosted/README.md` — дополнить ручками `/admin` и ссылкой на контракт.

## Готово, когда
DoD; лог (в «Проверках» — таблица ручек контракта с отметкой «есть тест»); спека в `specs/done/`; дальше — 004.
