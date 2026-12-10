"""Read-only staging conversion probe on the three already verified pilot tables.
No raw values, IDs, timestamps or distribution counts printed. Python stdlib.
"""
import argparse
import ast
import datetime as dt
import getpass
import importlib.util
import json
import math
import re
import struct
import sys
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from pathlib import Path

LIMIT = 8 * 1024**2
HEX64 = re.compile(r'[0-9a-fA-F]{64}\Z')
NUM = re.compile(r'[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?\Z')
INT = re.compile(r'-?[0-9]+\Z')
EPOCH = dt.datetime(1970, 1, 1, tzinfo=dt.timezone.utc)
ARRAYS = {'query_vector', 'description_vector', 'image_vector', 'clicked_skus_hash', 'product_skus_hash'}
SKUS = {'clicked_skus_hash', 'product_skus_hash'}


def reject_constant(_):
    raise ValueError('nonfinite JSON constant')


def array_value(s, sku=False):
    if s == '':
        return 'missing', []
    if len(s) > LIMIT:
        return 'invalid', []
    s = s.strip()
    # Flat lists only; guard the literal/JSON parser against nested input.
    if not s.startswith('[') or not s.endswith(']') or s.count('[') != 1 or s.count(']') != 1:
        return 'invalid', []
    try:
        if sku:
            if not re.fullmatch(r"[0-9a-fA-F'\"\[\], \t\r\n]+", s):
                return 'invalid', []
            vals = ast.literal_eval(s)
            if type(vals) is not list or not all(type(x) is str and HEX64.fullmatch(x) for x in vals):
                return 'invalid', []
            return ('present' if vals else 'explicit_empty'), vals
        if not re.fullmatch(r'[0-9eE+.,\-\[\] \t\r\n]+', s):
            return 'invalid', []
        vals = json.loads(s, parse_float=Decimal, parse_int=Decimal, parse_constant=reject_constant)
        if type(vals) is not list:
            return 'invalid', []
        if not vals:
            return 'explicit_empty', []
        if len(vals) != 50:
            return 'invalid', []
        result = []
        for x in vals:
            if type(x) is not Decimal or not x.is_finite():
                return 'invalid', []
            y = struct.unpack('!f', struct.pack('!f', float(x)))[0]
            if not math.isfinite(y) or (x != 0 and y == 0):
                return 'invalid', []
            result.append(y)
        return 'present', result
    except (ValueError, SyntaxError, TypeError, RecursionError, OverflowError, InvalidOperation, struct.error):
        return 'invalid', []


def price_value(s):
    if s == '':
        return 'missing', None
    if len(s) > 256 or not NUM.fullmatch(s):
        return 'invalid', None
    try:
        x = Decimal(s)
        if x.is_finite() and 0 <= x <= 10 and x == x.to_integral_value():
            return 'present', int(x)
    except (InvalidOperation, ValueError, OverflowError):
        pass
    return 'invalid', None


def timestamp_value(s):
    if s == '':
        return 'missing', None
    if len(s) > 20 or not INT.fullmatch(s):
        return 'invalid', None
    try:
        x = int(s)
        if not -(2**63) <= x < 2**63:
            return 'invalid', None
        EPOCH + dt.timedelta(milliseconds=x)  # project guard: Python datetime years 1..9999
        return 'present', x
    except (ValueError, OverflowError):
        return 'invalid', None


