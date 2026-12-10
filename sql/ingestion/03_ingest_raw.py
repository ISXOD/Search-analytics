"""Local, single-writer Coveo raw ingestion. No data or credentials in stdout.
Python 3.13 stdlib. Run from repository root; see 03_ingestion.md.
"""
import argparse
import base64
import csv
import getpass
import hashlib
import http.client
import itertools
import json
import os
import re
import sys
import tempfile
import time
import uuid
from pathlib import Path
from urllib.parse import urlencode

FILES = {
    'products': ('sku_to_content.csv', 'raw_products', 'product_sku_hash description_vector category_hash image_vector price_bucket'.split()),
    'search': ('search_train.csv', 'raw_search', 'session_id_hash query_vector clicked_skus_hash product_skus_hash server_timestamp_epoch_ms'.split()),
    'browsing': ('browsing_train.csv', 'raw_browsing', 'session_id_hash event_type product_action product_sku_hash server_timestamp_epoch_ms hashed_url'.split()),
}
TECH = ['source_file_version', 'source_row_number']
DB = 'analytics'
BATCH_ROWS = 25_000
BATCH_BYTES = 16 * 1024**2
csv.field_size_limit(8 * 1024**2)

class Stop(Exception):
    pass

def emit(**fields):
    print(json.dumps(fields, ensure_ascii=True), flush=True)

def signature(path):
    s = path.stat()
    return (s.st_size, s.st_mtime_ns, s.st_ctime_ns)

def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()

def records(path, columns, limit=None):
    number = 0
    try:
        with path.open('r', encoding='utf-8', errors='strict', newline='') as f:
            reader = csv.reader(f, delimiter=',', quotechar='"', doublequote=True, strict=True)
            if next(reader, None) != columns:
                raise Stop('header mismatch')
            for row in itertools.islice(reader, limit):
                number += 1
                if len(row) != len(columns):
                    raise Stop(f'width mismatch at logical record {number}; physical line {reader.line_num}')
                yield row
    except (UnicodeError, csv.Error) as exc:
        raise Stop(f'{type(exc).__name__} near logical record {number+1}; no rows skipped') from None

def count_records(path, columns, limit=None):
    # Separate complete parser pass, independent from INSERT loop; same CSV dialect/parser.
    return sum(1 for _ in records(path, columns, limit))

def encode(row, columns, version, number):
    return (json.dumps(dict(zip(columns + TECH, row + [version, number])),
                       ensure_ascii=False, separators=(',', ':'), allow_nan=False) + '\n').encode('utf-8')

def batches(path, columns, version, limit=None):
    payload = bytearray()
    rows = []
    for number, row in enumerate(records(path, columns, limit), 1):
        line = encode(row, columns, version, number)
        if len(line) > BATCH_BYTES:
            raise Stop(f'logical record {number} exceeds batch byte limit')
        if rows and (len(rows) >= BATCH_ROWS or len(payload) + len(line) > BATCH_BYTES):
            yield rows, bytes(payload)
            rows, payload = [], bytearray()
        rows.append(row + [version, number])
        payload.extend(line)
    if rows:
        yield rows, bytes(payload)

class CH:
    def __init__(self, password, port):
        self.port = port
        self.auth = 'Basic ' + base64.b64encode(('analyst:' + password).encode('utf-8')).decode('ascii')
    def request(self, sql, data=b''):
        qid = 'coveo_ingest_' + uuid.uuid4().hex
        settings = {'database': DB, 'query_id': qid, 'wait_end_of_query': 1,
                    'async_insert': 0, 'max_memory_usage': 2 * 1024**3,
                    'max_threads': 2, 'max_insert_threads': 1,
                    'input_format_allow_errors_num': 0, 'input_format_allow_errors_ratio': 0,
                    'input_format_skip_unknown_fields': 0}
        # Put SQL in request body (not URL); no proxy or redirect; no automatic retry.
        con = http.client.HTTPConnection('127.0.0.1', self.port, timeout=600)
        try:
            con.request('POST', '/?' + urlencode(settings), body=sql.encode('utf-8') + b'\n' + data,
                        headers={'Authorization': self.auth, 'Content-Type': 'application/octet-stream'})
            res = con.getresponse()
            body = res.read(64 * 1024**2 + 1)
            if len(body) > 64 * 1024**2:
                raise Stop(f'response too large; query_id={qid}')
            if res.status != 200 or res.getheader('X-ClickHouse-Exception-Code'):
                code = res.getheader('X-ClickHouse-Exception-Code')
                if not code:
                    m = re.search(rb'Code: (\d+)', body[:256])
                    code = m.group(1).decode() if m else 'unknown'
                raise Stop(f'HTTP {res.status}; ClickHouse code={code}; query_id={qid}')
            return body
        except (OSError, http.client.HTTPException) as exc:
            raise Stop(f'{type(exc).__name__}; result may be unknown; query_id={qid}; no retry') from None
        finally:
            con.close()
    def select(self, sql):
        body = self.request(sql + ' FORMAT JSONCompactEachRow')
        try:
            return [json.loads(line) for line in body.split(b'\n') if line]
        except (ValueError, UnicodeError):
            raise Stop('invalid SELECT response; no retry') from None
    def execute(self, sql, data=b''):
        if self.request(sql, data).strip():
            raise Stop('unexpected nonempty response to command; no retry')

