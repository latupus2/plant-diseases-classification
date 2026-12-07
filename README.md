# Классификация болезней растений по фото листа

**Версия:** 0.2 · **Компоненты:** ML, backend, frontend, worker, Triton

Рабочее название репозитория — `plant-diseases-classification`. Это полный монорепозиторий проекта: данные и DVC, обучение на PyTorch Lightning, эксперименты в MLflow, экспорт в ONNX/TensorRT, инференс через Triton Inference Server, Express API, Redis-worker и React-интерфейс.

## Постановка задачи

Разрабатывается система автоматической диагностики болезней растений по фотографии листа: пользователь загружает снимок листа (сделанный на телефон или веб-камеру), система классифицирует его по типу заболевания (или отмечает лист как здоровый) и выдаёт вероятность каждого класса. Задача актуальна для сельского хозяйства: ранняя диагностика заболеваний позволяет фермерам вовремя принять меры (обработка, карантин, замена культуры) и снизить потери урожая, при этом не у каждого фермера есть доступ к агроному — мобильное/веб-приложение с моделью может частично закрыть эту потребность.

В реализации модель решает две совместные задачи: определяет культуру (26 классов) и состояние/болезнь (137 классов), а итоговый ответ формируется как совместное распределение «культура × состояние». Это снижает число бессмысленных пар (например, болезнь томата на фото яблони) и даёт пользователю одновременно культуру, болезнь и уверенность.

## Формат входных и выходных данных

**Вход:** одно цветное RGB-изображение листа растения (JPEG/PNG), сделанное в полевых условиях — произвольного разрешения и освещения. Backend принимает квадратный JPEG одного из разрешённых размеров (`256×256`, `512×512`, `1024×1024`), после чего worker приводит изображение к `256×256`: короткая сторона масштабируется до 256, выполняется центральный кроп, нормализация статистиками ImageNet и формируется тензор `[3, 256, 256]`. EXIF-ориентация применяется при чтении файла.

**Выход:** вектор вероятностей по 137 классам, совместная вероятность культуры и состояния, `top_k` ближайших классов и служебные поля. Ответ API содержит `label` в формате `crop___condition`, `crop.id`, `condition.id`, `condition.is_healthy`, `confidence`, `warnings` и `inference_ms`. Если уверенность ниже порога, API возвращает `unsupported` — изображение не относится к известным культурам или слишком неинформативно.

## Метрики

Основная метрика — **macro F1-score** (усреднённая по классам, а не по объектам), так как датасет несбалансирован. Дополнительно отслеживаются accuracy, top-3 accuracy, accuracy по культуре, expected calibration error (ECE), confusion matrix и per-class F1, чтобы видеть, какие болезни модель путает между собой. Все графики обучения и тестирования сохраняются в `plots/` и логируются в MLflow.

## Валидация

Используется зафиксированный стратифицированный split `80/10/10` (`train/val/test`), построенный с учётом near-duplicate cluster: изображения одного растения/партии не должны одновременно попадать в train и test. Split хранится в `data/splits/split.csv` и версионируется через DVC, поэтому все запуски сравнимы между собой. Валидационная выборка используется для early stopping и выбора чекпоинта, тестовая — только для финальной оценки и отчёта.

Для устойчивости к дисбалансу применяются взвешенная сумма лоссов двух голов, label smoothing и аугментации (RandomResizedCrop, horizontal flip, rotation, ColorJitter). EMA-веса модели сохраняются в каждом чекпоинте и используются при валидации, экспорте и финальной оценке.

## Данные

Датасет: **137 классов, 26 культур, 42 343 изображения** (train 31 896 / val 5 228 / test 5 219). Метки классов берутся напрямую из имён папок в формате `crop___condition` и используются в нижнем регистре; отдельного слоя переименований нет. `classes.json` содержит 26 культур и 137 состояний с признаком `healthy`, а `manifest.csv` — путь, метку, сплит, культуру и состояние. Это подмножество полного датасета на 227 950 изображений; split получен фильтрацией исходного near-duplicate-сплита, поэтому изображения одного растения по-прежнему не пересекаются между train и test.

