# Контракт воркера: core ↔ VPS

_Меняется только вместе с core (`apps/tg`), решением в обоих репо. T-12, T-13, T-16, T-17._

Воркер — `telegram-mcp serve-http` на VPS за Caddy: `https://tgw.shohruxbekyigitaliev.uz`.
Клиент один — core (`apps/tg`). Claude и люди к воркеру не ходят.

## Доступ
- Каждый запрос, кроме `GET /healthz`, несёт `Authorization: Bearer <TELEGRAM_MCP_WORKER_KEY>`.
  Нет ключа или ключ неверный → **404** с пустым телом (воркер не выдаёт, что он есть). Сравнение — постоянное по времени.
- `GET /healthz` → 200 `ok`, без ключа, без подробностей.

## MCP — `/mcp`
Streamable HTTP, обычный MCP (initialize, tools/list, tools/call).
- `X-TG-Accounts: <имя>,<имя>` — обязателен в каждом запросе: аккаунты, которые видит этот человек (core считает по доступам, T-14).
  Пусто или нет заголовка → ноль аккаунтов. Имя вне списка → ошибка инструмента `unknown account: <имя>`, ровно как у несуществующего.
  Один аккаунт в списке и инструмент вызван без `account` → берётся он.
- `X-TG-Person: <telegram user id>` — кто спрашивает; только для логов воркера, на доступ не влияет.
- Аннотации инструментов честные: `readOnlyHint=true` — ничего не меняет и не оставляет следов; иначе `destructiveHint`
  по смыслу. По ним core решает, что подтверждать (T-15). `call_api` — всегда `destructiveHint=true`.
- Новые инструменты core видит сам через `tools/list`; переименование инструмента — изменение контракта.

## Служебный API — `/admin` (JSON)
| Запрос | Тело | Ответ |
| --- | --- | --- |
| `GET /admin/accounts` | — | `[{name, user_id, first_name, username, phone_masked}]` |
| `POST /admin/logins` | `{name, phone}` | `{login_id, status: "code_sent"}` |
| `POST /admin/logins/{login_id}/code` | `{code}` | `{status: "done", account}` или `{status: "password_needed", hint}` |
| `POST /admin/logins/{login_id}/password` | `{password}` | `{status: "done", account}` |
| `DELETE /admin/logins/{login_id}` | — | 204, вход отменён |
| `DELETE /admin/accounts/{name}` | — | 204: выход из сессии в Telegram и удаление файла |

- `name` — `[a-z0-9_-]{1,32}`, выбирает core; занятое имя → 409 `name_taken`.
- `account` в ответах — тот же объект, что в `GET /admin/accounts`.
- Вход живёт 10 минут в памяти воркера; рестарт воркера = вход заново.
- Ошибки: 400 `{error: "phone_invalid" | "code_invalid" | "code_expired" | "password_invalid" | "login_expired"}`,
  429 `{error: "flood_wait", retry_after: <секунды>}`, 404 `{error: "unknown_login" | "unknown_account"}`.
- Номер, код и пароль не пишутся в логи и на диск; в логах — `login_id` и маска номера.

## Хранение на VPS
Сессии — StringSession, зашифрованные AES-GCM ключом `TELEGRAM_MCP_SESSION_KEY` (32 байта, base64),
файлы `data/sessions/<name>.session.enc`, права 600. Архив переписки на воркере выключен (T-08).
