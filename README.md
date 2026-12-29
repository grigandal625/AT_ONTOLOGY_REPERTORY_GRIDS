# AT_ONTOLOGY_REPERTORY_GRIDS

Компонент поддержки адаптивного метода репертуарных решёток (F_am / АМРР) подсистемы построения прикладных онтологий курсов/дисциплин.

Настройки типов вершин/связей, область матрицы и генерация связей учитывают
транзитивные импорты модели онтологии.

Компонент позволяет преподавателю-предметнику:
- вести глобальный список конструктов (отличительных признаков) с весами;
- работать с любой моделью онтологии (без требования курсовой совместимости и без дерева курса);
- настраивать для модели онтологии список типов вершин, оцениваемых в матрице, и необязательный тип иерархической связи;
- заполнять единую матрицу оценок `0–100` по вершинам выбранных типов онтологии;
- генерировать связи `R1`/`R2`/`R3` или произвольные типы связей модели онтологии по нормированному евклидову расстоянию и настраиваемым интервалам;
- просматривать и печатать матрицу и таблицу связей.

## Архитектура

Django 6 + `adrf` + `at_queue`, три БД через `DBRouter`:

| Alias | Назначение | Переменные окружения | SQLite по умолчанию |
|---|---|---|---|
| `default` | служебная БД Django и собственные модели F_am | `DB_ENGINE`, `DB_NAME`, `DB_USER`, `DB_PASS`, `DB_HOST`, `DB_PORT` | `at_ontology_repertory_grids.sqlite3` |
| `ontology` | общая онтологическая БД (`at_ontology`) | `ONTOLOGY_DB_*` | `at_ontology.sqlite3` |
| `structure` | БД настроек совместимости `AT_ONTOLOGY_STRUCTURE` | `STRUCTURE_DB_*` | `at_ontology_structure.sqlite3` |

Маршрутизация: `ontology`/`ontology_model` → `ontology`; `course_structure` → `structure`; `repertory_grids` и остальные → `default`.

Собственные модели (`default`):
- `RepertoryGrid` — одна матрица на онтологию (`ontology_id` unique), `generated_at`, `results_stale`;
- `Construct` — глобальный список конструктов компонента (`name` unique, `description`, `weight`);
- `ConstructScore` — оценка элемента по конструкту в матрице (`grid`, `construct`, `element_id`, `value`; unique `(grid, construct, element_id)`);
- `GeneratedGridLink` — метаданные сгенерированной связи и принадлежности к матрице (`source_element_id`, `target_element_id`, `relation_role`, `relationship_type_name`, `distance_percent`, `direction_uncertain`, `ontology_relationship_id`);
- `RepertoryGridModelSettings` — настройки по модели онтологии (`ontology_model_name` unique):
  - `vertex_type_names` JSON — непустой список имён типов вершин модели, по которым строятся строки матрицы;
  - `hierarchy_relationship_type_name` — необязательный тип иерархической связи модели (`null` — допустимы все пары выбранных вершин; задан — только пары из разных ветвей иерархии по этому типу связи);
  - `intervals` JSON — интервалы расстояния `[{"min", "max", "relationship_type_name"}]`.

Миграции: `0001_initial`, `0002_constructs_global_scores_grid`, `0003_full_ontology_grid`, `0004_single_matrix_per_ontology`, `0005_generated_link_relation_role`, `0006_repertorygridmodelsettings_hierarchy_relationship_type_name_and_more` (поля настроек типов вершин и иерархии; legacy-записи с пустым `vertex_type_names` считаются ненастроенными).

## Переменные окружения

Полный список — в `.env.sample`. Основные:
- БД: `DB_*`, `ONTOLOGY_DB_*`, `STRUCTURE_DB_*`;
- сервер: `AT_ONTOLOGY_REPERTORY_GRIDS_HOST`, `AT_ONTOLOGY_REPERTORY_GRIDS_PORT`, `SECRET_KEY`, `DEBUG`, `ALLOWED_HOSTS`, `CORS_ALLOW_ALL_ORIGINS`, `CORS_ALLOWED_ORIGINS`;
- фильтр списка онтологий по умолчанию: `AT_ONTOLOGY_REPERTORY_GRIDS_DEFAULT_MODELS` (имена моделей через запятую; пусто — все модели и онтологии);
- `at_queue`/RabbitMQ: `RABBITMQ_URL`, `RABBITMQ_HOST`, `RABBITMQ_PORT`, `RABBITMQ_LOGIN`, `RABBITMQ_PASSWORD`, `RABBITMQ_VHOST`, `RABBITMQ_SSL`.

