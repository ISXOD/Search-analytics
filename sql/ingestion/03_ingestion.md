# Этап 03 | Потоковый raw-импорт Coveo

**Статус на 09.12.2026:** полный raw-импорт трёх CSV выполнен и повторно проверен. В `analytics.raw_products`, `analytics.raw_search`, `analytics.raw_browsing` находится 36 965 209 записей. Независимая сверка Python и ClickHouse `file(..., 'CSVWithNames')` совпала. Повторный полный запуск каждого файла завершился с `inserted=0`, `rejected=0`, `exact_roundtrip=true`.

Staging-таблицы в рамках этого runbook не создаются. Типизированный слой отложен до полного Data Quality и EDA на этапе 04.

## 1. Окружение и безопасность

- Запускать PowerShell из `D:\Nikita\search-analytics`.
- Python: `.\.venv\Scripts\python.exe`.
- Источники: `D:\Nikita\Dataset\train`.
- ClickHouse: `127.0.0.1:8123`, database `analytics`, user `analyst`.
- Пароль вводить только в интерактивном запросе. Не помещать пароль в аргументы команд, скрипты, логи или документацию; не отправлять `.env`.
- Исходные CSV подключены в контейнер read-only и не копируются в репозиторий.
- Не использовать Pandas/Excel для загрузки полного датасета.
- Не запускать два ingestion-процесса одновременно. Не выполнять сторонние INSERT/DDL для raw и служебных таблиц во время загрузки.

## 2. Состав файлов

- `01_create_raw_tables.sql` — DDL трёх постоянных raw-таблиц.
- `02_verify_raw_tables.sql` — проверка схемы и количества строк.
- `03_ingest_raw.py` — потоковый loader на Python stdlib.
- `03_ingestion.md` — этот runbook.
- `04_validate_pilot.py` — read-only probe преобразований на пилотных таблицах.

## 3. Схема raw-слоя

Все исходные колонки хранятся как `String`, включая пустые значения и текстовые массивы. Технические поля:

- `source_file_version String` — SHA-256 исходного CSV.
- `source_row_number UInt64` — номер логической CSV-записи, начиная с 1, без заголовка.

Все таблицы используют `MergeTree ORDER BY (source_file_version, source_row_number)`, без `PARTITION BY`. `ORDER BY` не обеспечивает уникальность; отсутствие дублей контролирует loader и проверяется отдельным SQL.

| Таблица | Исходные поля в точном порядке | Всего колонок |
|---|---|---:|
| `raw_browsing` | `session_id_hash`, `event_type`, `product_action`, `product_sku_hash`, `server_timestamp_epoch_ms`, `hashed_url` | 8 |
| `raw_search` | `session_id_hash`, `query_vector`, `clicked_skus_hash`, `product_skus_hash`, `server_timestamp_epoch_ms` | 7 |
| `raw_products` | `product_sku_hash`, `description_vector`, `category_hash`, `image_vector`, `price_bucket` | 7 |

## 4. Принцип загрузки и защиты

1. Loader вычисляет SHA-256 файла и проверяет, что исходный файл не изменился во время работы.
2. Строго читает CSV через Python `csv.reader`: UTF-8 strict, `newline=''`, comma delimiter, quotechar `"`, `doublequote=True`, `strict=True`; сверяет заголовок и ширину каждой логической записи.
3. Назначает стабильную пару `(source_file_version, source_row_number)`.
4. Формирует батчи до 25 000 записей и 16 MiB; предел одного поля — 8 MiB.
5. Отправляет `JSONEachRow` по HTTP на `127.0.0.1:8123` с `async_insert=0`, `max_memory_usage=2 GiB`, `max_threads=2`, `max_insert_threads=1`, `input_format_allow_errors_num=0`, `input_format_allow_errors_ratio=0`.
6. Сверяет каждый вставленный батч обратным чтением из ClickHouse (`exact round-trip`). Неизвестные/пустые бизнес-значения сохраняются как исходный текст; ошибочные записи не пропускаются.
7. В режиме `full` данные сначала попадают во вспомогательную `_load_raw_*`. После полного совпадения количества, стабильности исходника и повторного SHA-256 выполняется `EXCHANGE TABLES` между подготовительной и пустой raw-таблицей. Обмен атомарен для одной пары таблиц, но не является общей транзакцией для трёх CSV.
8. При повторном запуске опубликованная raw-таблица полностью сверяется с источником; `INSERT` не выполняется, если данные уже соответствуют файлу.

`data/ingestion.lock` блокирует параллельный запуск этого loader из данного репозитория. Это локальная блокировка, не распределённая и не защищающая от сторонних SQL-клиентов. При HTTP-ошибке с неизвестным результатом автоматический retry не выполняется, lock сохраняется. Сначала проверить процессы/запросы ClickHouse и таблицы; снимать lock вручную только после подтверждения, что прежний процесс и серверные запросы завершились. Не удалять таблицы и не выполнять `DROP`/`TRUNCATE` как стандартный способ восстановления.

