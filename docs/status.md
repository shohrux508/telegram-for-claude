# Доска
_Обновлено 2026-12-03, архитектором (процесс v3)._

## В работе

## Ждёт
- **Владельца:** слить ветку `claude/nifty-volta-i8fm8f` в main (цепочка А целиком: 001–004; среда сессии не пушит в main). После слияния Б (005) и 009 свободны.
- **Архитектора:** ревью цепочки А — docs/log/2026-12-03_001_hosted_http.md, …_002_session_store.md, …_003_admin_login_api.md, …_004_worker_deploy.md (вопросы: коды ошибок `/admin` вне контракта — лог 003).
- **Владельца:** развернуть воркер по deploy/README.md, передать `TG_WORKER_URL` и `TG_WORKER_KEY` в core.

## Дальше
**А — Opus:** 001 hosted_http → 002 session_store → 003 admin_login_api → 004 worker_deploy → СТОП (владелец: VPS, DNS `tgw`, ключи, передать `TG_WORKER_URL` и `TG_WORKER_KEY` в core — по deploy/README.md)
**Б — Sonnet (High):** 005 tools_groups_topics (после 001 из А) → 006 tools_organize → 007 tools_media_polls → 008 tools_channels_bots → СТОП (архитектор: ревью)
**Отдельно (в любом окне):** 009 call_api — Opus (после 001 из А)
**Шлюз в core:** проект `apps/tg`, доска `shohrux508/core` → `apps/tg/docs/status.md`; строит против `docs/worker-api.md`, сквозная проверка — после СТОП А.

## Вопросы
- Где VPS: Европа (рядом с серверами Telegram) или Узбекистан. Владелец пока не выбрал (3 дек); нужно до СТОП цепочки А, на код не влияет.
