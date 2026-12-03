# 009 — `call_api`: любой метод Telegram API с запретом опасного

**Агент:** Claude Code, Opus — отдельно (после 001 из А).
**Решения:** T-18, T-15, T-13.

Зачем: всё, чего нет в отдельных инструментах, делается без доработки кода — но только с ✅ человека в боте core
и никогда — то, что может отнять аккаунт.

## Шаги — `tools/raw.py`
1. `call_api(method, params={}, account=None)` — аннотация DESTRUCTIVE всегда (core подтверждает каждый вызов).
   `method` — `namespace.Method` из `telethon.tl.functions` (`messages.GetHistory`, `channels.CreateForumTopic`);
   неизвестный — ошибка со списком похожих имён.
2. `params` — JSON. Поля, где Telegram ждёт `InputPeer` / `InputUser` / `InputChannel`, принимают только ссылку на
   чат (`@username`, id, название — как у других инструментов) и проходят `resolve_chat` → `ChatPolicy`.
   Готовые объекты с `access_hash` из параметров не принимаются. Вложенные TL-объекты — `{"_": "TypeName", ...}`.
3. Запрет (`RAW_DENY` в `tools/raw.py`, правится только решением): весь `auth.*`; `account.DeleteAccount`,
   `account.ResetAuthorization`, `account.UpdatePasswordSettings`, `account.GetPasswordSettings`,
   `account.ResetPassword`, `account.ChangePhone`, `account.SendChangePhoneCode`, `account.SetAccountTTL`,
   `account.GetTmpPassword`, `account.UpdateDeviceLocked`; весь `payments.*`; `messages.DeleteChat`,
   `channels.DeleteChannel`. Запрещённый — отказ до любого обращения к Telegram.
4. Ответ — `to_dict()` в JSON: байты → длина, длинные списки и строки обрезаются, итог не больше 20 КБ с пометкой
   об обрезке. Ошибки Telegram — имя ошибки и текст.
5. `server.py` — одна строка регистрации (при `read_only=false`); конфликт — pull и добавить свою.
6. Тесты: каждый метод из `RAW_DENY` отказан без вызова клиента; скрытый чат через `peer` недостижим; сырой
   `access_hash` отклонён; неизвестный метод — подсказка; обычный метод на фейке проходит; обрезка ответа.

## Готово, когда
DoD; лог (в «Проверках» — список `RAW_DENY` с отметкой «есть тест»); спека в `specs/done/`;
карточка «Ждёт архитектора: ревью 009 — log/…».
