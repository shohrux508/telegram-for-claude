# Доска
_Обновлено 2026-12-01, архитектором (процесс v3)._

## В работе

## Ждёт

## Дальше
**А — Opus:** 001 hosted_http → 002 hosted_oauth_bot → 003 hosted_deploy → СТОП (владелец: VPS, домен, бот, вход по SSH, коннектор в Claude, проверка с телефона — по deploy/README.md)

## Вопросы
- Название: device_model сейчас «Telegram for Claude», а правила Telegram API (п. 2.3) запрещают слово Telegram в названии приложения, кроме «Unofficial Telegram …». То же — App title на my.telegram.org. а) «Unofficial Telegram for Claude», б) своё имя без Telegram, в) оставить. Предлагаю а: одна строка в accounts.py и название на my.telegram.org, установщик не переименовывать.
- Где VPS: Европа (рядом с серверами Telegram) или Узбекистан. Нужно до СТОП цепочки А, на код не влияет.
