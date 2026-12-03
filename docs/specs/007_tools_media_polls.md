# 007 — Инструменты: медиа в Claude, голосовые, опросы, стикеры

**Агент:** Claude Code, Sonnet (High) — цепочка Б (после 006).
**Решения:** T-18, T-12. Общие правила — раздел «Общее для 005–008» в 005.

Зачем: на сервере Claude не видит диск VPS — фото и файлы должны приходить прямо в ответ инструмента.

## Шаги — `tools/media.py` и правки `reading.py` / `writing.py`
1. `download_media` в воркере (есть contextvar `X-TG-Accounts` из 001 или флаг воркерного режима): вместо пути —
   содержимое. Фото и картинки → `ImageContent` (больше 1568 px по длинной стороне — уменьшить, JPEG);
   текстовые файлы (txt, csv, json, md, до 200 КБ) → текст; остальное — имя, тип, размер и честное
   «этот формат передать не могу». Локальный режим — как сейчас (путь).
2. `transcribe_voice(chat, message_id)` READ — `messages.TranscribeAudio`, дождаться готового текста
   (обновление `UpdateTranscribedAudio` или повторный запрос с паузой, до 60 с). Нет Premium и пробных
   попыток — понятная ошибка, а не тишина.
3. `send_file` в воркере: вместо `file_path` — `content_base64` + `filename` (до 10 МБ); путь на сервере не принимается.
4. `send_poll(chat, question, options, multiple=False, quiz_correct=None, anonymous=True)` WRITE;
   `get_poll_results(chat, message_id)` READ; `vote_poll(chat, message_id, options)` WRITE.
5. `send_sticker(chat, emoji)` WRITE — первый стикер по эмодзи (`messages.GetStickers`).
6. Тесты: картинка приходит `ImageContent` и уменьшена; текст — текстом; большой файл — отказ с размером;
   `send_file` в воркере не принимает путь; транскрипция без Premium — ошибка с объяснением.

## Готово, когда
DoD; лог; спека в `specs/done/`; дальше — 008.