def table_exists(ch, table):
    return bool(int(ch.select(f"SELECT count() FROM system.tables WHERE database='{DB}' AND name='{table}'")[0][0]))

def check_schema(ch, table, columns):
    actual = ch.select(f"SELECT name,type,default_kind FROM system.columns WHERE database='{DB}' AND table='{table}' ORDER BY position")
    expected = [[c, 'UInt64' if c == TECH[-1] else 'String', ''] for c in columns + TECH]
    meta = ch.select(f"SELECT engine,sorting_key,partition_key FROM system.tables WHERE database='{DB}' AND name='{table}'")
    if actual != expected or meta != [['MergeTree', 'source_file_version, source_row_number', '']]:
        raise Stop(f'{table}: schema mismatch')

def count_prefix(ch, table, version, expected):
    n, lo, hi, wrong = map(int, ch.select(f"SELECT count(),min(source_row_number),max(source_row_number),countIf(source_file_version != '{version}') FROM {DB}.{table}")[0])
    if wrong or n > expected or (n and (lo != 1 or hi != n)):
        raise Stop(f'{table}: invalid prefix, wrong version or excess records; no changes made by this check')
    return n

def verify_batch(ch, table, columns, version, rows):
    if not rows:
        return
    start, end = rows[0][-1], rows[-1][-1]
    names = ','.join(columns + TECH)
    got = ch.select(f"SELECT {names} FROM {DB}.{table} WHERE source_file_version='{version}' AND source_row_number BETWEEN {start} AND {end} ORDER BY source_row_number LIMIT {len(rows)+1}")
    for r in got:
        r[-1] = int(r[-1])
    if got != rows:
        raise Stop(f'{table}: exact round-trip mismatch in logical range {start}..{end}; no data discarded')

def load_one(ch, root, key, mode, limit):
    filename, raw, cols = FILES[key]
    path = root / filename
    started = time.monotonic()
    sig = signature(path)
    emit(file=filename, status='fingerprinting')
    version = digest(path)
    expected = count_records(path, cols, limit)
    if signature(path) != sig or not expected:
        raise Stop('source changed or contains zero records')
    check_schema(ch, raw, cols)
    raw_count = int(ch.select(f'SELECT count() FROM {DB}.{raw}')[0][0])
    published = mode == 'full' and raw_count > 0
    table = raw if published else ('_pilot_' if mode == 'pilot' else '_load_') + raw
    if not published and not table_exists(ch, table):
        ch.execute(f'CREATE TABLE {DB}.{table} AS {DB}.{raw}')
    check_schema(ch, table, cols)
    existing = count_prefix(ch, table, version, expected)
    if published and existing != expected:
        raise Stop(f'{raw}: nonempty but incomplete; refusing to write or exchange')
    emit(file=filename, table=table, status='loading_or_verifying', expected=expected, existing=existing)
    inserted, checked = 0, 0
    for rows, payload in batches(path, cols, version, limit):
        prefix = max(0, min(len(rows), existing - rows[0][-1] + 1))
        verify_batch(ch, table, cols, version, rows[:prefix])
        fresh = rows[prefix:]
        if fresh:
            if published:
                raise Stop('published table cannot be appended to')
            if prefix:
                payload = b''.join(encode(r[:-2], cols, version, r[-1]) for r in fresh)
            names = ','.join(cols + TECH)
            ch.execute(f'INSERT INTO {DB}.{table} ({names}) FORMAT JSONEachRow', payload)
            verify_batch(ch, table, cols, version, fresh)
            inserted += len(fresh)
        checked += len(rows)
        if checked % 250_000 < len(rows):
            emit(file=filename, status='progress', checked=checked, inserted=inserted)
    if checked != expected or count_prefix(ch, table, version, expected) != expected or signature(path) != sig:
        raise Stop('final count or source stability mismatch')
    # Re-hash before full publication; pilot checks size and timestamps instead.
    if mode == 'full' and (digest(path) != version or signature(path) != sig):
        raise Stop('source hash changed')
    if mode == 'full' and not published:
        if int(ch.select(f'SELECT count() FROM {DB}.{raw}')[0][0]) != 0:
            raise Stop('raw target no longer empty; refusing exchange')
        ch.execute(f'EXCHANGE TABLES {DB}.{raw} AND {DB}.{table}')
        table = raw
        if count_prefix(ch, table, version, expected) != expected:
            raise Stop('post-exchange count mismatch')
    size, parts = map(int, ch.select(f"SELECT sum(bytes_on_disk),count() FROM system.parts WHERE database='{DB}' AND table='{table}' AND active")[0])
    emit(file=filename, table=table, status='verified', csv_records=expected, rows=checked,
         inserted=inserted, rejected=0, exact_roundtrip=True, bytes_on_disk=size, active_parts=parts,
         elapsed_seconds=round(time.monotonic()-started, 2))