CLI-аргументы (приоритет CLI > env > `.env` > defaults): `--server-host`, `--server-port`, `--url`, `--host`, `--port`, `--login`, `--password`, `--virtualhost`, `--ssl`.

## Запуск

Требования: Python 3.12, Poetry, RabbitMQ и запущенный `AT_USER_NG` (`AuthWorker`) для аутентификации.

```bash
poetry install
poetry run python -m at_ontology_repertory_grids
poetry run python -m at_ontology_repertory_grids call_command <command> [args]   # Django management-команда без запуска сервера
```

При запуске `__main__.py`:
- применяет миграции `default`, `ontology` и `course_structure` (в `structure`);
- загружает стандартные модели онтологий (`at_ontology.model_definitions.load_standard_models_if_missing()`);
- создаёт суперпользователя Django по `DJANGO_SUPERUSER_*` (`createsuperuser --no-input`); если переменные не заданы — fallback-создаёт временного суперпользователя `admin` / `1=qpALzm` (только для admin служебной БД);
- запускает uvicorn с ASGI-обёрткой и `at_queue`-компонентом `ATOntologyRepertoryGrids`.

## Алгоритм

1. **Элементы матрицы** — вершины (`Vertex`) онтологии выбранной модели, чьи типы входят в `RepertoryGridModelSettings.vertex_type_names`. Настройки для модели обязательны; без них операции с матрицей возвращают `409 model_settings_required`, а фронтенд показывает заглушку со ссылкой на `/settings`. Если сохранённые типы отсутствуют в модели — `409 model_settings_invalid`.
2. **Пары**:
   - если `hierarchy_relationship_type_name` задан — строится иерархия по связям этого типа среди выбранных вершин (pre-order, устойчиво к циклам/дубликатам), связи рассчитываются только для элементов из разных ветвей (ни один не является предком другого; общий корень допустим; соседние элементы одного родителя участвуют);
   - если `hierarchy_relationship_type_name` не задан (`null`) — допустимы все пары различных выбранных элементов (включая предок–потомок; пара элемента с самим собой исключается).
3. **Расстояние** — нормированное евклидово по выбранным конструктам: `d = sqrt(Σ (sA_k - sB_k)^2)`, `d_percent = d / sqrt(K)` (0–100).
4. **Тип связи** выбирается по интервалу `RepertoryGridModelSettings` для `d_percent` (границы `min <= d < max`, `d == 100` входит в последний интервал; промежутки не создают связь). Тип интервала — любой `RelationshipType` модели онтологии без обязательных свойств и артефактов (проверяется по типу и цепочке `derived_from`). Без сохранённых настроек модели операции с матрицей недоступны (`409 model_settings_required`); defaults для формы настроек возвращают `[0,30) → Agregation`, `[30,45) → Association`, `[45,100] → Weak`.
5. **Направление** — тестовая эвристика в отдельном слое `apps/repertory_grids/direction.py`: родителем считается элемент с большим взвешенным индексом `A(e) = Σ weight_k * s[e][k]` по выбранным конструктам; при равенстве используется детерминированный fallback по строковому UUID и выставляется `direction_uncertain = true`. Эвристика изолирована и может быть заменена без изменения БД/API/сервиса.
6. **Неполные оценки** — при отсутствии оценок для выбранных конструктов генерация возвращает 409 `{"code":"missing_scores","missing":[...],"missing_count":N}`; с `confirm_missing=true` пропуски заполняются `default_value` (по умолчанию 0, диапазон 0–100) и сохраняются в матрицу.
7. **Сохранение связей** — создаются `Relationship` в `ontology`-БД с именем `amrr_link_<8hex>`; повторная генерация согласует только связи, принадлежащие матрице (чужие `Relationship` не изменяются); при сбое созданные записи компенсируются, `generated_at` не обновляется, `results_stale=true`. Любые изменения конструктов/оценок выставляют `results_stale=true` без удаления связей.

## Права доступа

