# MAX-bot: Caddy + Python + PostgreSQL в Docker

Стек для приёма вебхуков мессенджера MAX: Caddy с автоматическим HTTPS,
Python-бот (FastAPI) и PostgreSQL. Токен бота передаётся только в заголовке
`Authorization`, входящие вебхуки проверяются по `X-Max-Bot-Api-Secret`.

## Состав

```
docker-compose.yml       # caddy + bot + pg, наружу только 80/443
Caddyfile                # automatic HTTPS, /webhook -> bot:8000
bot/app.py               # POST /webhook (403 без секрета), GET /health, жизненный цикл
bot/config.py            # настройки из .env с проверкой при старте
bot/limits.py            # лимиты заявки (общие для логики и текстов)
bot/states.py            # состояния диалога
bot/phone.py             # нормализация телефонов и проверка контакта MAX
bot/events.py            # разбор обновлений MAX в нормализованный Event
bot/dispatcher.py        # фоновая обработка: очередь на пользователя, повтор после рестарта
bot/max_api.py           # клиент MAX API: таймауты, ретраи, лимиты скорости
bot/subscribe.py         # подписка на вебхук с параметром secret
bot/db/                  # слой БД: schema, users, conversations, orders, updates
bot/texts/               # тексты: prompts, screens, card, общие утилиты
bot/keyboards/           # inline-клавиатуры: base, options, screens
bot/handlers/            # сценарий диалога (Bot собран из миксинов)
bot/Dockerfile           # python:3.14-slim + CA Минцифры, запуск не от root
tests/                   # unittest: python -m unittest discover -s tests
scripts/install-ca.sh    # CA Минцифры в систему (для curl/host)
certs/*.crt              # russian_trusted_root_ca, russian_trusted_sub_ca
```

## Требования на сервере

Ubuntu 26.04, домен с `A`-записью на IP сервера (без домена — `sslip.io`),
открытые 80/tcp и 443/tcp+udp.

## Установка Docker (Ubuntu)

```bash
curl -fsSL https://get.docker.com | sh
systemctl enable --now docker
```

## 1. Сертификаты Минцифры РФ

```bash
sudo bash scripts/install-ca.sh
```

Сертификаты ложатся в `/usr/local/share/ca-certificates/*.crt` (скачаны с
`gu-st.ru`, официальное зеркало `gosuslugi.ru/crt`), затем выполняется
`update-ca-certificates`. Проверка без отключения SSL:

```bash
curl -sS -o /dev/null -w 'HTTP %{http_code}\n' https://platform-api2.max.ru/
python3 -c "import urllib.request as u; u.urlopen('https://platform-api2.max.ru/')"
```

Оба должны вернуть HTTP-ошибку (401/403), но **не** TLS-ошибку.
Внутри образа бота те же CA уже установлены (`update-ca-certificates` в Dockerfile).

## 2. Запуск стека

```bash
cp .env.example .env      # или взять готовый .env
docker compose up -d --build
docker compose ps
```

Caddy сам получит сертификат Let's Encrypt для `$DOMAIN`.
Проверка: `curl -I https://$DOMAIN/health` → `200`.

## 3. Подписка на вебхук

```bash
docker compose exec bot python subscribe.py
```

Отправляет `POST /subscriptions` с `url`, `secret` и `update_types`.
Секрет берётся из `MAX_WEBHOOK_SECRET` (`.env`), в `.env.example` — заглушка.

## 4. Проверка вебхука

```bash
# без секрета -> 403
curl -sS -o /dev/null -w '%{http_code}\n' -X POST https://$DOMAIN/webhook \
     -H 'Content-Type: application/json' -d '{"update_id":"t1","update_type":"bot_started"}'

# с секретом -> 200
curl -sS -w '\n%{http_code}\n' -X POST https://$DOMAIN/webhook \
     -H 'Content-Type: application/json' \
     -H "X-Max-Bot-Api-Secret: $MAX_WEBHOOK_SECRET" \
     -d '{"update_id":"t1","update_type":"bot_started"}'
```