def selftest():
    cols = ['a', 'b', 'c']
    sample = [['', '[]', 'a,b'], ['"quote"', "['sku']", 'line1\nline2'], ['тест', '\\N', '  '], ['', '[]', 'a,b']]
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / 'synthetic.csv'
        with path.open('w', encoding='utf-8', newline='') as f:
            w = csv.writer(f); w.writerow(cols); w.writerows(sample)
        assert count_records(path, cols) == 4
        assert count_records(path, cols, 2) == 2
        version = digest(path)
        got = list(batches(path, cols, version))
        assert len(got) == 1
        rows, payload = got[0]
        assert rows == [r + [version, i] for i,r in enumerate(sample, 1)]
        assert [list(json.loads(x).values()) for x in payload.split(b'\n') if x] == rows
        class Fake:
            def select(self, sql): return [r[:] for r in rows]
        verify_batch(Fake(), 'synthetic', cols, version, rows)
        try:
            verify_batch(Fake(), 'synthetic', cols, version, rows[:-1])
        except Stop:
            pass
        else:
            raise AssertionError('duplicate/extra rows not detected')
        with path.open('a', encoding='utf-8', newline='') as f:
            f.write('too,few\n')
        try:
            count_records(path, cols)
        except Stop:
            pass
        else:
            raise AssertionError('bad CSV width not detected')
    emit(status='selftest_passed', synthetic_records=4, server_tested=False)

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--mode', required=True, choices=['selftest','pilot','count','full'])
    p.add_argument('--root', type=Path)
    p.add_argument('--file', choices=['all', *FILES], default='all')
    p.add_argument('--rows', type=int, default=1000, choices=range(1,1001), metavar='1..1000')
    p.add_argument('--port', type=int, default=8123)
    a = p.parse_args()
    if a.mode == 'selftest':
        selftest(); return
    if a.root is None:
        p.error('--root required')
    keys = list(FILES) if a.file == 'all' else [a.file]
    if a.mode == 'count':
        for key in keys:
            filename, _, cols = FILES[key]
            path = a.root / filename
            t = time.monotonic(); sig = signature(path)
            n = count_records(path, cols)
            if signature(path) != sig:
                raise Stop('source changed during count')
            emit(file=filename, status='counted', csv_records=n, elapsed_seconds=round(time.monotonic()-t,2))
        return
    # Exclusive local lock, shared by pilot/full. Retained after any unsuccessful run.
    lock = Path('data') / 'ingestion.lock'
    lock.parent.mkdir(exist_ok=True)
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        raise Stop('ingestion.lock exists; verify previous process and server queries before manual recovery') from None
    with os.fdopen(fd, 'w') as f:
        f.write(f'pid={os.getpid()} mode={a.mode}\n')
    try:
        ch = CH(getpass.getpass('ClickHouse password: '), a.port)
        if ch.select('SELECT currentDatabase(),currentUser()') != [[DB, 'analyst']]:
            raise Stop('unexpected database or user')
        if ch.select(f"SELECT engine FROM system.databases WHERE name='{DB}'") != [['Atomic']]:
            raise Stop('database not Atomic')
        for key in keys:
            load_one(ch, a.root, key, a.mode, a.rows if a.mode == 'pilot' else None)
    except BaseException:
        emit(status='stopped', lock_retained=True, recovery='inspect before unlocking; no automatic retry')
        raise
    else:
        lock.unlink()
        emit(status='completed', mode=a.mode)

if __name__ == '__main__':
    try:
        main()
    except Stop as exc:
        emit(status='error', detail=str(exc)); sys.exit(1)
    except (OSError, ValueError, KeyboardInterrupt) as exc:
        emit(status='error', error_type=type(exc).__name__); sys.exit(1)