Основные риски — дисбаланс классов, шумная разметка и корреляция фона с классом; поэтому в отчётности есть per-class метрики и top-confusions, а split учитывает near-duplicates.

Данные и производные манифесты не коммитятся в Git: они отслеживаются DVC. `download_data()` внутри `train`/`infer` вызывает `dvc pull` через Python API, а при отсутствии DVC-remote использует архив, заданный через `PDC_DATASET_ARCHIVE` или `PDC_DATASET_ARCHIVE_URL`. Отдельная команда `pdc fetch-data` скачивает публичный архив, распаковывает его и наполняет локальный кэш DVC, после чего `dvc checkout` работает без remote.

## Моделирование

### Бейзлайн

Бейзлайном служит компактная CNN, обучаемая с нуля: несколько свёрточных блоков, global average pooling и линейный классификатор. Он показывает качество без transfer learning и без специальной борьбы с дисбалансом и задаёт нижнюю границу для сравнения с финальной моделью.

### Основная модель

Основная модель — **ResNet-50 two-head** с двумя головами:

- crop head: `GlobalAveragePooling(f4) → Dropout → Linear(2048, 26)`;
- condition head: `GeM(f3) ⊕ GlobalAveragePooling(f4) → LayerNorm(3072) → Dropout → Linear(3072, 137)`.

Веса инициализируются с ImageNet-чекпоинта (если задан `model.init_checkpoint`), затем fine-tuning идёт с AdamW, cosine-расписанием и label smoothing. Реализация совместима с reference-чекпоинтами и контрактом serving: на выходе две логит-матрицы, температуры `0.6703200460356393` (crop) и `0.8187307530779818` (condition), затем совместные вероятности и статус `ok/uncertain/unsupported`.

Обучение — PyTorch Lightning: `LightningModule`, `LightningDataModule`, `ModelCheckpoint`, `EarlyStopping`, `LearningRateMonitor`, EMA-callback и callback для графиков. Гиперпараметры и пути вынесены в Hydra-конфиги `configs/`.

## Внедрение

Модель разворачивается как веб-приложение с разделением на frontend, backend, worker и inference-сервер:

- **Frontend** — React SPA: загрузка/кроп фото, polling статуса, результат с топ-классами и предупреждениями, локальная история проверок.
- **Backend** — Express API: принимает multipart `file`, проверяет JPEG и размер, сохраняет файл, ставит задачу в Redis и отдаёт `202`; consumer переносит результат worker-а в Redis-отчёт.
- **Worker** — Python-процесс: читает `q:jobs`, вызывает Triton по HTTP, публикует результат в `q:results`, поддерживает retry/dead-letter и heartbeat.
- **Triton** — inference-сервер с ONNX CPU-конфигурацией по умолчанию и TensorRT GPU-override; model repository генерируется командой `pdc build-triton-repo`.
- **MLflow** — отдельный контейнер для трекинга экспериментов на `127.0.0.1:8080`; запускается отдельно от serving-стека, артефакты и графики также сохраняются в `plots/`.

Контракт API:

| Метод  | Путь                      | Ответ                                           |
| ------ | ------------------------- | ----------------------------------------------- |
| `POST` | `/api/v1/predictions`     | `202 {request_id, status, report_url}`          |
| `GET`  | `/api/v1/predictions/:id` | `processing / completed / unsupported / failed` |
| `GET`  | `/api/v1/model`           | имя, версия, форматы, размеры, TTL              |
| `GET`  | `/api/v1/classes`         | каталог `crops[]` и `conditions[]`              |

Порты по умолчанию: backend `8081`, MLflow `8080`, Triton `8000/8001/8002`, Redis `6379`, frontend dev `5173`, frontend prod `80`.

## Setup

Требования: Python `3.11–3.12`, Poetry `>=2.0`, Node.js `24+`, Docker, NVIDIA Container Toolkit — только для GPU-варианта TensorRT.

```bash
git clone <repository-url>
cd plant-diseases-classification

# Python-зависимости
# Poetry устанавливает зависимости в активное виртуальное окружение.
# Если активного окружения нет, Poetry создаст собственное окружение проекта
# (проверить: poetry env info).
poetry install

# Node-зависимости
cd backend && npm ci && cd ..
cd frontend && npm ci && cd ..

# Хуки
poetry run pre-commit install
```

