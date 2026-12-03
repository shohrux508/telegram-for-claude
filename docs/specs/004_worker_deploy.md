# 004 — Деплой воркера на VPS: Docker Compose + Caddy

**Агент:** Claude Code, Opus — цепочка А (после 003).
**Решения:** T-08, T-10, T-12, T-13, T-17.

Зачем: владелец по одной инструкции поднимает воркер на пустом VPS и отдаёт core адрес и ключ.

## Шаги
1. `deploy/Dockerfile` — python:3.12-slim + uv, `uv sync --frozen --no-dev` (+ extra из 002, если завели),
   пользователь не root, `TELEGRAM_MCP_DATA_DIR=/data`, `TELEGRAM_MCP_HTTP_HOST=0.0.0.0`,
   `TELEGRAM_MCP_ARCHIVE_MODE=off`, команда `telegram-mcp serve-http`.
2. `deploy/compose.yaml` — `app` (порт наружу не публикуется, том `data:/data`, `env_file: .env`),
   `caddy` (80, 443, том `caddy_data`); `restart: unless-stopped`; ротация логов.
3. `deploy/Caddyfile` — `{$DOMAIN}` → `reverse_proxy app:8080`; HSTS; заголовок Authorization в логи не писать.
4. `deploy/.env.example` — `DOMAIN=tgw.shohruxbekyigitaliev.uz`, `TELEGRAM_API_ID`, `TELEGRAM_API_HASH`,
   `TELEGRAM_MCP_WORKER_KEY`, `TELEGRAM_MCP_SESSION_KEY`, `TELEGRAM_MCP_HTTP_ALLOWED_HOSTS=tgw.shohruxbekyigitaliev.uz`,
   `TELEGRAM_MCP_LOG_LEVEL=INFO` — комментарий к каждой и команды генерации ключей.
5. `deploy/README.md` — путь владельца, команды целиком:
   - VPS Ubuntu, 1 ГБ RAM; SSH по ключу, пароль выключен; ufw: 22, 80, 443; Docker.
   - DNS: A-запись `tgw` на IP сервера (перекрывает общий `*` core); в Cloudflare — без прокси (серое облако),
     иначе Caddy не получит сертификат.
   - api_id на my.telegram.org, App title «Unofficial Telegram for Claude».
   - `git clone`, `cp deploy/.env.example deploy/.env`, сгенерировать оба ключа, `docker compose -f deploy/compose.yaml up -d --build`.
   - Проверка: `https://tgw.shohruxbekyigitaliev.uz/healthz` → `ok`; `/mcp` без ключа → 404.
   - В core (Railway): `TG_WORKER_URL`, `TG_WORKER_KEY` — тот же ключ.
   - Обновление: `git pull` и снова `up -d --build`.
   - Бэкап: том `data` вместе с `SESSION_KEY` — порознь бесполезны; ключ хранить как пароль, отдельно от бэкапа.
6. `.github/workflows/ci.yml` — job на ubuntu-latest: `docker build -f deploy/Dockerfile .` без пуша.
7. Проверка в среде, если есть Docker: образ собирается, `docker compose config` проходит, контейнер отвечает
   на `/healthz`. Нет Docker — записать в лог, проверит CI.

## Готово, когда
DoD; образ собирается в CI; лог; спека в `specs/done/`; СТОП цепочки А: карточки «Ждёт архитектора: ревью
цепочки А — log/…» и «Ждёт владельца: развернуть воркер по deploy/README.md, передать ключ в core».
