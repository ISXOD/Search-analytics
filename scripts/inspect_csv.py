"""Bounded, read-only CSV structure profiler. No source values printed."""
import argparse
import ast
import codecs
import csv
import itertools
import json
import math
import re
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path

EXPECTED = {
    'browsing_train.csv': 'session_id_hash event_type product_action product_sku_hash server_timestamp_epoch_ms hashed_url'.split(),
    'search_train.csv': 'session_id_hash server_timestamp_epoch_ms query_vector product_skus_hash clicked_skus_hash'.split(),
    'sku_to_content.csv': 'product_sku_hash category_hash price_bucket description_vector image_vector'.split(),
}
ARRAYS = {'query_vector', 'product_skus_hash', 'clicked_skus_hash', 'description_vector', 'image_vector'}
SKU_LISTS = {'product_skus_hash', 'clicked_skus_hash'}
EVENTS = {'event_type': {'pageview', 'event'}, 'product_action': {'detail', 'add', 'purchase', 'remove'}}
MISSING = {'null', 'none', 'nan', 'na', 'n/a', '\\n'}
HASH = re.compile(r'[0-9a-fA-F]+\Z')
SAFE_HEADER = re.compile(r'[A-Za-z_][A-Za-z0-9_]{0,100}\Z')
NUMBER = re.compile(r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?\Z')


def safe_header(s):
    return s if SAFE_HEADER.fullmatch(s) else '<non_identifier_header>'


def missing(s):
    if s == '':
        return 'empty_string'
    if not s.strip():
        return 'whitespace_only'
    if s.strip().lower() in MISSING:
        return 'marker:' + s.strip().lower()
    return None


def list_value(s):
    """Recognize common serializations without evaluating arbitrary code."""
    v = s.strip()
    for name, parse in [('json', json.loads), ('python_literal', ast.literal_eval)]:
        try:
            x = parse(v)
        except (ValueError, SyntaxError, TypeError, RecursionError, OverflowError):
            continue
        if isinstance(x, (list, tuple)):
            return name + ('_tuple' if isinstance(x, tuple) else '_list'), list(x)
    # Heuristic only: bracketed or bare delimited sequences of simple tokens.
    wrapped = v.startswith('[') and v.endswith(']')
    body = v[1:-1].strip() if wrapped else v
    for sep, name in [(',', 'comma'), (';', 'semicolon'), ('|', 'pipe'), (None, 'whitespace')]:
        if (sep is not None and sep not in body) or (sep is None and not any(c.isspace() for c in body)):
            continue
        parts = [t.strip() for t in body.split(sep)]
        if parts and all(NUMBER.fullmatch(t) or HASH.fullmatch(t) for t in parts):
            return ('bracketed_' if wrapped else 'bare_') + name + '_candidate', parts
    if HASH.fullmatch(body) or NUMBER.fullmatch(body):
        return 'single_token_candidate', [body]
    return 'unrecognized', None


def observe(name, s, stats, examples):
    m = missing(s)
    if m:
        stats['missing'][m] += 1
        examples.add(m)
        return None
    if name in EVENTS:
        kind = s if s in EVENTS[name] else '<other>'
        stats['format'][kind] += 1
        examples.add(kind)
    elif name in ARRAYS:
        form, vals = list_value(s)
        stats['format'][form] += 1
        examples.add(form)
        if vals is not None:
            stats['array_length'][len(vals)] += 1
            for v in vals:
                if name in SKU_LISTS:
                    kind = ('hex_string_len_' + str(len(v)) if isinstance(v, str) and HASH.fullmatch(v) else 'other_item_type')
                else:
                    try:
                        kind = 'finite_numeric' if not isinstance(v, bool) and math.isfinite(float(v)) else 'nonfinite_or_bool'
                    except (ValueError, TypeError, OverflowError):
                        kind = 'non_numeric'
                    if isinstance(v, str):
                        kind += '_string'
                stats['item_format'][kind] += 1
            return vals
    elif name == 'server_timestamp_epoch_ms':
        kind = 'integer_digits_' + str(len(s.lstrip('-'))) if re.fullmatch(r'-?\d+', s) else 'other'
        stats['format'][kind] += 1
        examples.add(kind)
    elif name == 'price_bucket':
        try:
            n = Decimal(s)
            if not n.is_finite():
                kind = 'nonfinite'
            elif n != n.to_integral_value():
                kind = 'fractional'
            else:
                kind = ('integer_lexical' if re.fullmatch(r'[+-]?\d+', s) else 'integer_value_other_lexical')
                kind += '_in_0_10' if 0 <= n <= 10 else '_outside_0_10'
        except (InvalidOperation, ValueError):
            kind = 'non_numeric'
        stats['format'][kind] += 1
        examples.add(kind)
    elif name == 'category_hash':
        parts = s.split('/')
        kind = 'slash_depth_' + str(len(parts)) + ('_all_hex' if all(HASH.fullmatch(p) for p in parts) else '_other')
        stats['format'][kind] += 1
        examples.add(kind)
    elif name.endswith('_hash') or name == 'hashed_url':
        kind = ('hex_len_' if HASH.fullmatch(s) else 'nonhex_len_') + str(len(s))
        stats['format'][kind] += 1
        examples.add(kind)
    else:
        stats['format']['nonempty'] += 1
        examples.add('nonempty')
    return None


def profile(path, n):
    report = {'file': path.name, 'limit': n}
    with path.open('rb') as f:
        prefix = f.read(65536)
    if prefix.startswith((codecs.BOM_UTF32_LE, codecs.BOM_UTF32_BE)):
        encoding = 'utf-32'
    elif prefix.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        encoding = 'utf-16'
    else:
        encoding = 'utf-8-sig' if prefix.startswith(codecs.BOM_UTF8) else 'utf-8'
    report['encoding_tested'] = encoding
    report['bom'] = encoding != 'utf-8'
    try:
        decoded = codecs.getincrementaldecoder(encoding)(errors='strict').decode(prefix, final=False)
        report['line_endings_prefix'] = {'CRLF': decoded.count('\r\n'), 'LF_only': decoded.count('\n') - decoded.count('\r\n'), 'CR_only': decoded.count('\r') - decoded.count('\r\n')}
        # Header is a short plain identifier row in the expected release.
        first = decoded.splitlines()[0] if decoded.splitlines() else ''
        options = [(sep, next(csv.reader([first], delimiter=sep, strict=True))) for sep in (',', ';', '\t', '|')]
        expected = set(EXPECTED[path.name])
        sep, header = max(options, key=lambda x: (len(expected.intersection(x[1])), len(x[1])))
        report['delimiter'] = repr(sep)
        report['header'] = [safe_header(x) for x in header]
        report['expected_header_exact'] = header == EXPECTED[path.name]
        report['expected_field_set'] = set(header) == expected and len(header) == len(expected)
        if not report['expected_field_set']:
            report['status'] = 'header_mismatch_review_required'
            return report
        fields = {k: {x: Counter() for x in ('missing', 'format', 'array_length', 'item_format')} for k in header}
        examples = {k: set() for k in header}
        candidates, seen = Counter(), set()
        bad_width = good = 0
        with path.open('r', encoding=encoding, errors='strict', newline='') as f:
            reader = csv.reader(f, delimiter=sep, quotechar='"', doublequote=True, strict=True)
            next(reader)
            for row in itertools.islice(reader, n):
                if len(row) != len(header):
                    bad_width += 1
                    continue
                good += 1
                d = dict(zip(header, row))
                vals = {k: observe(k, v, fields[k], examples[k]) for k, v in d.items()}
                key_fields = ('product_sku_hash',) if path.name == 'sku_to_content.csv' else ('session_id_hash', 'server_timestamp_epoch_ms')
                key = tuple(d[k] for k in key_fields)
                if any(missing(v) for v in key):
                    candidates['key_missing_rows'] += 1
                elif key in seen:
                    candidates['key_repeated_rows'] += 1
                else:
                    seen.add(key)
                if path.name == 'search_train.csv':
                    r, c = vals['product_skus_hash'], vals['clicked_skus_hash']
                    if r is not None and c is not None and all(isinstance(x, str) for x in r+c):
                        candidates['comparable_list_rows'] += 1
                        if set(c) - set(r):
                            candidates['clicked_outside_results_rows'] += 1
                        if len(r) != len(set(r)):
                            candidates['repeated_result_sku_rows'] += 1
                        if len(c) != len(set(c)):
                            candidates['repeated_clicked_sku_rows'] += 1
        report.update(status='sample_parsed', valid_rows=good, wrong_width_rows=bad_width,
                      quotechar='"', doublequote=True, candidate_checks=dict(candidates),
                      fields={k: {j: dict(v) for j,v in stats.items() if v} for k,stats in fields.items()},
                      observed_format_classes={k: sorted(v) for k,v in examples.items()})
    except (UnicodeError, csv.Error, StopIteration, IndexError, OSError) as exc:
        report.update(status='parse_error', error_type=type(exc).__name__)
    return report


def format_only(report):
    """Minimize output to structural diagnostics, not business distributions."""
    report.pop('valid_rows', None)
    width = report.pop('wrong_width_rows', None)
    if width is not None:
        report['wrong_width_observed'] = bool(width)
    if 'line_endings_prefix' in report:
        report['line_endings_prefix'] = [k for k, v in report['line_endings_prefix'].items() if v]
    if 'candidate_checks' in report:
        report['candidate_checks'] = {k: bool(v) for k, v in report['candidate_checks'].items()}
    for name, stats in report.get('fields', {}).items():
        for kind, counts in list(stats.items()):
            if kind == 'array_length' and name in SKU_LISTS:
                stats[kind] = sorted({'empty' if int(k) == 0 else 'nonempty' for k in counts})
            else:
                stats[kind] = sorted(counts)
    return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root', required=True, type=Path)
    p.add_argument('--rows', type=int, default=2000, choices=range(1, 20001), metavar='1..20000')
    p.add_argument('--format-only', action='store_true', help='omit counts and SKU list size distributions')
    args = p.parse_args()
    csv.field_size_limit(8 * 1024 * 1024)
    for name in EXPECTED:
        try:
            report = profile(args.root / name, args.rows)
            print(json.dumps(format_only(report) if args.format_only else report, ensure_ascii=True, indent=2))
        except (OSError, ValueError) as exc:
            print(json.dumps({'file': name, 'status': 'error', 'error_type': type(exc).__name__}))


if __name__ == '__main__':
    main()
