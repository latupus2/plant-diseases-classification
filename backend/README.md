# ld-srv — API распознавания растений

Node.js (Express) сервис: пользователь шлёт фото листа (JPG), сервис валидирует его,
ставит в очередь на обработку и отдаёт `request_id` (UUID). Отдельный (внешний)
сервис обработки прогоняет модель и возвращает результат в брокер, а этот сервис
кладёт отчёт в кеш на **24 часа**, после чего клиент может получить результат по UUID.

## Архитектура

```
                POST /api/v1/predictions (jpg)
                                |
 Пользователь ------------------>|  [API Node.js / Express]
                GET /api/v1/predictions/:id <-----------|
                                |                        |
                    файл на диске (data/uploads/uuid.jpg)|
                                |                        |
                        LPUSH q:jobs                     |
                                v                        |
                       [ Redis ] = кеш + брокер          |
                    (pred:{uuid}, TTL 24h;               |
                      списки q:jobs / q:results)         |
                                ^                        |
                                | BRPOP q:results        |
                     [ Внешний сервис ]  --- BRPOP q:jobs, читает файл с диска
                       обработки (python)
```

Один Redis выполняет две роли (из Python всё то же самое через `redis-py`):

- **кеш**: ключ `pred:{uuid}` → JSON отчёта, TTL = `RESULT_TTL_HOURS` (24 ч);
- **брокер**: списки `q:jobs` (задачи) и `q:results` (результаты), плюс
  dead-letter `q:results:dead` для битых сообщений.

## Быстрый старт

```bash
# 1. Redis (кеш + брокер)
docker compose up -d redis
#    либо: docker run -d -p 6379:6379 redis:7-alpine

# 2. Сервис
cp .env.example .env        # при необходимости поправить
npm install
npm start                   # или: npm run dev (авто-перезапуск)
```

Проверка:

```bash
curl http://localhost:8081/health
curl http://localhost:8081/api/v1/model
curl http://localhost:8081/api/v1/classes
```

Тесты (нужен запущенный Redis): `npm test`.

## Эндпоинты

### `POST /api/v1/predictions` — отправить фото

`multipart/form-data`, поле `file` (JPG, квадратное; допустимые размеры —
`ALLOWED_SIZES`, по умолчанию `256x256, 512x512, 1024x1024` — список расширяется через `.env`).

```bash
curl -s -X POST http://localhost:8081/api/v1/predictions -F "file=@leaf.jpg"
```

`202 Accepted`:

```json
{
  "request_id": "5f6a7b8c-9d0e-4f1a-8b2c-3d4e5f6a7b8c",
  "status": "processing",
  "report_url": "/api/v1/predictions/5f6a7b8c-9d0e-4f1a-8b2c-3d4e5f6a7b8c"
}
```

Ошибки: `400` (не JPG, неподдерживаемый размер, файл больше лимита, нет поля `file`),
`503` (Redis/очереди временно недоступны).

Валидация: проверяются реальные размеры из JPEG-заголовка (SOF-маркер) и сигнатура
FFD8, а не `Content-Type`; файл на диск не пишется до успешной валидации.

### `GET /api/v1/predictions/:id` — отчёт по фото

Пока обрабатывается:

```json
{
  "request_id": "...",
  "status": "processing",
  "created_at": "2026-11-18T10:00:00.000Z",
  "width": 512,
  "height": 512
}
```

После результата (хранится 24 часа):

```json
{
  "request_id": "5f6a7b8c-9d0e-4f1a-8b2c-3d4e5f6a7b8c",
  "status": "completed",
  "model": { "name": "baseline", "version": "0.1.0" },
  "prediction": {
    "label": "tomato___late_blight",
    "crop": { "id": "tomato", "confidence": 0.99 },
    "condition": { "id": "late_blight", "is_healthy": false, "confidence": 0.93 },
    "confidence": 0.92
  },
  "top_k": [
    { "label": "tomato___late_blight", "confidence": 0.92 },
    { "label": "tomato___early_blight", "confidence": 0.05 },
    { "label": "potato___late_blight", "confidence": 0.02 }
  ],
  "inference_ms": 42,
  "created_at": "2026-11-18T10:00:00.000Z",
  "completed_at": "2026-11-18T10:00:03.120Z"
}
```

Статусы: `processing` → `completed` | `unsupported` | `failed`.
При `unsupported` — `prediction: null`, `top_k` может быть пустым.
`404` — неизвестный id **или** результат истёк (больше 24 ч).

### `GET /api/v1/model` — информация о модели

```json
{
  "name": "baseline",
  "version": "0.1.0",
  "input": {
    "formats": ["jpg"],
    "sizes": ["256x256", "512x512", "1024x1024"],
    "max_file_size_mb": 15
  },
  "result_ttl_hours": 24
}
```

