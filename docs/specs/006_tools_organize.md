# 006 — Инструменты: папки, отложенные, напоминания, тишина

**Агент:** Claude Code, Sonnet (High) — цепочка Б (после 005).
**Решения:** T-18. Общие правила — раздел «Общее для 005–008» в 005.

Зачем: Claude наводит порядок в чатах и работает со временем: «отправь завтра в 9», «напомни мне».

## Шаги — `tools/organize.py`
1. `list_folders()` READ — `messages.GetDialogFilters`: id, название, чаты, флаги.
2. `create_folder(title, chats=[], include_types=[])` WRITE — типы: `contacts`, `non_contacts`, `groups`,
   `channels`, `bots`; `edit_folder(folder_id, title=None, add=[], remove=[])` WRITE; `delete_folder` DESTRUCTIVE.
3. Отложенные: `send_message` и `send_file` в `writing.py` — параметр `schedule_at` (ISO 8601; без пояса —
   `Asia/Tashkent`; в прошлом — ошибка). `list_scheduled(chat)` READ (`messages.GetScheduledHistory`);
   `delete_scheduled(chat, ids)` DESTRUCTIVE; `send_scheduled_now(chat, ids)` WRITE.
4. `remind_me(text, at)` WRITE — отложенное сообщение в «Избранное»: так напоминания делает сам Telegram.
5. `mute_chat(chat, hours=None)` WRITE — без `hours` навсегда; `unmute_chat(chat)` WRITE
   (`account.UpdateNotifySettings`).
6. `pin_chat(chat, pinned=True)` WRITE — закрепить диалог в списке (не сообщение; сообщение — `pin_message`).
7. Тесты: время без пояса трактуется как Ташкент; прошлое время — ошибка; напоминание уходит в «Избранное»;
   скрытый чат не попадает в папку.

## Готово, когда
DoD; лог; спека в `specs/done/`; дальше — 007.