def selftest():
    a = 'a' * 64
    assert array_value('', True) == ('missing', [])
    assert array_value('[]', True) == ('explicit_empty', [])
    assert array_value(repr([a, a]), True) == ('present', [a, a])
    assert array_value('null', True)[0] == 'invalid'
    assert array_value('[[1]]')[0] == 'invalid'
    assert array_value(json.dumps([0.1] * 50))[0] == 'present'
    assert array_value(json.dumps([1e39] * 50))[0] == 'invalid'
    assert array_value(json.dumps([1e-50] * 50))[0] == 'invalid'
    assert array_value(json.dumps([True] * 50))[0] == 'invalid'
    assert array_value('[1]')[0] == 'invalid'
    assert price_value('5.0') == ('present', 5)
    assert price_value('5.5')[0] == 'invalid'
    assert price_value('11')[0] == 'invalid'
    assert timestamp_value('1700000000123') == ('present', 1700000000123)
    assert timestamp_value('1.2')[0] == 'invalid'
    assert timestamp_value('9223372036854775807')[0] == 'invalid'
    print(json.dumps({'status':'selftest_passed','server_tested':False}), flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--selftest', action='store_true')
    p.add_argument('--port', type=int, default=8123)
    args = p.parse_args()
    if args.selftest:
        selftest(); return
    spec = importlib.util.spec_from_file_location('raw_ingestion', Path(__file__).with_name('03_ingest_raw.py'))
    raw = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(raw)
    ch = raw.CH(getpass.getpass('ClickHouse password: '), args.port)
    if ch.select('SELECT currentDatabase(),currentUser()') != [['analytics', 'analyst']]:
        raise RuntimeError('unexpected connection')
    for key, (filename, target, columns) in raw.FILES.items():
        table = '_pilot_' + target
        raw.check_schema(ch, table, columns)
        n = int(ch.select(f'SELECT count() FROM analytics.{table}')[0][0])
        if n != 1000:
            raise RuntimeError('unexpected pilot count')
        data = ch.select(f'SELECT {",".join(columns)},source_row_number FROM analytics.{table} ORDER BY source_row_number LIMIT 1001')
        if len(data) != n or any(int(row[-1]) != i for i, row in enumerate(data, 1)):
            raise RuntimeError('invalid pilot row sequence')
        flags = defaultdict(set)
        time_vals = []
        for row in data:
            for c, s in zip(columns, row):
                if c in ARRAYS:
                    status, _ = array_value(s, c in SKUS)
                elif c == 'price_bucket':
                    status, _ = price_value(s)
                elif c == 'server_timestamp_epoch_ms':
                    status, v = timestamp_value(s)
                    time_vals.append(v)
                elif c in ('product_sku_hash', 'session_id_hash', 'hashed_url'):
                    required = c == 'session_id_hash' or (key == 'products' and c == 'product_sku_hash')
                    status = ('invalid' if required else 'missing') if s == '' else ('present' if HEX64.fullmatch(s) else 'invalid')
                elif c in ('event_type', 'product_action', 'category_hash'):
                    # Preserve nonempty text, including undocumented event values.
                    status = 'missing' if s == '' else 'present'
                else:
                    raise RuntimeError('unhandled field')
                flags[c].add(status)
        time_check = 'not_applicable'
        if time_vals:
            if any(v is None for v in time_vals):
                time_check = 'not_run_invalid_or_missing_timestamp'
            else:
                result = ch.select(f"SELECT toUnixTimestamp64Milli(fromUnixTimestamp64Milli(toInt64(server_timestamp_epoch_ms), 'UTC')) FROM analytics.{table} ORDER BY source_row_number LIMIT 1001")
                time_check = 'passed' if [int(r[0]) for r in result] == time_vals else 'mismatch'
        review = any('invalid' in s for s in flags.values()) or time_check not in ('not_applicable','passed')
        print(json.dumps({'table':table,'rows_checked':n,'status':'review_required' if review else 'conversion_probe_passed',
                          'field_statuses':{c:sorted(v) for c,v in flags.items()},'timestamp_sql_roundtrip':time_check}, ensure_ascii=True), flush=True)
    print(json.dumps({'status':'probe_completed','persistent_writes':0}), flush=True)


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        # Error type only: never leak a source value from a parser exception.
        print(json.dumps({'status':'probe_error','error_type':type(exc).__name__}), flush=True)
        sys.exit(1)