Отдельная quarantine-таблица не реализована. При ошибке парсинга, ширины, точного round-trip или смене исходного файла импорт останавливается; строки не отбрасываются молча. Исходный CSV остаётся источником проблемной записи. Не отправлять в чат фрагменты логов ClickHouse, которые могут содержать исходные значения.

## 5. Команды воспроизведения

Из корня репозитория:

### 5.1. Автономный selftest

```powershell
.\.venv\Scripts\python.exe .\sql\ingestion\03_ingest_raw.py --mode selftest
```

Ожидается `selftest_passed`, 4 синтетические записи. Этот режим не проверяет соединение с сервером (`server_tested=false`).

### 5.2. Пилотные загрузки

```powershell
.\.venv\Scripts\python.exe .\sql\ingestion\03_ingest_raw.py --mode pilot --file products --root "D:\Nikita\Dataset\train"
.\.venv\Scripts\python.exe .\sql\ingestion\03_ingest_raw.py --mode pilot --file search --root "D:\Nikita\Dataset\train"
.\.venv\Scripts\python.exe .\sql\ingestion\03_ingest_raw.py --mode pilot --file browsing --root "D:\Nikita\Dataset\train"
```

Пилот по умолчанию ограничен 1 000 логических записей и использует `_pilot_raw_*`. Он вычисляет SHA-256 всего файла, но загружает только префикс. Повтор пилота должен дать `inserted=0` и `exact_roundtrip=true`.

### 5.3. Полный независимый проход Python-парсером

```powershell
.\.venv\Scripts\python.exe .\sql\ingestion\03_ingest_raw.py --mode count --root "D:\Nikita\Dataset\train"
```

Режим `count` не подключается к ClickHouse и не вставляет данные. Он делает отдельный полный проход строгим Python CSV-парсером. Это независимый проход относительно вставки, но не независимая реализация CSV-парсера.

### 5.4. Независимый подсчёт ClickHouse

CSV доступны в контейнере под `user_files_path` как `coveo/<filename>`. Использовать `file(..., 'CSVWithNames', structure)` с явной структурой колонок и `input_format_allow_errors_num=0`, `input_format_allow_errors_ratio=0`. Примеры запросов (выполнять в ClickHouse):

```sql
SELECT count()
FROM file('coveo/sku_to_content.csv', 'CSVWithNames',
    'product_sku_hash String, description_vector String, category_hash String, image_vector String, price_bucket String')
SETTINGS max_threads=2, max_memory_usage=2147483648,
    input_format_allow_errors_num=0, input_format_allow_errors_ratio=0;

SELECT count()
FROM file('coveo/search_train.csv', 'CSVWithNames',
    'session_id_hash String, query_vector String, clicked_skus_hash String, product_skus_hash String, server_timestamp_epoch_ms String')
SETTINGS max_threads=2, max_memory_usage=2147483648,
    input_format_allow_errors_num=0, input_format_allow_errors_ratio=0;

SELECT count()
FROM file('coveo/browsing_train.csv', 'CSVWithNames',
    'session_id_hash String, event_type String, product_action String, product_sku_hash String, server_timestamp_epoch_ms String, hashed_url String')
SETTINGS max_threads=2, max_memory_usage=2147483648,
    input_format_allow_errors_num=0, input_format_allow_errors_ratio=0;
```

Контрольные результаты на 09.12.2026:

| Файл | `count()` |
|---|---:|
| `coveo/sku_to_content.csv` | 66 386 |
| `coveo/search_train.csv` | 819 516 |
| `coveo/browsing_train.csv` | 36 079 307 |

### 5.5. Полные загрузки (выполнять последовательно)

```powershell
.\.venv\Scripts\python.exe .\sql\ingestion\03_ingest_raw.py --mode full --file products --root "D:\Nikita\Dataset\train"
.\.venv\Scripts\python.exe .\sql\ingestion\03_ingest_raw.py --mode full --file search --root "D:\Nikita\Dataset\train"
.\.venv\Scripts\python.exe .\sql\ingestion\03_ingest_raw.py --mode full --file browsing --root "D:\Nikita\Dataset\train"
```

Ожидаемые итоговые значения:

| Файл | `csv_records` = `rows` | `rejected` |
|---|---:|---:|
| products | 66 386 | 0 |
| search | 819 516 | 0 |
| browsing | 36 079 307 | 0 |

Успех подтверждается только реальным выводом `status=verified`, `exact_roundtrip=true`, а затем `status=completed`.

### 5.6. Повторная проверка идемпотентности

Повторить каждую из трёх команд `--mode full` по отдельности. Для уже опубликованных таблиц ожидается исходное количество `existing`, `inserted=0`, `rejected=0`, `exact_roundtrip=true`, без изменения количества строк. Это было фактически подтверждено 09.12.2026 для всех трёх файлов.

## 6. Проверочные SQL-запросы

### Схема и количество строк