Проверка качества:

```bash
poetry run pre-commit run -a
poetry run pytest -q
cd frontend && npm run check && cd ..
```

`backend` e2e-тест (`npm test`) требует доступный Redis на `localhost:6379` (`REDIS_URL`). Основной Docker Compose не публикует Redis на хост (он доступен только внутри docker-сети), поэтому для локальной проверки поднимите отдельный ephemeral Redis:

```bash
docker run --rm -d -p 6379:6379 --name pdc-redis-e2e redis:7-alpine
cd backend && npm test && cd ..
docker stop pdc-redis-e2e
```

### Данные и DVC

DVC-метаданные (`data/raw.dvc`, `data/splits.dvc`) лежат в репозитории, но default remote в `.dvc/config` — локальный путь `../../dvc-storage` (каталог вне репозитория). Он не попадает в Git и недоступен при обычном клоне с GitHub, поэтому `dvc pull` на свежем клоне сработает только там, где этот remote настроен.

Для свежего клона используйте архив датасета. Архив должен содержать и изображения, и frozen split:

```text
merged_dataset.zip
├── merged_dataset/<class>/<image>
└── splits/
    └── split.csv        # обязательный frozen split
```

Минимальный формат `split.csv` (пути относительны к корню датасета, `label` — в нижнем регистре):

| source | path | label | split | near_dup_cluster |
| --- | --- | --- | --- | --- |
| merged_dataset | Apple___black_rot/0001.jpg | apple___black_rot | train | 12 |
| merged_dataset | Apple___black_rot/0002.jpg | apple___black_rot | val | 12 |
| merged_dataset | Apple___black_rot/0003.jpg | apple___black_rot | test | 13 |

`pdc fetch-data` скачивает/распаковывает архив, устанавливает `data/raw/merged_dataset` и `data/splits/*`, затем добавляет raw в локальный DVC cache (`dvc add data/raw`):

```bash
poetry run pdc fetch-data \
  --url="https://drive.google.com/file/d/1XB1Lvx9HzjH0zy7P3p-XpaXLsnwXFBhR/view?usp=sharing" \
  --force

# уже скачанный локальный архив
poetry run pdc fetch-data \
  --archive=artifacts/downloads/merged_dataset.zip \
  --force

# если архив — подмножество текущего датасета, отфильтровать split
poetry run pdc fetch-data --archive=... --force --filter_split=True
```

После этого `prepare-data` проверяет целостность и собирает производные файлы (`data/splits/manifest.csv`, `data/classes/classes.json`, `data/splits/stats.json`) на основе frozen `split.csv`. Команда идемпотентна; `--force` перезаписывает производные файлы.

```bash
poetry run pdc prepare-data
```

Примечания:

- `dvc pull` используйте только если у вас есть доступ к актуальному DVC remote.
- `--force` при `fetch-data` не удаляет старый датасет безвозвратно: он переносится в `artifacts/backup/`. Если raw уже на месте, а не хватает только `splits/`, `fetch-data`/bootstrap дотянет split из архива без перезаписи картинок.
- `split.csv` обязателен: `prepare-data` не генерирует split, а использует frozen-версию.

## Train

Fast-режим — режим по умолчанию: по 24 изображения на класс для train и по 8 для val, 3 эпохи. Он нужен для быстрой проверки пайплайна; full-режим использует весь split и 30 эпох.

```bash
# MLflow-контейнер (отдельный compose-файл, отдельный volume)
docker compose -f deploy/docker-compose.mlflow.yml up -d
# UI: http://127.0.0.1:8080

# Быстрое обучение
poetry run pdc train --config_name=train/fast

# Полное обучение
poetry run pdc train --config_name=train/full
```

Опционально: любые параметры из Hydra-конфига можно переопределить прямо в команде (полезно для отладки/экспериментов, основной конфиг менять не обязательно):

```bash
poetry run pdc train --config_name=train/fast \
  trainer.max_epochs=1 data.max_images_per_class=8
```

`train` сам вызывает `download_data()`/DVC pull и `prepare-data`, если данных или манифеста нет. В MLflow логируются:

