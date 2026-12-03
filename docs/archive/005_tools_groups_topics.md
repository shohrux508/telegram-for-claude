# 005 — Инструменты: группы и топики

**Агент:** Claude Code, Sonnet (High) — цепочка Б (после 001 из А).
**Решения:** T-18, T-12 (аннотации — по ним core подтверждает запись).

Зачем: Claude создаёт группы и топики и управляет участниками — то, чего сейчас не умеет.

## Общее для 005–008
- Новый модуль в `tools/`, `register(server, manager, settings, policy)`; в `server.py` одна строка регистрации
  рядом с `writing.register` (пишущие — только при `read_only=false`, читающие — всегда). Конфликт в `server.py` —
  pull и добавить свою строку.
- Каждый чат и пользователь — через `resolve_chat` → `ChatPolicy`; служебные чаты недостижимы.
- Аннотации честные: READ / WRITE / DESTRUCTIVE из `tools/__init__.py`; удаление, бан, отзыв, права админа — DESTRUCTIVE.
- Докстринги — по-английски, для модели, как у существующих; ошибки Telegram (нет прав, FloodWait) — понятный текст.
- Тесты на `tests/fakes.py` (расширить фейк нужными запросами), без сети; README — список инструментов.

## Шаги — `tools/groups.py`
1. `create_group(title, users=[])` WRITE — супергруппа (`channels.CreateChannel(megagroup=True)`), затем приглашение.
2. `set_forum(chat, enabled)` WRITE — включить/выключить топики (`channels.ToggleForum`).
3. `list_topics(chat, query=None, limit=50)` READ — `channels.GetForumTopics`: id, название, закрыт, непрочитанное.
4. `create_topic(chat, title)` WRITE; `edit_topic(chat, topic_id, title=None, closed=None, hidden=None)` WRITE.
5. `send_message` и `send_file` в `writing.py` — параметр `topic_id` (сообщение в топик); `get_messages` уже умеет.
6. `invite_users(chat, users)` WRITE; `remove_user(chat, user, ban=False)` DESTRUCTIVE; `unban_user` WRITE.
7. `set_admin(chat, user, rights)` DESTRUCTIVE — права списком слов (`change_info`, `delete_messages`, `ban_users`,
   `invite_users`, `pin_messages`, `manage_topics`, `add_admins`); пустой список — снять админа.
8. `set_default_permissions(chat, allowed)` WRITE — что могут обычные участники.
9. `create_invite_link(chat, expire_hours=None, usage_limit=None, request_needed=False)` WRITE;
   `list_invite_links(chat)` READ; `revoke_invite_link(chat, link)` DESTRUCTIVE.
10. `edit_chat_info(chat, title=None, about=None)` WRITE.
11. Тесты: каждый инструмент на фейке; скрытый чат недостижим; без прав — понятная ошибка; аннотации по списку выше.

## Готово, когда
DoD; лог; спека в `specs/done/`; дальше по цепочке — 006.