- Открытая онтология (`Ontology.user_id IS NULL`): чтение и запись доступны всем, включая анонимов.
- Личная онтология: чтение только владельцу (иначе 404), запись только владельцу (аноним → 401, другой пользователь → 404).
- Невалидный токен → 401; недоступность `AuthWorker` → 503.
- Глобальный список конструктов (`/api/constructs/`) доступен без привязки к онтологии/токену (чтение и CRUD).
- Мутации `RepertoryGridModelSettings` — только суперпользователю (`AuthWorker.me` → `is_superuser`): без токена 401, не-суперпользователь 403.

Токен передаётся заголовком `Authorization: Token <token>`; для `at_queue`-методов — параметром `auth_token`.

## HTTP API (`/api/`)

- `GET /api/ontology-models/` (+ `?compatible=true`), `@action`: `GET .../{id}/vertex-types/`, `/relationship-types/`, `/properties/?type_name=...`, `/selectable-relationship-types/` (типы связей модели без обязательных свойств/артефактов). `compatible/errors` остаются в ответе для справки, но `F_am` не ограничивает ими работу с онтологиями.
- `GET /api/ontologies/?models=...` → `{"public": [...], "personal": [...]}` (по умолчанию все онтологии всех моделей; при `models`/env-фильтре — только указанных; неизвестная модель → 400); каждый элемент содержит `ontology_model_name`, `settings_configured`, `elements_count` (без настроек — общее число вершин; без импортированной модели — `null`/`false`/`0`); `GET /api/ontologies/{id}/` — те же поля; `GET /api/ontologies/{id}/tree/` оставлен для обратной совместимости (фронтенд его не использует).
- `GET/POST /api/constructs/`; `GET/PATCH/DELETE /api/constructs/{id}/`.
- `GET/POST /api/repertory-grid-model-settings/`; `GET/PATCH/DELETE /api/repertory-grid-model-settings/{id}/`; `GET /api/repertory-grid-model-settings/defaults/?ontology_model_name=...` — `vertex_type_names` по умолчанию (имена типов элементов курса из `F_s`, иначе стандартные), `hierarchy_relationship_type_name: null`, `intervals`, `grids_count`. В ответах настроек есть `vertex_type_names`, `hierarchy_relationship_type_name`, read-only `grids_count`. При сохранении изменённого набора `vertex_type_names` (порядок не важен, сравнение через `sorted`) оценки вершин исключённых типов удаляются по всем матрицам модели, затронутые матрицы получают `results_stale=true` (связи не удаляются до повторной генерации).
- `GET /api/ontologies/{ontology_id}/grids/` — список (0 или 1 матрица); `POST .../grids/` — создать матрицу (409 если уже есть; 409 `model_settings_required`/`model_settings_invalid` при проблемах настроек); `GET/DELETE .../grids/{grid_id}/` — детали/удаление (DELETE оставлен в API, в UI кнопки удаления матрицы нет).
- `POST .../grids/{grid_id}/generate/` — тело (опционально) `{"construct_ids": [...], "confirm_missing": false, "default_value": 0}`; ответ `{"generated_at","construct_ids","links","pairs_total","links_count","skipped_pairs","missing_filled"}`. Все операции содержимого матрицы (`POST/GET grid`, `scores`, `generate`) требуют сохранённых настроек модели (`409 model_settings_required`) и валидных типов (`409 model_settings_invalid`).
- `GET .../grids/{grid_id}/links/` — сгенерированные связи матрицы.
- `GET/POST .../grids/{grid_id}/scores/` — список/пакетный upsert оценок (`{"scores":[...]}`); `DELETE .../scores/{score_id}/`.
- `/api/schema/`, `/api/swagger/`, `/api/redoc/` — OpenAPI/Swagger/Redoc.

Детали матрицы содержат `elements` (все элементы онтологии), `constructs` (все глобальные конструкты), `scores`, `links`, `generated_at`, `results_stale`.

## `at_queue`-компонент `ATOntologyRepertoryGrids`

