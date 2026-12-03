# 008 — Инструменты: каналы и боты

**Агент:** Claude Code, Sonnet (High) — цепочка Б (после 007).
**Решения:** T-18. Общие правила — раздел «Общее для 005–008» в 005.

Зачем: посты и статистика своего канала; работа с чужими ботами — кнопки, старт, inline.

## Шаги — `tools/channels.py`
1. Посты в свой канал — существующие `send_message` / `edit_message` / `pin_message`; в докстрингах явно сказать,
   что канал — обычный `chat`. Отдельных инструментов не плодить.
2. `get_post_views(chat, message_ids)` READ — просмотры, пересылки, реакции (`messages.GetMessagesViews`).
3. `channel_stats(chat)` READ — `stats.GetBroadcastStats`, если Telegram отдаёт (большие каналы); иначе — сводка
   по последним 20 постам из `get_post_views` и честная пометка «полная статистика недоступна».
4. `click_button(chat, message_id, text=None, index=None)` WRITE — нажать кнопку под сообщением бота
   (`message.click`); вернуть ответ бота: всплывающий текст или новое сообщение.
5. `start_bot(bot, param=None)` WRITE — `/start` с параметром (`messages.StartBot`).
6. `inline_query(bot, query, chat=None)` READ — результаты inline-бота: id, заголовок, описание;
   `send_inline_result(chat, bot, query_id, result_id)` WRITE.
7. Тесты: кнопка по тексту и по номеру; нет такой кнопки — ошибка со списком кнопок; статистика без доступа —
   пометка вместо падения.

## Готово, когда
DoD; лог; спека в `specs/done/`; СТОП цепочки Б: карточка «Ждёт архитектора: ревью цепочки Б — log/…».