- все гиперпараметры и полный Hydra-конфиг;
- git commit ID и признак dirty-дерева;
- loss, accuracy, macro-F1, top-3, crop accuracy, ECE по эпохам;
- графики `training_loss_and_metrics.png`, `loss_curves.png`, `validation_metrics.png`, `learning_rate.png`;
- тестовые `confusion_matrix.png`, `reliability_diagram.png`, `per_class_f1.png`, `top_confusions.png`, `test_metrics.json`.

Чекпоинты: `artifacts/checkpoints/best.ckpt` (EMA-веса) и `last.ckpt`. Метаданные модели — `artifacts/model_metadata.json`.

Прерванное обучение можно продолжить с чекпоинта: Lightning восстановит веса, состояние оптимизатора, номер эпохи и EMA-веса. Чтобы сохранить непрерывную историю метрик и графиков, передайте id запуска MLflow:

```bash
poetry run pdc train --config_name=train/full \
  --resume=artifacts/checkpoints/last-v1.ckpt \
  --run_id=<mlflow-run-id>
```

Без `--run_id` создаётся новый MLflow run с тегом `resumed=true`; метрики до паузы в него не переносятся. Актуальный файл чекпоинта выбирается из `artifacts/checkpoints/` (`last*.ckpt` или лучший epoch-чекпоинт).

Оценка отдельно:

```bash
poetry run pdc evaluate --config_name=evaluate \
  checkpoint=artifacts/checkpoints/best.ckpt
```

## Production preparation

Пайплайн: `best.ckpt → ONNX → TensorRT (опционально) → Triton repository → Docker Compose`.

### ONNX

```bash
poetry run pdc export-onnx --config_name=export_onnx \
  checkpoint=artifacts/checkpoints/best.ckpt
# artifacts/onnx/model.onnx
```

Экспорт проверяет численное совпадение ONNX и PyTorch на одном батче; расхождения выше `atol/rtol` из конфига останавливают пайплайн.

### TensorRT

TensorRT-сборка выполняется `trtexec` локально либо в контейнере NVIDIA (нужен Docker с GPU):

```bash
poetry run pdc export-tensorrt --config_name=export_tensorrt
# artifacts/tensorrt/model.plan
```

Если `trtexec` не найден в `PATH`, команда запускает его в образе `nvcr.io/nvidia/tensorrt:25.01-py3` с `--gpus all`; путь внутри контейнера задаётся `export.docker_trtexec`, образ — `export.docker_image`. Точность (`fp16/fp32/int8`), профили batch и workspace задаются в `configs/export/tensorrt.yaml`. Версия TensorRT в контейнере должна совпадать с версией Triton (в репозитории — `25.01`).

### Triton repository

`pdc build-triton-repo` собирает model repository для Triton: `config.pbtxt`, версию модели (`1/model.onnx` или `1/model.plan`) и копию `classes.json`.

По умолчанию репозиторий собирается в `artifacts/triton_repo` (путь `paths.triton_repo_dir`). Для TensorRT можно собрать в тот же каталог или в отдельный — через `paths.triton_repo_dir=...`.

### Docker Compose

Выберите один вариант (поднимать оба одновременно не нужно).

#### Вариант A: ONNX / CPU (по умолчанию)

```bash
# 1. Собрать Triton repository (ONNX) в artifacts/triton_repo
poetry run pdc build-triton-repo --config_name=build_triton_repo

# 2. Подготовить env и поднять стек
cp deploy/.env.example deploy/.env
docker compose -f deploy/docker-compose.yml up --build
```

#### Вариант B: TensorRT / GPU

Требуется NVIDIA GPU + NVIDIA Container Toolkit. TensorRT plan должен быть собран под ту же версию TRT, что и образ Triton (`25.01`).

```bash
# 1. Собрать TensorRT model repository в отдельную папку
poetry run pdc build-triton-repo --config_name=build_triton_repo \
  triton=tensorrt paths.triton_repo_dir=artifacts/triton_repo_tensorrt

# 2. Указать этот репозиторий в deploy/.env
# TRITON_MODEL_REPOSITORY=../artifacts/triton_repo_tensorrt

# 3. Поднять стек с GPU-override для Triton
cp deploy/.env.example deploy/.env
# отредактируйте deploy/.env: TRITON_MODEL_REPOSITORY=../artifacts/triton_repo_tensorrt
docker compose -f deploy/docker-compose.yml -f deploy/docker-compose.gpu.yml up --build
```

