# 002 — OAuth для Claude с подтверждением в боте

**Агент:** Claude Code, Opus — цепочка А (после 001).
**Решения:** T-06, T-03, T-07.

Поток: Claude → `/mcp` без токена → 401 с `resource_metadata` → метаданные → DCR `/register` → `/authorize` →
наша страница `/consent?req=…` (кто просит, куда вернётся код, кнопка «Подтвердить в боте») →
`t.me/<бот>?start=auth_<req>` → бот: карточка ✅ / ❌ → страница видит ответ → редирект с `code` → `/token`.
Требования Claude: https://claude.com/docs/connectors/building/authentication

## Шаги
1. `pyproject.toml` — extra `hosted = ["aiogram>=3.13,<4"]`; `uv.lock`. Установщик для друзей его не тянет.
2. `config.py` — `bot_token` (SecretStr), `owner_ids` (list[int], разбор как у `hidden_chats`),
   `access_token_ttl_minutes` (60), `refresh_token_ttl_days` (30), `consent_ttl_minutes` (10). `.env.example`.
3. `hosted/store.py` — SQLite `data_dir/hosted.db` (WAL): `oauth_clients`, `consent_requests`
   (id, client_id, параметры authorize, status pending|approved|denied|expired, tg_user_id, created_at),
   `auth_codes`, `tokens` (access и refresh — только SHA-256, client_id, tg_user_id, scopes, resource,
   expires_at, last_used_at). Версия схемы — `PRAGMA user_version`; изменение схемы — следующая версия с миграцией в коде.
4. `hosted/oauth.py` — `OAuthAuthorizationServerProvider` SDK поверх store:
   - `register_client`: redirect_uris только `https://claude.ai/api/mcp/auth_callback` и loopback
     `http://localhost:*/callback`, `http://127.0.0.1:*/callback` (порт любой); иначе `RegistrationError`;
   - `authorize` → запись в `consent_requests`, возврат URL страницы согласия;
   - коды одноразовые, живут 5 минут; refresh ротируется — старый гаснет в той же транзакции;
     недействительный refresh → `invalid_grant`; `revoke_token`; `load_access_token` обновляет `last_used_at`.
5. `hosted/app.py` — `AuthSettings`: `issuer_url = public_url`, `resource_server_url = public_url + "/mcp"`,
   DCR и revocation включены, `validate_token_resource=True` (provider кладёт `resource` в токен).
   Проверить тестом: 401 с `WWW-Authenticate: Bearer resource_metadata=…`, `code_challenge_methods_supported`
   содержит `S256`, `/token` принимает form-urlencoded.
6. `hosted/consent.py` — `GET /consent?req=`: имя клиента, хост redirect_uri крупно, кнопка-ссылка в бот,
   опрос `GET /consent/status?req=` раз в 2 секунды → pending | approved (+ адрес редиректа с code и state) |
   denied | expired. Простой HTML без внешних скриптов, по-русски; `req` — 32 байта случайности; истекает через `consent_ttl`.
7. `hosted/bot.py` — aiogram 3, long polling в том же цикле asyncio, старт и стоп в lifespan приложения.
   - `/start auth_<req>`: пользователь не в `owner_ids` → «Нет доступа», ничего не раскрывать;
     иначе карточка «Claude (<client_name>, вернёт на <хост>) просит доступ к твоему Telegram» ✅ Разрешить / ❌ Отклонить;
     ответ меняет `consent_requests` и правит карточку. Истёкший запрос — сказать об этом.
   - `/sessions` — выданные доступы (клиент, когда выдан, последнее использование) с кнопкой «Отозвать».
   - `/start` без параметра — одна строка, что это за бот.
8. `cli.py serve-http` — задан `public_url` → `bot_token` и `owner_ids` обязательны (иначе отказ), можно
   слушать не только loopback; не задан — режим 001 (loopback, без auth).
9. Тесты `tests/test_hosted_oauth.py` (бот без сети: обработчики напрямую или фейк):
   полный поток DCR → authorize → одобрение → token → `tools/list` с токеном; одобрение от чужого tg_user_id
   не проходит; denied и expired — нет кода; повтор кода — отказ; refresh ротируется, старый не работает;
   чужой redirect_uri при регистрации — отказ; `/mcp` без токена — 401 с `resource_metadata`; отзыв в `/sessions` гасит токен.
10. `hosted/README.md` — дополнить: поток, переменные, где лежит `hosted.db`.

## Готово, когда
DoD; проверки шага 9 зелёные; в логе — список требований Claude из шага 5 с отметками; спека в `specs/done/`; дальше — 003.