### `GET /api/v1/classes` — справочник классов

Возвращает `config/classes.json` (версия, культуры, состояния/болезни с именами
EN/RU). Файл можно менять — изменения подхватываются на лету.

### `GET /health`

`200 {"status":"ok"}` / `503 {"status":"degraded","redis":"down"}`.

## Контракт очереди (для внешнего сервиса обработки)

Задача в `q:jobs` (JSON):

```json
{
  "request_id": "5f6a7b8c-9d0e-4f1a-8b2c-3d4e5f6a7b8c",
  "path": "/data/uploads/5f6a7b8c-9d0e-4f1a-8b2c-3d4e5f6a7b8c.jpg",
  "format": "jpg",
  "width": 512,
  "height": 512,
  "created_at": "2026-11-18T10:00:00.000Z"
}
```

Внешний сервис читает файл по `path` (общая файловая система/том), запускает модель
и кладёт результат в `q:results` (JSON):

```json
{
  "request_id": "5f6a7b8c-9d0e-4f1a-8b2c-3d4e5f6a7b8c",
  "status": "completed",
  "model": { "name": "baseline", "version": "0.1.0" },
  "prediction": {
    "label": "tomato___late_blight",
    "crop": { "id": "tomato", "confidence": 0.99 },
    "condition": { "id": "late_blight", "is_healthy": false, "confidence": 0.93 },
    "confidence": 0.92
  },
  "top_k": [{ "label": "tomato___late_blight", "confidence": 0.92 }],
  "inference_ms": 42,
  "error": null
}
```

`status`: `completed` (prediction обязателен), `unsupported` (prediction: null),
`failed` (поле `error` с текстом). Битые сообщения (не JSON, без `request_id`)
попадают в `q:results:dead`.

После получения результата сервис **удаляет файл с диска** и перезапускает TTL
отчёта (24 ч считаются с момента завершения, а не с загрузки).

### Пример на Python (redis-py)

```python
import json
import redis

r = redis.Redis.from_url("redis://localhost:6379/0")

# 1. Забрать задачу
item = r.brpop("q:jobs", timeout=0)          # -> [b'q:jobs', b'{...}']
job = json.loads(item[1])
image_path = job["path"]                     # читаем файл, гоняем модель...

# 2. Отправить результат
result = {
    "request_id": job["request_id"],
    "status": "completed",
    "model": {"name": "baseline", "version": "0.1.0"},
    "prediction": {
        "label": "tomato___late_blight",
        "crop": {"id": "tomato", "confidence": 0.99},
        "condition": {"id": "late_blight", "is_healthy": False, "confidence": 0.93},
        "confidence": 0.92,
    },
    "top_k": [{"label": "tomato___late_blight", "confidence": 0.92}],
    "inference_ms": 42,
}
r.lpush("q:results", json.dumps(result))
```

## Конфигурация (`.env`)

| Переменная                     | По умолчанию               | Описание                                  |
| ------------------------------ | -------------------------- | ----------------------------------------- |
| `PORT` / `HOST`                | `8081` / `0.0.0.0`         | Слушание API                              |
| `REDIS_URL`                    | `redis://localhost:6379/0` | Кеш + брокер                              |
| `QUEUE_JOBS`                   | `q:jobs`                   | Очередь задач для обработчика             |
| `QUEUE_RESULTS`                | `q:results`                | Очередь результатов                       |
| `QUEUE_DEAD_LETTER`            | `q:results:dead`           | Очередь битых сообщений                   |
| `UPLOAD_DIR`                   | `./data/uploads`           | Папка для картинок                        |
| `ALLOWED_SIZES`                | `256,512,1024`             | Допустимые размеры (можно добавить новые) |
| `MAX_FILE_MB`                  | `15`                       | Лимит размера загрузки                    |
| `RESULT_TTL_HOURS`             | `24`                       | TTL отчёта в кеше                         |
| `MODEL_NAME` / `MODEL_VERSION` | `baseline` / `0.1.0`       | Данные для `GET /api/v1/model`            |
| `CLASSES_FILE`                 | `./config/classes.json`    | Файл справочника классов                  |
| `LOG_LEVEL`                    | `info`                     | `debug` / `info` / `warn` / `error`       |

## Примечания

- Консьюмер `q:results` работает внутри процесса API (одна копия). При развёртывании
  нескольких копий API поднимайте консьюмер отдельно в своём процессе.
- Файлы, у которых результат так и не пришёл, чистятся фоном раз в час (старше TTL).
- Если Redis недоступен: API поднимается, но загрузка и чтение отчётов вернут `503`,
  пока соединение не восстановится (автореконнект с backoff).