## 5. Проверка базы (docker exec pg)

```bash
docker exec -it pg pg_isready -U maxbot -d maxbot
docker exec -it pg psql -U maxbot -d maxbot -c "\dt"
docker exec -it pg psql -U maxbot -d maxbot -c "select update_id, update_type, created_at from updates order by id desc limit 5;"
docker exec -it pg psql -U maxbot -d maxbot -c "select count(*) as users from bot_users;"
docker exec -it pg psql -U maxbot -d maxbot -c "select pg_size_pretty(pg_database_size('maxbot')) as db_size;"
docker exec -it pg psql -U maxbot -d maxbot -c "select update_type, count(*) from updates group by 1 order by 2 desc;"
```

## 6. Канал менеджеров (MANAGER_CHANNEL_ID)

`chat_id` канала MAX не отдаёт запросом, он приходит только в событии `bot_added`.

1. `docker compose exec bot python subscribe.py` (в подписке должен быть `bot_added`).
2. В MAX добавьте бота в канал администратором с правом публикации.
3. `docker compose logs bot | grep "бот добавлен"` покажет `chat_id`.
   То же из БД: `docker exec -it pg psql -U maxbot -d maxbot -c "select * from chats;"`
4. Впишите значение в `MANAGER_CHANNEL_ID` в `.env`, затем `docker compose up -d bot`.

## 7. Сценарий бота

| Шаг | Что видит клиент | Состояние в БД |
|---|---|---|
| `/start` | УТП и две кнопки: «⚡ Быстрая заявка», «🔍 Подбор по технике» | `idle` |
| Сразу текст или фото | бот показывает список запчастей с подсказкой и кнопками «Далее» / «Очистить список», параметры — следующим шагом | `parts` |
| Подбор по технике | тип → марка (для легковых не спрашивается) → VIN / кузов / серийный / модель и год → список | `tech_type` → `brand` → `ident_kind` → `ident_value` → `parts` |
| Список запчастей | подсказка «название + номер + количество» и пример; строки без букв/цифр бот не принимает | `parts` |
| Параметры | техника, **VIN / номер кузова (необязательно)**, срок, качество, плательщик переключаются кнопками с текущим значением + «Далее» | `params` |
| Город и контакт | город текстом, телефон кнопкой `request_contact` или текстом; если профиль уже есть — сразу проверка | `city` → `phone` |
| Проверка | сводка заявки: техника, VIN / номер кузова (если указан), первые позиции списка, фото, параметры, город, телефон. Кнопки «Отправить», «Изменить список», «VIN / номер кузова», «Город», «Телефон». Текст и фото на этом шаге тоже добавляются в заявку, сводка приходит заново | `review` |
| Финал | номер заявки и условия доставки; менеджер позвонит по указанному номеру; в канал уходит карточка с фото. Кнопка «🆕 Новая заявка» | черновик удаляется, состояние `idle` остаётся |

Особенности:
- любое сообщение клиента (текст, фото, контакт) снимает клавиатуру с прошлого экрана
  (`attachments=[]`), а актуальный экран с кнопками приходит новым сообщением вниз —
  так «Далее» всегда под последним ответом клиента;
- текст в состоянии с кнопками не ломает шаг: бот подсказывает и присылает рабочую
  клавиатуру новым сообщением ниже;
- строки без букв и цифр («+++», «1», эмодзи) и строки из одних приветствий
  или мата («тест», «привет», «пошёл на хуй») не попадают в заявку: бот показывает,
  что не разобрал, и просит название детали (список стоп-слов — `JUNK_WORDS`);
  вводимое значение VIN/кузова тоже проверяется;
- нажатие кнопки из старого сообщения игнорируется (проверка по `screen_mid`);
- текст и фото, отправленные на экране списка, параметров или на сводке, дополняют
  заявку (позиции и снимки), а обновлённый экран с кнопками приходит вниз чата;
