# Telegram для Claude (telegram-mcp)

MCP-сервер на Telethon: даёт Claude доступ к Telegram-аккаунтам владельца и близких.
Два режима из одного кода: локальный (stdio, установщик для друзей) и серверный (VPS, удалённый коннектор с OAuth через бота).

## Начни отсюда
1. docs/rules.md — правила, обязательны.
2. docs/status.md — доска: «го» = взять свободную цепочку под свою модель из «Дальше» и идти до её СТОП.
3. Спека из docs/specs/.

## Не читай
docs/archive/, uv.lock, .venv/, dist/, build/, кэши.

## Команды
uv sync --extra dev · uv run ruff format --check . · uv run ruff check . · uv run mypy . · uv run pytest
uv run telegram-mcp serve — MCP по stdio (так его запускает Claude Desktop / Code)
uv run telegram-mcp login --account main · accounts · logout --account main · sync · settings
uv run telegram-mcp serve-http — серверный режим (появится в 001)