Отличие от команды в варианте A: `triton=tensorrt` переключает backend на TensorRT, а `paths.triton_repo_dir=...` кладёт репозиторий в отдельную папку, чтобы не перезаписывать ONNX-репозиторий и чтобы `deploy/.env` явно указывал на нужный вариант.

Поднимаются пять контейнеров: Redis, Triton (`8000–8002`), API (`8081`), worker и UI (`80`). MLflow в этот стек не входит — он запускается отдельно:

```bash
docker compose -f deploy/docker-compose.mlflow.yml up -d
# UI: http://127.0.0.1:8080
```

Перед запуском должны существовать Triton model repository (путь из `TRITON_MODEL_REPOSITORY`, по умолчанию `../artifacts/triton_repo`), `data/classes/classes.json`; API/worker монтируют каталог классов, а worker — ещё и `artifacts/model_metadata.json` (только для чтения).

## Infer

### CLI

```bash
# Через Triton (по умолчанию)
poetry run pdc infer --config_name=infer/triton \
  image=path/to/leaf.jpg

# Через ONNX Runtime, без Triton
poetry run pdc infer --config_name=infer/onnx \
  image=path/to/leaf.jpg

# Быстрый smoke-test на первом изображении тестового split
poetry run pdc smoke-test
```

CLI печатает JSON с `status`, `label`, `crop_id`, `condition_id`, вероятностями `top_k`, `warnings` и `inference_ms`.

### Triton HTTP

```bash
curl -X POST http://127.0.0.1:8000/v2/models/plant_disease/infer \
  -H 'Content-Type: application/json' \
  -d '{"inputs":[{"name":"input","shape":[1,3,256,256],"datatype":"FP32","data":[...]}]}'
```

Клиентская обёртка находится в `plant_diseases_classification/inference/triton_backend.py`; она проверяет `is_server_live()` и `is_model_ready()` перед первым запросом.

### Web API

```bash
curl -F 'file=@leaf-512x512.jpg' http://127.0.0.1:8081/api/v1/predictions
# {"request_id":"...","status":"processing","report_url":"/api/v1/predictions/..."}

curl http://127.0.0.1:8081/api/v1/predictions/<request_id>
curl http://127.0.0.1:8081/api/v1/model
curl http://127.0.0.1:8081/api/v1/classes
```

Frontend в dev-режиме проксирует `/api` на `http://localhost:8081`:

```bash
cd frontend
npm run dev        # http://localhost:5173
npm run dev:mock   # MSW-моки без backend
```

### Worker

```bash
# Локально, с Triton на 127.0.0.1:8000
poetry run pdc serve-worker

# Один цикл (для отладки)
poetry run pdc serve-worker --once=true
```

Worker читает `q:jobs`, проверяет актуальность отчёта, вызывает Triton, публикует результат в `q:results`, повторяет до 3 раз и отправляет неисправимые задачи в dead-letter. Heartbeat доступен по ключу `worker:heartbeat`.

## Структура репозитория

```
configs/                         Hydra-конфиги (paths, data, model, trainer, export, triton, worker)
plant_diseases_classification/   ML-пакет
  data/                          DVC-загрузка, классы, манифест, transforms
  models/                        ResNet-50 two-head и LightningModule
  training/                      train/evaluate, EMA, метрики, графики, MLflow
  export/                        ONNX, TensorRT, Triton repository
  inference/                     препроцессинг, Triton/ONNX clients, Predictor
  worker/                        Redis queue, jobs, results, service
backend/                         Express API + Redis consumer
frontend/                        React SPA
deploy/                          Dockerfiles, compose, GPU override
data/                            DVC-метаданные и производные файлы (raw/splits/classes)
plots/                           графики обучения и тестов
tests/                           pytest
commands.py                      единая точка входа CLI (Fire + Hydra Compose API)
```

