# Этап 04. Staging views

Выполнять из корня репозитория после полного DQ. Исходный снимок raw должен оставаться неизменным с момента полного DQ. Не запускать одновременно с ingestion/другими тяжёлыми запросами. Данные и пароль не передаются внешним сервисам. Папка `data/` исключена из Git.

```powershell
.\.venv\Scripts\python.exe .\sql\quality\staging\run_staging.py --selftest
.\.venv\Scripts\python.exe .\sql\quality\staging\run_staging.py --apply --dq-run .\data\quality\20261210T080934_144406Z
```

`--apply` создаёт три обычных VIEW в базе analytics. Не выполняет INSERT, ALTER, DELETE, DROP или TRUNCATE; не перезаписывает существующие объекты. Предварительно проверяет итоговые DQ-статусы, подключение, технические ключи raw. Проверки read-only используют тот же HTTP runner и ограничения ресурсов (2 потока, 3 GiB на запрос, external group/sort 512 MiB). DDL выполняется через существующий ingestion HTTP helper. При частичном создании не повторять `--apply` и не удалять объекты: сохранить технический вывод; три CREATE VIEW не атомарны вместе. Если созданы все три представления и ошибка была в проверке, после устранения причины запускать:

```powershell
.\.venv\Scripts\python.exe .\sql\quality\staging\run_staging.py --verify-only --dq-run .\data\quality\20261210T080934_144406Z
```

Проверки: количество и непрерывность ключей, одна версия, совпадение версии raw/stg, timestamp round-trip, nullable поля, полное сравнение агрегатов доменов/массивов/кликов вне выдачи/ключа каталога с предыдущим DQ, точный Decimal price на каждой записи. Это проверка текущего снимка, а не криптографическое доказательство его неизменности; исходный DQ и SHA исходников проверены ранее. При изменении raw нужно повторить DQ. Автономный selftest не исполняет SQL.

## Схема и правила

- `stg_browsing`: `session_id_hash`, техническая пара, `server_timestamp_epoch_ms_raw`, `event_epoch_ms` (Nullable Int64), `event_timestamp` (Nullable DateTime64(3, UTC)), `timestamp_valid`, `event_type`, `product_action_raw`, `product_action_value` (Nullable String), `product_sku_hash_raw`, `product_sku` (Nullable String), `hashed_url_raw`, `page_hash` (Nullable String), `event_type_known`, `product_action_known`. Непустые значения сохраняются буквально. Известный action включает пустую строку как отсутствие действия; не означает товарное событие. Нет автоматической сортировки или дедупликации.
- `stg_search`: общие технические и временные поля, `query_vector_raw`, `product_skus_hash_raw`, `clicked_skus_hash_raw`, `product_skus_status`, `clicked_skus_status`, `product_skus`, `clicked_skus` (Array(String)), `repeated_result_skus`, `repeated_clicked_skus`, `lists_comparable`, `outside_result_skus`, `has_click_outside_results` (Nullable UInt8: NULL если сравнение невозможно). Повторы и порядок сохраняются; технически пустой массив при missing/invalid нельзя считать отсутствием кликов/результатов. Флаг сравнимости нужен и для outside_result_skus. Никаких rank и времени кликов.
- `stg_products`: `product_sku_hash`, техническая пара, `category_hash_raw`, `category_path` (Nullable String), `description_vector_raw`, `image_vector_raw`, `price_bucket_raw`, `price_bucket_value` (Nullable UInt8), `price_bucket_status`. SQL candidate использует Float64 как промежуточный тип только на проверенном снимке: полная сверка с точным Decimal исключает ошибочное округление на этом снимке. При новой версии данных повторная сверка обязательна. Векторы оставлены строками намеренно.
- VIEW не гарантируют порядок. Для аналитического порядка использовать event_epoch_ms и технический tie-break; равное время не доказывает последовательность. Для сессий сначала агрегировать по session ID, не соединять два сырых факта напрямую. UTC техническая шкала; календарь сдвинут авторами.

При успехе runner сохраняет рядом с уже существующим отчётом `data_quality.final.local.md`, `PROJECT_CONTEXT.final.local.md`, `staging_verification.json`. Не коммитить эти файлы и не отправлять их в облако. Исходный отчёт сохраняется. Локальный итог содержит фактические данные всех DQ проверок и политику для 15 REVIEW; диагностические выводы не считаются автоматически доказанными. Перед этапом 05 сохранить ограничения и оставшиеся вопросы в безопасной документации. Git-коммит после подтверждения PASS.
