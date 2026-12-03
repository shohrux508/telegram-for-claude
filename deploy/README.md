# Воркер на VPS — инструкция владельца

Воркер — `telegram-mcp serve-http` в Docker за Caddy (TLS). Ходит к нему только core (`apps/tg`),
контракт — `docs/worker-api.md`. Порт приложения наружу не открыт: снаружи видны только 80 и 443 Caddy.

## 1. Сервер
Ubuntu 24.04, 1 ГБ RAM хватает. Под root по SSH-ключу:

```bash
adduser --disabled-password --gecos "" deploy && usermod -aG sudo deploy
mkdir -p /home/deploy/.ssh && cp ~/.ssh/authorized_keys /home/deploy/.ssh/ && chown -R deploy:deploy /home/deploy/.ssh
```

Пароль для SSH выключить: в `/etc/ssh/sshd_config` — `PasswordAuthentication no`, `PermitRootLogin prohibit-password`, затем:

```bash
systemctl restart ssh
```

Файрвол:

```bash
ufw allow 22/tcp && ufw allow 80/tcp && ufw allow 443/tcp && ufw allow 443/udp && ufw --force enable
```

Docker:

```bash
curl -fsSL https://get.docker.com | sh && usermod -aG docker deploy
```

## 2. DNS
В Cloudflare у `shohruxbekyigitaliev.uz`: A-запись `tgw` → IP сервера, **прокси выключен (серое облако)**.
Отдельная запись `tgw` перекрывает общий `*` от core. С оранжевым облаком Caddy не получит сертификат.
Проверить: `dig +short tgw.shohruxbekyigitaliev.uz` → IP сервера.

## 3. Telegram API
https://my.telegram.org → API development tools → App title «Unofficial Telegram for Claude» →
взять `api_id` и `api_hash`.

## 4. Запуск
Под пользователем `deploy`:

```bash
git clone https://github.com/shohrux508/telegram-for-claude.git && cd telegram-for-claude
```

```bash
cp deploy/.env.example deploy/.env && chmod 600 deploy/.env
```

Ключи (каждую строку — в свою переменную `deploy/.env`):

```bash
echo "TELEGRAM_MCP_WORKER_KEY=$(openssl rand -hex 32)"
```

```bash
echo "TELEGRAM_MCP_SESSION_KEY=$(openssl rand -base64 32)"
```

Вписать в `deploy/.env` `TELEGRAM_API_ID`, `TELEGRAM_API_HASH` и оба ключа, затем:

```bash
docker compose -f deploy/compose.yaml up -d --build
```

## 5. Проверка

```bash
curl https://tgw.shohruxbekyigitaliev.uz/healthz
```

Ответ `ok`. Без ключа — пустой 404 (так и должно быть):

```bash
curl -i -X POST https://tgw.shohruxbekyigitaliev.uz/mcp
```

Логи: `docker compose -f deploy/compose.yaml logs -f app`.

## 6. Передать в core
В Railway у core: `TG_WORKER_URL=https://tgw.shohruxbekyigitaliev.uz`, `TG_WORKER_KEY` — то же значение,
что `TELEGRAM_MCP_WORKER_KEY`. Аккаунты добавляются из бота core (Mini App), не на сервере.

Запасной путь, если Mini App недоступна — вход по SSH (номер и код вводятся в терминал, не в чат):

```bash
docker compose -f deploy/compose.yaml run --rm app telegram-mcp login --account mama
```

## Обновление

```bash
git pull && docker compose -f deploy/compose.yaml up -d --build
```

## Бэкап и ключи
- Сессии — в томе `tgw_data` (`/data/sessions/*.session.enc`), зашифрованы `TELEGRAM_MCP_SESSION_KEY`.
- Том без ключа бесполезен, ключ без тома тоже. **Ключ хранить как пароль и отдельно от бэкапа тома.**
- Ключ потерян — сессии не расшифровать: все аккаунты входят заново через бота.
- `TELEGRAM_MCP_WORKER_KEY` утёк — сгенерировать новый, заменить в `deploy/.env` и в core, `up -d`.
- Архив переписки на воркере выключен всегда (T-08).
