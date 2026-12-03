# 004 — Деплой воркера на VPS: Docker Compose + Caddy
**Зачем.** Владелец по одной инструкции поднимает воркер на пустом VPS и отдаёт core адрес и ключ.

**Что сделано.**
1. `deploy/Dockerfile` — сделано: python:3.12-slim, uv 0.11.32, `uv sync --frozen --no-dev` (extra нет: `cryptography` в основных, см. лог 002), пользователь `worker` (uid 10001), `/data` с правами 700, `TELEGRAM_MCP_DATA_DIR=/data`, `HTTP_HOST=0.0.0.0`, `ARCHIVE_MODE=off`, `AUTO_SYNC=false`, `HEALTHCHECK` на `/healthz`, команда `telegram-mcp serve-http`. `.dockerignore` — в образ идут только `pyproject.toml`, `uv.lock`, `README.md`, `src/`.
2. `deploy/compose.yaml` — сделано: `app` без опубликованных портов, том `data:/data`, `env_file: .env`, `ARCHIVE_MODE=off` поверх `.env`; `caddy` 80/443 (+443/udp), тома `caddy_data`, `caddy_config`; `restart: unless-stopped`; json-file логи 10 МБ × 5.
3. `deploy/Caddyfile` — сделано: `{$DOMAIN}` → `reverse_proxy app:8080`, HSTS, `-Server`, из логов вырезаны `Authorization` и `Cookie`.
4. `deploy/.env.example` — сделано, комментарий к каждой переменной и команды генерации ключей.
5. `deploy/README.md` — сделано: сервер, SSH, ufw, Docker, DNS (серое облако), api_id, запуск, проверка, core, запасной вход по SSH, обновление, бэкап и ключи.
6. CI — сделано: job `worker-image` (ubuntu-latest): `docker build -f deploy/Dockerfile .` и `docker compose config`.
7. Проверка в среде — сделано (Docker поднят в сессии):
   - образ собирается (429 МБ); без ключа воркера и без ключа сессий — выход с текстом;
   - контейнер: `/healthz` → `ok` 200, `/admin/accounts` без ключа → пустой 404, с ключом → `[]`, `POST /mcp` `tools/list` с верным Host → 200; процесс под `worker`, `/data` — 700; `HEALTHCHECK` → `healthy`;
   - `docker compose -f deploy/compose.yaml up -d --build` целиком, через Caddy (на http, домен `tgw.test`): `/healthz` 200, `/mcp` без ключа 404, `ping` с ключом 200; ключа в логах Caddy нет;
   - `caddy validate` для Caddyfile — Valid; `docker compose config -q` — ок.

**Отклонения от спеки.**
- uv ставится `pip install uv==0.11.32`, а не `COPY --from=ghcr.io/astral-sh/uv`. Выбрал, потому что в этой среде ghcr закрыт, а PyPI нужен образу всё равно; на VPS работают оба. Для сборки здесь базовый образ подменялся локально (CA прокси сессии) — в репозиторий это не попало.
- Генерация ключа сессий — `openssl rand -base64 32` (те же 32 байта в base64, без Python на хосте); в `.env.example` корня — вариант на Python из спеки 002.
- `.gitignore` — `*.session.enc`.

**Проверки.** ruff format/check — чисто; mypy strict — 0; pytest — 181 passed. Docker — см. п. 7. CI на GitHub — job добавлен; пройдёт ли — видно после слияния ветки (CI запускается на push в main и на PR).

**Вопросы к архитектору.**
1. Вся цепочка А — в ветке `claude/nifty-volta-i8fm8f`: среда сессии не даёт пушить в main. `deploy/README.md` предполагает `git clone` main — сначала слить ветку.
2. Коды ошибок `/admin` вне контракта — вопрос 1 в логе 003.

**Предложения.**
- Образ 429 МБ; multi-stage (сборка с uv, рантайм только `.venv`) срежет ~50 МБ — не критично.
- `unattended-upgrades` на VPS и напоминание обновлять образ раз в месяц (`docker compose pull caddy`, `up -d --build`).
