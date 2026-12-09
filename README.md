# Search Analytics

Самостоятельный портфельный проект для позиции Junior Product Analyst: исследование эффективности внутреннего товарного поиска интернет-магазина на данных Coveo SIGIR eCommerce 2021.

## Цель

Оценить использование поиска, связь поискового поведения с конверсией, выявить проблемные места пользовательского пути и сформулировать проверяемые гипотезы улучшения продукта. Планируемый результат: SQL-запросы, Python-анализ, аналитические витрины, BI-дашборд и отчёт. Проект не является коммерческим опытом.

## Статус

Этап 01: локальная инфраструктура настроена и технически проверена. ClickHouse запущен, доступ к исходным CSV проверен, данные тестовой таблицы сохранены после пересоздания контейнера. Исходные CSV пока не импортированы, метрики не рассчитаны. Следующий этап: исследование формата CSV. Подробный журнал в [docs/PROJECT_CONTEXT.md](docs/PROJECT_CONTEXT.md).

## Данные

Источник: [Coveo SIGIR eCommerce 2021](https://github.com/coveooss/SIGIR-ecom-data-challenge).

| Файл | Размер, ГиБ (приблизительно) |
|---|---:|
| `browsing_train.csv` | 5,936 |
| `search_train.csv` | 1,608 |
| `sku_to_content.csv` | 0,069 |

Общий объём около 7,6 ГиБ. Исходные файлы не входят в репозиторий. Перед публикацией производных результатов необходимо проверить лицензию и условия использования. Схема и содержимое файлов на этапе 01 не исследовались.

## Стек

- Docker Desktop / Docker Compose, ClickHouse 26.8.59.11, Git.
- Планируются SQL, Python (Pandas, SciPy), BI (предварительно DataLens; локальная альтернатива Metabase).
- Проверенное окружение: Windows x64, PowerShell 5.1, WSL 2, Docker Engine 29.10.1, Docker Compose v5.8.1, Git 2.42.0.windows.2.

## Локальный запуск

Нужны работающий Docker с Linux-контейнерами и Compose, Git и локальная копия трёх CSV, полученная согласно условиям источника. Команды приведены для PowerShell из корня репозитория. При первичном запуске на Windows проверьте свободное место на диске с хранилищем Docker.

1. Проверьте Docker:

   ```powershell
   docker --version
   docker compose version
   docker run --rm hello-world
   ```

2. Подготовьте `.env` из шаблона, только если локальный файл ещё не существует:

   ```powershell
   if (-not (Test-Path .env)) {
       Copy-Item .env.example .env
   }
   notepad .env
   ```

   Заполните `CLICKHOUSE_PASSWORD` уникальным случайным паролем (например, результатом `[guid]::NewGuid().ToString('N')`, полученным локально). Укажите `DATASET_PATH` как путь к каталогу, содержащему все три CSV. Для Windows можно использовать прямые слеши, например `D:/path/to/train`. Если используется значение `./data` из шаблона, предварительно создайте папку `data/` при её отсутствии и разместите в ней файлы. Существующий `.env` не перезаписывайте и пароль работающего экземпляра не меняйте без отдельной процедуры смены учётных данных. Не публикуйте `.env`.

3. Проверьте и запустите конфигурацию:

   ```powershell
   docker compose config --quiet
   # При коде выхода 0:
   docker compose pull
   docker compose up -d
   docker compose ps
   ```

   Контейнер `search-analytics-db` использует фиксированный образ `clickhouse/clickhouse-server:26.8.59.11`. Порты по умолчанию привязаны к localhost: HTTP 8123 и Native 9000. База `analytics`, пользователь `analyst` (значения по умолчанию в шаблоне). Данные и логи хранятся в named volumes, исходные CSV подключены read-only.

4. Проверьте доступность сервера (для стандартных портов):

   ```powershell
   (Invoke-WebRequest -Uri 'http://127.0.0.1:8123/ping' -UseBasicParsing).Content
   Test-NetConnection 127.0.0.1 -Port 9000
   docker compose exec clickhouse bash
   ```

   В Bash внутри контейнера:

   ```bash
   clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" --database "$CLICKHOUSE_DB"
   ```

   В SQL-клиенте:

   ```sql
   SELECT version();
   SELECT currentDatabase();
   SELECT currentUser();
   SELECT 1 AS connection_test;
   ```

   Ожидаемые результаты для исходной конфигурации: `26.8.59.11`, `analytics`, `analyst`, `1`. Выйдите из SQL-клиента и Bash командой `exit` в каждом.

5. Проверьте видимость файлов и режим подключения:

   ```powershell
   docker compose exec --user clickhouse clickhouse ls -lh /var/lib/clickhouse/user_files/coveo
   docker inspect search-analytics-db --format '{{range .Mounts}}{{println .Type .Name .Destination .RW}}{{end}}'
   ```

   Должны быть видны три CSV, а для bind mount значение RW должно быть false. Для постоянных volumes RW=true.

## Остановка и повторный запуск

```powershell
docker compose stop
docker compose start
```

`docker compose up -d --force-recreate` пересоздаёт контейнер, сохраняя named volumes. На исходном экземпляре это проверено тестовой таблицей `analytics._infra_persistence_check`: до и после пересоздания присутствовали три одинаковые искусственные записи. При новом развёртывании тестовая таблица не создаётся автоматически.

Не используйте `docker compose down -v`: эта команда удаляет постоянные volumes вместе с данными. Не выводите полную конфигурацию с подставленными секретами в публичные логи.

## Структура проекта

```text
search-analytics/
├── data/                 # локально, исключено из Git
├── sql/
│   ├── ingestion/
│   ├── quality/
│   ├── metrics/
│   └── marts/
├── notebooks/
├── dashboard/
├── reports/
├── docs/
│   └── PROJECT_CONTEXT.md
├── docker-compose.yml
├── .env.example
├── .gitignore
└── README.md
```

Пустые рабочие директории могут отсутствовать после клонирования, поскольку Git не отслеживает пустые папки. Создавайте их по мере необходимости. `requirements.txt` будет добавлен после определения Python-зависимостей.

## План анализа

1. Исследование формата CSV, схема загрузки и Data Quality / EDA.
2. Спецификация метрик поиска и конверсии, воронка и атрибуция.
3. Сегментация, статистический анализ и дизайн A/B-теста.
4. Аналитические витрины, BI-дашборд, отчёт и описание портфельного проекта.

Метрики и формулы будут определены после изучения реальных полей и гранулярности данных. Различия конверсий сессий с поиском и без него не будут интерпретироваться как причинный эффект.
