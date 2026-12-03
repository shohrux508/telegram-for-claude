# Доска
_Обновлено 2026-12-03, архитектором (процесс v3)._

## В работе
- **А — Opus:** 003 admin_login_api (001, 002 готовы; ветка `claude/nifty-volta-i8fm8f`, 3 дек)

## Ждёт

## Дальше
**А — Opus:** 001 hosted_http → 002 session_store → 003 admin_login_api → 004 worker_deploy → СТОП (владелец: VPS, DNS `tgw`, ключи, передать `TG_WORKER_URL` и `TG_WORKER_KEY` в core — по deploy/README.md)
**Б — Sonnet (High):** 005 tools_groups_topics (после 001 из А) → 006 tools_organize → 007 tools_media_polls → 008 tools_channels_bots → СТОП (архитектор: ревью)
**Отдельно (в любом окне):** 009 call_api — Opus (после 001 из А)
**Шлюз в core:** проект `apps/tg`, доска `shohrux508/core` → `apps/tg/docs/status.md`; строит против `docs/worker-api.md`, сквозная проверка — после СТОП А.

## Вопросы
- Где VPS: Европа (рядом с серверами Telegram) или Узбекистан. Владелец пока не выбрал (3 дек); нужно до СТОП цепочки А, на код не влияет.