- машина (VIN, номер кузова, серийный, модель и год) необязательна: в «Быстрой
  заявке» её можно добавить кнопкой «VIN / номер кузова» на параметрах или на сводке
  (сначала выбор способа, потом значение), в «Подборе по технике» бот спрашивает
  сам; отказ — кнопкой «Пропустить» (при введённом значении — «Убрать»); фото на
  этом шаге сохраняется в заявку, но номер с него не читается — бот просит текст;
- перед отправкой клиент видит сводку заявки и может исправить список, идентификатор
  или контакты — это защита от случайного «тест» и мусорных позиций;
- «Очистить список» спрашивает подтверждение: стираются и позиции, и фото;
- у заявки есть лимиты (50 позиций, 30 фото): если ввод не влез, бот предупреждает,
  а не отбрасывает молча;
- голосовые и видео на шаге города и телефона получают честный ответ «не принимаю»,
  а не «похоже, это не город»;
- после приёма заявки бот не бросает клиента без кнопок: остаётся одна кнопка
  «🆕 Новая заявка» (быстрая), начать следующую заявку можно кнопкой или текстом;
  полный «Подбор по технике» доступен из `/start`;
- если клиент уже оставлял заявку, город и телефон подставляются в сводку, а
  кнопки «Город» и «Телефон» позволяют их поменять;
- заявка сначала сохраняется в `orders`, потом уходит в канал. Если канал недоступен,
  клиент всё равно получает номер, а карточка уходит автоматически повтором (раз в час, 3 дня);
- отправляя телефон, клиент соглашается на обработку данных для расчёта заявки (`consent_at`).

## 8. Переменные `.env`

| Переменная | Назначение |
|---|---|
| `DOMAIN`, `PUBLIC_BASE_URL` | домен и адрес для подписки на вебхук |
| `MAX_BOT_TOKEN`, `MAX_API_BASE`, `MAX_WEBHOOK_PATH`, `MAX_WEBHOOK_SECRET` | доступ к Bot API и защита вебхука (секрет: `A-Z a-z 0-9 -`) |
| `MANAGER_CHANNEL_ID` | `chat_id` канала менеджеров (см. раздел 6) |
| `DELIVERY_IRKUTSK_RUB` | доставка до ТК по Иркутску, ₽ (по умолчанию 500) |
| `API_TIMEOUT_SEC`, `API_RETRIES` | таймаут и число повторов запросов к MAX |
| `DRAFT_TTL_HOURS`, `UPDATES_RETENTION_DAYS` | чистка черновиков и журнала событий |
| `JUNK_WORDS` | стоп-слова для позиций (приветствия, «тест», мат), через запятую; пусто = встроенный список |
| `LOG_LEVEL` | `DEBUG` / `INFO` / `WARNING` / `ERROR` |

## 9. Таблицы

- `bot_users` — профили: имя, телефон, город, плательщик, согласие;
- `conversations` — состояние диалога, черновик заявки, id активного экрана;
- `orders` — заявки: все поля подбора, фото (токены), срок, качество, статус доставки;
- `chats` — чаты и каналы, куда добавлен бот (для получения `MANAGER_CHANNEL_ID`);
- `updates` — журнал событий, дедупликация и повтор после рестарта.

`username` в MAX для пользователей не возвращается (только для ботов), поэтому
профиль и карточка заявки обходятся именем и `user_id`.

## 10. Тесты

```bash
python -m venv .venv
.venv/bin/pip install -r bot/requirements.txt ruff   # Windows: .venv\Scripts\pip
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/ruff check bot tests
```

## Локальный запуск (без TLS)

```bash
docker compose -f docker-compose.yml -f docker-compose.local.yml up -d --build pg bot
curl -i http://localhost:8000/health
docker compose -f docker-compose.yml -f docker-compose.local.yml down
```

## Смена домена

Одна строка в `.env`: `DOMAIN` и `PUBLIC_BASE_URL`. Затем
`docker compose up -d caddy && docker compose exec bot python subscribe.py`.
