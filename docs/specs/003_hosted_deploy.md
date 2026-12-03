# 003 — Деплой на VPS: Docker Compose + Caddy

**Агент:** Claude Code, Opus — цепочка А (после 002).
**Решения:** T-07, T-08, T-10, T-11.

Зачем: владелец по одной инструкции поднимает сервер на пустом VPS, и Claude с телефона читает его Telegram.

## Шаги
1. `deploy/Dockerfile` — python:3.12-slim + uv, `uv sync --frozen --extra hosted --no-dev`, пользователь
   не root, `TELEGRAM_MCP_DATA_DIR=/data`, `TELEGRAM_MCP_HTTP_HOST=0.0.0.0`, команда `telegram-mcp serve-http`.
2. `deploy/compose.yaml` — сервис `app` (порт наружу не публикуется, только сеть compose, том `data:/data`,
   `env_file: .env`), сервис `caddy` (80, 443, том `caddy_data`), `restart: unless-stopped`, ротация логов.
3. `deploy/Caddyfile` — `{$DOMAIN}` → `reverse_proxy app:8080`; HSTS; заголовок Authorization в логи не писать.
4. `deploy/.env.example` — `DOMAIN` (по умолчанию `tg.shohruxbekyigitaliev.uz`), `TELEGRAM_API_ID`, `TELEGRAM_API_HASH`, `TELEGRAM_MCP_PUBLIC_URL`,
   `TELEGRAM_MCP_BOT_TOKEN`, `TELEGRAM_MCP_OWNER_IDS`, `TELEGRAM_MCP_READ_ONLY=true`,
   `TELEGRAM_MCP_ARCHIVE_MODE=off`, `TELEGRAM_MCP_LOG_LEVEL=INFO` — с комментарием к каждой.
5. `deploy/README.md` — путь владельца по шагам, команды целиком:
   - VPS Ubuntu, 1 ГБ RAM; вход по SSH-ключу, пароль выключен; ufw: 22, 80, 443; Docker.
   - DNS: A-запись поддомена на IP сервера.
   - Бот у @BotFather; свой Telegram user ID; api_id и api_hash на my.telegram.org, App title «Unofficial Telegram for Claude».
   - `git clone`, `cp deploy/.env.example deploy/.env`, заполнить, `docker compose -f deploy/compose.yaml up -d --build`.
   - Вход: `docker compose -f deploy/compose.yaml run --rm app telegram-mcp login --account main` —
     номер, код и пароль вводятся в терминал, не в чат (T-07).
   - Проверка: `https://<домен>/healthz` → `ok`.
   - Claude → Customize → Connectors → Add custom connector → `https://<домен>/mcp` → «Подтвердить в боте» → ✅.
   - С телефона: «что у меня непрочитано в Telegram?».
   - Обновление: `git pull` и снова `up -d --build`. Отключить: «Отозвать» в `/sessions`, `telegram-mcp logout`.
   - Резервная копия: том `data` (сессии и `hosted.db`) — секрет, хранить как пароль.
6. `.github/workflows/ci.yml` — job на ubuntu-latest: `docker build -f deploy/Dockerfile .` без пуша.
7. Проверка в среде, если есть Docker: образ собирается, `docker compose config` проходит, контейнер стартует
   и отвечает на `/healthz` (DOMAIN=localhost). Нет Docker — записать в лог, проверит CI.

## Готово, когда
DoD; образ собирается в CI; `deploy/README.md` ведёт от пустого VPS до ответа Claude с телефона; лог; спека в
`specs/done/`; СТОП цепочки А: карточки «Ждёт архитектора: ревью цепочки А — log/…» и
«Ждёт владельца: развернуть по deploy/README.md, проверить с телефона».