```sql
SELECT name, engine, sorting_key, partition_key, total_rows
FROM system.tables
WHERE database = 'analytics'
  AND name IN ('raw_browsing', 'raw_search', 'raw_products')
ORDER BY name;

SELECT 'raw_products' AS table_name, count() AS rows FROM analytics.raw_products
UNION ALL
SELECT 'raw_search', count() FROM analytics.raw_search
UNION ALL
SELECT 'raw_browsing', count() FROM analytics.raw_browsing;
```

### Технические ключи

```sql
SELECT
    'raw_products' AS table_name,
    count() AS rows,
    uniqExact(source_row_number) AS unique_rows,
    uniqExact(source_file_version) AS file_versions,
    min(source_row_number) AS min_row,
    max(source_row_number) AS max_row
FROM analytics.raw_products
UNION ALL
SELECT 'raw_search', count(), uniqExact(source_row_number),
       uniqExact(source_file_version), min(source_row_number), max(source_row_number)
FROM analytics.raw_search
UNION ALL
SELECT 'raw_browsing', count(), uniqExact(source_row_number),
       uniqExact(source_file_version), min(source_row_number), max(source_row_number)
FROM analytics.raw_browsing
SETTINGS max_threads=2, max_memory_usage=3221225472;
```

Ожидается `rows=unique_rows`, `file_versions=1`, `min_row=1`, `max_row=rows` для каждой таблицы.

### Физические размеры активных частей

```sql
SELECT
    `table`,
    total_rows,
    active_parts,
    total_bytes,
    formatReadableSize(total_bytes) AS readable_size
FROM
(
    SELECT
        `table`,
        sum(rows) AS total_rows,
        count() AS active_parts,
        sum(bytes_on_disk) AS total_bytes
    FROM system.parts
    WHERE database = 'analytics' AND active
    GROUP BY `table`
)
ORDER BY `table`;
```

Использовать подзапрос и отдельный алиас `total_bytes`, чтобы не столкнуться с конфликтом алиаса `bytes_on_disk`.

## 7. Фактический результат 09.12.2026

| Таблица | Записей | Первый импорт | Повторный full | `system.parts` bytes | Active parts |
|---|---:|---:|---:|---:|---:|
| `raw_products` | 66 386 | 12,48 с | 4,69 с, inserted=0 | 59 055 465 | 1 |
| `raw_search` | 819 516 | 348,11 с | 100,12 с, inserted=0 | 1 232 444 639 | 10 |
| `raw_browsing` | 36 079 307 | 1 093,08 с | 940,67 с, inserted=0 | 2 153 808 206 | 10 |
| **Итого** | **36 965 209** | | | **3 445 308 310 (~3,21 GiB)** | **21** |

Для всех трёх первых импортов и повторных проверок `rejected=0`, `exact_roundtrip=true`. Размер `raw_products` в первом отчёте загрузчика был 59 141 933 байта; более поздний `system.parts` показал 59 055 465 байт после фонового merge. Размеры и число частей могут меняться.

После полного импорта `system.tables` показывал 10 объектов: три `raw_*`, три пустых `_load_raw_*`, три `_pilot_raw_*` по 1 000 записей и `_infra_persistence_check` с 3 тестовыми записями. Ничего из этого автоматически не удалять.

## 8. Сбой и восстановление

На первом пилоте произошёл HTTP 403 / ClickHouse code 516 (аутентификация). В момент диагностики активных Python-процессов и запросов `coveo_ingest_*` не было, три raw-таблицы оставались пустыми; loader сохранил lock и не выполнил автоматический retry. После восстановления HTTP-аутентификации пилотные и полные импорты прошли.

Если повторится сбой:

1. Не запускать loader повторно и не удалять lock сразу.
2. Проверить процессы Python в Windows и `system.processes` в ClickHouse по `query_id` с префиксом `coveo_ingest_`.
3. Проверить `system.tables`, `system.parts` и количество строк raw/_load/_pilot таблиц.
4. Установить причину и убедиться, что старый процесс и серверные запросы завершились.
5. Только после этого вручную снять/переименовать lock по согласованной процедуре; не выполнять `DROP`/`TRUNCATE`.
6. Повторить ту же команду. Loader сверит уже имеющийся префикс с CSV и добавит только недостающий хвост во вспомогательную таблицу; несовпадение или другая версия исходника приводит к остановке.

Не вставлять пароль в командную строку. Пароль ранее был случайно раскрыт в командном выводе/переписке; ротация была рекомендована, но подтверждение не зафиксировано. Если он всё ещё не заменён, заменить.

## 9. Границы этапа

- Этап 03 завершён для raw-слоя; продуктовые метрики не рассчитывались.
- Пилотный conversion probe проверил только первые 1 000 записей каждого файла. Полная валидация массивов, timestamps, price bucket, доменов и связей ещё не выполнена.
- Staging `stg_*` не создан; сначала выполнить полное DQ/EDA и только затем утвердить типизированные таблицы и политику invalid/quarantine.
- Публикация реальных строк, выгрузок, агрегатов и облачная передача данных не разрешены без отдельного письменного уточнения у Coveo.
