# 002 — Воркер: зашифрованные сессии
**Зачем.** Копия диска или бэкап VPS не должны давать доступ к аккаунтам семьи (T-17).

**Что сделано.**
1. `cryptography` — в основные зависимости (`pyproject.toml`, `uv.lock` +2 строки). Выбрал основные, потому что пакет уже ставится через `mcp[crypto]` → `pyjwt[crypto]`: установщик для друзей не меняется ни на байт.
2. `session_key` — сделано: `config.py` (+ свойство `worker_sessions`), `.env.example` с командой генерации.
3. `hosted/session_store.py` — сделано: `load/save/delete/names/exists`, формат `TGS1 | nonce(12) | AES-GCM`, AAD `telegram-mcp/session/<name>`, `mkstemp` в той же папке + `fsync` + `os.replace`, права 600, папка 700. Ошибки — `SessionStoreError` с именем аккаунта, без содержимого.
4. `accounts.py` — сделано: `AccountManager(settings, store=None)`; если `session_key` задан — store открывается сам. `build_client` даёт `StringSession` из store (или пустую для нового входа), `persist` — после подключения и в `close` перед `disconnect`; `has_session`, `forget`.
5. `serve-http` без `session_key` (или с ключом не 32 байта) — отказ с текстом (`hosted/app.py`). `login --account` при заданном ключе пишет в store (`cli._login` → `manager.persist`); `logout` удаляет из store.
6. Тесты — `tests/test_session_store.py`, 21: запись→чтение, нет открытого текста в файле, свежий nonce, неверный ключ, переименование (AAD), битые файлы, 600, сбой посреди записи оставляет старый файл и не оставляет временных, `names` без мусора, ключи; `AccountManager` с ключом — только store, без ключа — как раньше, запись обратно после смены DC и при `close`.
7. `hosted/README.md` — дополнен: где сессии, потеря ключа = вход заново.

**Отклонения от спеки.** Нет. Мелочь: `tests/fakes.py` — у `FakeTelegram` появилась `session` (её пишет `close`).

**Проверки.** ruff format/check — чисто; mypy strict — 0 (46 файлов); pytest — 155 passed. Руками: `serve-http` без `TELEGRAM_MCP_SESSION_KEY` — выход с текстом и командой генерации.

**Вопросы к архитектору.** Нет.

**Предложения.**
- Ротация `TELEGRAM_MCP_SESSION_KEY` (перешифровать все файлы старым → новым ключом) — маленькая команда, пригодится, если ключ утечёт.