Методы `@component_method` (async, JSON-сериализуемые, опциональный `auth_token`):
- `list_ontology_models(auth_token=None)`
- `list_ontologies(model_names=None, auth_token=None)`
- `get_course_structure(ontology_id, auth_token=None)`
- `list_grids(ontology_id, auth_token=None)`, `get_grid(ontology_id, grid_id, auth_token=None)`
- `create_grid(ontology_id, data, auth_token=None)`, `delete_grid(ontology_id, grid_id, auth_token=None)`
- `list_constructs(auth_token=None)`, `get_construct(construct_id, auth_token=None)`, `create_construct(data, auth_token=None)`, `update_construct(construct_id, data, auth_token=None)`, `delete_construct(construct_id, auth_token=None)`
- `save_scores(ontology_id, grid_id, data, auth_token=None)`
- `generate_links(ontology_id, grid_id, data=None, auth_token=None)`
- `get_generated_links(ontology_id, grid_id, auth_token=None)`

## Загрузка конструктов и оценок из legacy-БД

Management-команда `load_constructs_from_legacy_db` читает таблицы
`constructs` и `topic_constructs` legacy SQLite-базы и наполняет глобальные
конструкты и оценки матриц (`ConstructScore`) по вершинам онтологий с
`metadata.legacy_db_id` (типы `Competence` пропускаются; для целевых
онтологий при необходимости создаётся `RepertoryGrid`). Импорт идемпотентен:
существующие конструкты переиспользуются, оценки обновляются по уникальному
ключу `(grid, construct, element_id)`. Расчёт связей в эту команду не входит —
для него используется отдельная команда `generate_grid_links`.

```bash
poetry run python manage.py load_constructs_from_legacy_db \
  --db ../AT-ONTOLOGY/at_ontology/apps/ontology/tests/fixtures/legacy_db/development.sqlite3 \
  [--ontology <uuid-or-name> ...] \
  [--vertex-type-name <full-type-name> ...] \
  [--clear-scores]
```

- Без `--ontology` обрабатываются все онтологии; без `--vertex-type-name` —
  все вершины с `metadata.legacy_db_id`, кроме типов `Competence`.
- `--clear-scores` удаляет прежние оценки целевых матриц перед импортом.

## Расчёт связей

Management-команда `generate_grid_links` запускает расчёт связей для
репертуарных решёток и может загрузить настройки моделей
(`RepertoryGridModelSettings`) из JSON-файлов. Параметр `--settings-json`
множественный: можно передать несколько файлов (через пробел или повторяя
параметр); файл может содержать один объект настроек, список объектов для
нескольких моделей или словарь `{"<model-name>": {...}}`. Настройки из файлов
создаются, если отсутствуют в БД, и перезаписывают существующие — приоритет у
файлов.

```bash
poetry run python manage.py generate_grid_links \
  [--ontology <uuid-or-name> ...] \
  [--settings-json settings-course.json settings-normative.json] \
  [--confirm-missing] [--default-score 0] \
  [--user-id <id>]
```

Пример JSON-файла с настройками одной или нескольких моделей:

```json
[
  {
    "ontology_model_name": "applied-course-discipline-types-v20_12_2026",
    "vertex_type_names": [
      "CourceDiscipline.vertex_types.Section",
      "CourceDiscipline.vertex_types.Subsection",
      "CourceDiscipline.vertex_types.Topic",
      "CourceDiscipline.vertex_types.Subtopic"
    ],
    "hierarchy_relationship_type_name": "CourceDiscipline.relationship_types.Hierarchy",
    "intervals": [
      {"min": 0, "max": 30, "relationship_type_name": "CourceDiscipline.relationship_types.Agregation"},
      {"min": 30, "max": 45, "relationship_type_name": "CourceDiscipline.relationship_types.Association"},
      {"min": 45, "max": 100, "relationship_type_name": "CourceDiscipline.relationship_types.Weak"}
    ]
  }
]
```

- Без `--ontology` обрабатываются все онтологии с существующими решётками;
  для онтологии без решётки выводится ошибка.
- `--confirm-missing`/`--default-score` передаются в расчёт связей для
  заполнения пропущенных оценок.
- При ошибке расчёта по одной из онтологий остальные обрабатываются, команда
  завершается с ошибкой и перечисляет проблемные онтологии.

## Проверка

```bash
poetry run python manage.py check
poetry run python manage.py makemigrations --check --dry-run
poetry run python manage.py test
poetry build
```

В тестах мокируются `AuthWorker`; реальная интеграция с RabbitMQ/`AT_USER_NG` выполняется на стороне пользователя.

## Примечание

Эвристика определения направления связей — **тестовая версия**; см. `apps/repertory_grids/direction.py`.
