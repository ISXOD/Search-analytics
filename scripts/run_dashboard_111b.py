"""11.1b: independent, read-only publication audit after stage 10 commit.
No old runners imported, no project files written, no DB mutation, no secrets on CLI.
"""
from __future__ import annotations
import base64
import getpass
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import warnings

ROOT = Path(__file__).resolve().parents[1]
MET = ROOT / 'data' / 'metrics'
RUNS = {
    '10.1a': 'marts_101a_20261214T041219Z_ed1a5eff',
    '10.1b': 'marts_101b_20261214T042841Z_d4b8fb5e',
    '10.2a': 'marts_102a_20261214T043759Z_a2192feb',
    '10.2b': 'marts_102b_20261214T044335Z_f055d0b95dd1',
    '10.2c': 'marts_102c_20261214T045351Z_e55543b2',
    '10.3': 'marts_103_20261214T050054Z_71672b52',
    '10.4': 'marts_104_20261214T050750Z_e0778f4c',
    '10.5a': 'marts_105a_20261214T051706Z_5c8397a5',
    '10.5b': 'marts_105b_20261214T052511Z_e7d146a1',
    '10.6': 'marts_106_20261214T053747Z_60f4d68b',
}
PUB = MET / RUNS['10.5b']
FINAL = MET / RUNS['10.6']
REG = 'mart_build_registry'
IFACE = ROOT / 'docs/marts_deployed_interface.md'
CONTAINER = 'search-analytics-db'
ALLOW = {' D stage07_prompt.md', ' D stage08_prompt.md',
         '?? scripts/run_dashboard_111a.py', '?? scripts/run_dashboard_111b.py',
         '?? stage11_prompt.md', '?? stage11_input_minimal.zip',
         '?? stage11_111a.zip', '?? stage11_111b.zip',
         '?? stage11_111b_fix1.zip'}

class Stop(Exception):
    pass

def need(ok, code):
    if not ok:
        raise Stop(code)

def say(s):
    print(s, flush=True)

def command(args, code):
    p = subprocess.run(args, cwd=ROOT, stdin=subprocess.DEVNULL,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
    need(p.returncode == 0, code)
    return p.stdout.decode('utf-8', 'strict').strip('\r\n')

def git():
    need(command(['git','rev-parse','--short=7','HEAD'], 'GIT_HEAD') == '58147f2', 'GIT_HEAD_CHANGED')
    need(command(['git','branch','--show-current'], 'GIT_BRANCH') == 'main', 'GIT_BRANCH_CHANGED')
    need(not command(['git','diff','--cached','--name-only'], 'GIT_INDEX'), 'GIT_INDEX_NOT_EMPTY')
    need(not command(['git','ls-files','--','data/'], 'GIT_DATA'), 'GIT_TRACKED_DATA')
    s = command(['git','status','--porcelain=v1','--untracked-files=all'], 'GIT_STATUS')
    need(set(s.splitlines()) <= ALLOW, 'GIT_UNEXPECTED_CHANGES')
    return s

def inside(p):
    p = p.resolve(strict=True)
    need(p.is_relative_to(ROOT), 'HASH_PATH_OUTSIDE_REPO')
    rel = p.relative_to(ROOT)
    parts = rel.parts
    # Do not open raw data, credentials, or arbitrary manifest-specified paths.
    approved = (parts[:2] == ('data','metrics') or parts[0] in
                ('docs','scripts','sql','reports','tests') or
                rel.as_posix() in ('docker-compose.yml','README.md','.gitignore',
                                    'requirements.txt','pyproject.toml'))
    need(approved and p.is_file(), 'HASH_PATH_NOT_ALLOWED')
    need(not any(x.lower().startswith('.env') or x.lower() in
                 ('.git','secrets','credentials') for x in parts), 'HASH_PATH_SECRET')
    need(p.suffix.lower() not in ('.pem','.key','.pfx','.p12'), 'HASH_PATH_SECRET')
    return p

class Ledger:
    def __init__(self):
        self.items = {}
        self.last = time.monotonic()
    def beat(self):
        if time.monotonic() - self.last >= 5:
            say('HASH_AUDIT_RUNNING')
            self.last = time.monotonic()
    def digest(self, p):
        p = inside(p)
        st = p.stat()
        sig = (st.st_size, st.st_mtime_ns)
        if p in self.items:
            h, prev = self.items[p]
            need(prev == sig, 'HASH_FILE_CHANGED_DURING_AUDIT')
            return h
        h = hashlib.sha256()
        with p.open('rb') as f:
            while chunk := f.read(1024 * 1024):
                h.update(chunk)
                self.beat()
        end = p.stat()
        need((end.st_size,end.st_mtime_ns) == sig, 'HASH_FILE_CHANGED_DURING_READ')
        self.items[p] = (h.hexdigest(),sig)
        return h.hexdigest()
    def verify(self, p, expected, code):
        need(isinstance(expected,str) and re.fullmatch('[a-f0-9]{64}',expected) is not None, 'HASH_FORMAT')
        need(self.digest(p) == expected, code)
    def load(self,p):
        self.digest(p)
        return json.loads(inside(p).read_text(encoding='utf-8-sig'))
    def mapping(self, mapping, base, code):
        need(isinstance(mapping,dict) and bool(mapping), 'HASH_MAPPING_FORMAT')
        result = {}
        for name,h in mapping.items():
            need(isinstance(name,str) and bool(name), 'HASH_PATH_FORMAT')
            path = inside(base / name)
            need(path not in result, 'HASH_DUPLICATE_PATH')
            self.verify(path,h,code)
            result[path] = h
        return result
    def stable(self):
        for p,(h,sig) in self.items.items():
            st = p.stat()
            need((st.st_size,st.st_mtime_ns) == sig, 'HASH_FILE_CHANGED_DURING_AUDIT')

def flags(m, expected, code):
    need(all(k in m and type(m[k]) is type(v) and m[k] == v for k,v in expected.items()),code)

def audit_manifests(l):
    m = l.load(FINAL/'manifest.json')
    p = l.load(PUB/'manifest.json')
    flags(m,dict(stage='10.6',checks='PASS',pinned_publication=RUNS['10.5b'],published=True,
                 server_tested=True,ddl_executed=False,insert_executed=False,commit_pending=True), 'FINAL_MANIFEST')
    flags(p,dict(stage='10.5b',checks='PASS',pinned_review=RUNS['10.5a'],fact_count=21,view_count=59,
                 production_fact_insert=False,production_registry_insert=True,published=True,
                 server_tested=True,synthetic_rollback_selection=True,rollback_production_tested=False), 'PUBLICATION_MANIFEST')
    build = p['build_id']
    need(isinstance(build,str) and re.fullmatch('[a-z0-9_]{1,80}',build) is not None and m['build_id']==build, 'BUILD_MISMATCH')
    need(set(m['outputs_sha256']) == {'marts.local.md','git_allowlist.json'}, 'FINAL_OUTPUT_INVENTORY')
    need(set(p['outputs_sha256']) == {'publication_intent.json','create_bi_views.sql','prepublication.json',
                                     'registry_marker.json','verification.json','benchmark.json'}, 'PUB_OUTPUT_INVENTORY')
    say('PINNED_MANIFEST_HEADERS PASS')
    final_inputs = l.mapping(m['inputs_sha256'],ROOT,'FINAL_INPUT_HASH')
    pub_inputs = l.mapping(p['inputs_sha256'],ROOT,'PUBLICATION_INPUT_HASH')
    l.mapping(p['outputs_sha256'],PUB,'PUBLICATION_OUTPUT_HASH')
    l.mapping(m['outputs_sha256'],FINAL,'FINAL_OUTPUT_HASH')
    for stage,run in RUNS.items():
        if stage != '10.6':
            path = inside(MET/run/'manifest.json')
            need(path in final_inputs, 'HISTORICAL_MANIFEST_NOT_ANCHORED')
            historical = l.load(path)
            need(isinstance(historical,dict), 'HISTORICAL_MANIFEST_FORMAT')
            # Older stages have different manifest contracts; don't invent their fields.
            if 'checks' in historical:
                need(historical['checks']=='PASS', 'HISTORICAL_MANIFEST_CHECKS')
    allow = l.load(FINAL/'git_allowlist.json')
    need(allow['sha256']==m['safe_files_sha256'] and len(allow['paths'])==25 and
         len(set(allow['paths']))==25 and set(allow['paths'])==set(allow['sha256']) and
         isinstance(allow['head'],str) and allow['head'].startswith('b39089b'), 'SAFE_ALLOWLIST')
    safe = l.mapping(m['safe_files_sha256'],ROOT,'SAFE_FILE_HASH')
    need(inside(IFACE) in safe, 'INTERFACE_NOT_ANCHORED')
    say('HISTORICAL_ANCHORS_AND_HASHES PASS')
    mark = l.load(PUB/'registry_marker.json')
    need(set(mark)=={'build_id','schema_sha256','input_plan_sha256','reconciliation_sha256','registered_utc','status'}, 'MARKER_FIELDS')
    schema_path = MET/RUNS['10.2a']/'schema.json'
    plan_path = MET/RUNS['10.1b']/'physical_plan.json'
    gate_path = PUB/'prepublication.json'
    flags(mark,dict(build_id=build,status='PASS',schema_sha256=l.digest(schema_path),
                    input_plan_sha256=l.digest(plan_path),reconciliation_sha256=l.digest(gate_path)), 'MARKER_ANCHORS')
    gate = l.load(gate_path)
    v = l.load(PUB/'verification.json')
    flags(gate,dict(build_id=build,view_count=59,all_facts_reconciled=True,
                    all_views_definition_and_schema_checked=True,all_views_empty=True,registry_empty=True,
                    synthetic_rollback_selection='PASS',review_manifest_sha256=l.digest(MET/RUNS['10.5a']/'manifest.json')), 'PUBLICATION_GATE')
    flags(v,dict(build_id=build,registry_marker=mark,table_counts=gate['table_counts'],slice_counts=gate['slice_counts'],
                 fact_reconciliation='PASS',view_reconciliation='PASS',registry_single_pass=True,
                 synthetic_rollback_selection='PASS',rollback_production_tested=False,published=True,
                 external_bi_connected=False), 'PUBLICATION_VERIFICATION')
    intent = l.load(PUB/'publication_intent.json')
    flags(intent,dict(build_id=build,views=v['view_names'],pinned_review=RUNS['10.5a'],registry=REG,no_automatic_retry=True), 'PUBLICATION_INTENT')
    say('MARKER_RECONCILIATION_ANCHORS PASS')
    return mark,v,l.load(schema_path)

def ident(n):
    need(isinstance(n,str) and re.fullmatch('[a-z][a-z0-9_]*',n) is not None,'SQL_IDENTIFIER')
    return '`'+n+'`'

def parse_interface(text):
    body, rest = text.split('## Published views',1)
    tables = {}
    for chunk in re.split(r'^### `',body,flags=re.M)[1:]:
        n,content = chunk.split('`',1)
        ident(n)
        keys = re.search(r'^Logical key: (.+)\.$',content,re.M)
        need(keys is not None,'INTERFACE_KEYS')
        key = re.findall(r'`([a-z0-9_]+)`',keys[1])
        pairs = re.findall(r'^\| `([a-z0-9_]+)` \| `([^`]+)` \|$',content,re.M)
        cols = dict(pairs)
        need(len(cols)==len(pairs) and key and key[0]=='build_id' and set(key)<=set(cols),'INTERFACE_COLUMNS')
        need(n not in tables,'INTERFACE_DUPLICATE_TABLE')
        tables[n] = dict(key=key,columns=cols)
    views = {}
    for n,src,pred,mode in re.findall(r'^\| `(mart_bi_[a-z0-9_]+)` \| `(mart_[a-z0-9_]+)` \| (.+?) \| (display_only|certified_period_components) \|$',rest,re.M):
        need(n not in views and src in tables and src!=REG,'INTERFACE_VIEW')
        views[n] = dict(table=src,predicate=pred,mode=mode)
    need(len(tables)==22 and REG in tables and len(views)==59,'INTERFACE_INVENTORY')
    return tables,views

def schema_definitions(raw, tables):
    # The precise top-level serialization wasn't supplied. Accept only a unique
    # complete mapping matching the documented schema, not partial matches.
    candidates = [raw] + ([x for x in raw.values() if isinstance(x,dict)] if isinstance(raw,dict) else [])
    matches = [x for x in candidates if isinstance(x,dict) and set(x)==set(tables)]
    need(len(matches)==1,'PINNED_SCHEMA_WRAPPER_UNRECOGNIZED')
    for n,t in tables.items():
        d = matches[0][n]
        need(d['key']==t['key'] and d['columns']==t['columns'],'PINNED_SCHEMA_INTERFACE_MISMATCH')

def split_ddl(text, kind):
    """Split the restricted generated DDL dialect, preserving quoted literals.

    Comments are whitespace, not statements. Do not execute or skip unknown SQL.
    Nested block comments are supported; unclosed quotes/comments fail closed.
    """
    prefix='PINNED_'+kind+'_DDL_'
    buf=[]; i=0; n=len(text)
    while i<n:
        c=text[i]
        if text.startswith('--',i) or c=='#':
            end=text.find('\n',i)
            i=n if end<0 else end
            buf.append(' ')
        elif text.startswith('/*',i):
            depth=1; i+=2
            while i<n and depth:
                if text.startswith('/*',i): depth+=1; i+=2
                elif text.startswith('*/',i): depth-=1; i+=2
                else: i+=1
            need(depth==0,prefix+'UNCLOSED_COMMENT')
            buf.append(' ')
        elif c in ("'",'`','"'):
            start=i; i+=1; closed=False
            while i<n:
                if text[i]=='\\':
                    i+=2
                elif text[i]==c:
                    if i+1<n and text[i+1]==c: i+=2
                    else: i+=1; closed=True; break
                else: i+=1
            need(closed,prefix+'UNCLOSED_QUOTE')
            buf.append(text[start:i])
        elif c==';':
            statement=''.join(buf).strip(); buf=[]; i+=1
            if statement: yield statement
        else:
            buf.append(c); i+=1
    statement=''.join(buf).strip()
    if statement: yield statement


def sql_definitions(text, kind):
    need(kind in ('TABLE','VIEW'),'DDL_KIND')
    prefix='PINNED_'+kind+'_DDL_'
    result={}
    pattern=re.compile(r'^CREATE\s+'+kind+r'\s+(?P<guard>IF\s+NOT\s+EXISTS\s+)?(?:`analytics`|analytics)\s*\.\s*(?:`(?P<quoted>[a-z0-9_]+)`|(?P<plain>[a-z0-9_]+)\b)(?=\s|\(|$)',re.I)
    for stmt in split_ddl(text,kind):
        m=pattern.match(stmt)
        if m is None:
            # Never include SQL, identifiers, literals or raw error fragments.
            if re.match(r'^CREATE\s+'+kind+r'\b',stmt,re.I):
                raise Stop(prefix+'UNSUPPORTED_CREATE_HEADER')
            if re.match(r'^CREATE\b',stmt,re.I):
                raise Stop(prefix+'UNEXPECTED_CREATE_KIND')
            raise Stop(prefix+'UNEXPECTED_STATEMENT')
        name=m['quoted'] or m['plain']
        ident(name)
        need(name not in result,prefix+'DUPLICATE')
        # IF NOT EXISTS affects execution only, not the persisted schema.
        # Original DDL bytes remain unchanged and hash-checked.
        if m['guard']:
            stmt=stmt[:m.start('guard')]+stmt[m.end('guard'):]
        result[name]=stmt
    need(bool(result),prefix+'EMPTY')
    return result

# Compare tokens without changing strings, operators, or identifier case.
TOKEN = re.compile(r"\s+|'(?:\\.|''|[^'\\])*'|`(?:``|[^`])*`|[A-Za-z_][A-Za-z_0-9]*|\d+(?:\.\d+)?|!=|<=|>=|<>|==|[^\s]",re.S)
def tokens(s):
    out=[]
    for m in TOKEN.finditer(s):
        t=m[0]
        if t.isspace(): continue
        if re.fullmatch(r'`[A-Za-z_][A-Za-z0-9_]*`',t): t=t[1:-1]
        out.append(t)
    return out

def select_part(s):
    m=re.search(r'\bAS\s+(SELECT\b.*)$',s,re.I|re.S)
    need(m is not None,'VIEW_SELECT_PARSE')
    return m[1].strip().rstrip(';')

def sort_expr(t):
    parts=[]
    for k in t['key']:
        q=ident(k); ty=t['columns'][k]
        if ty.startswith('Nullable('):
            fallback={'Date32':"toDate32('1970-01-01')",'String':"''",'UInt8':'toUInt8(0)'}[ty[9:-1]]
            parts += [f'isNull({q})',f'ifNull({q}, {fallback})']
        else: parts.append(q)
    return ', '.join(parts)

def sort_tokens(s):
    z=tokens(s)
    if z[:2]==['tuple','('] and z[-1:]==[')']: z=z[2:-1]
    elif z[:1]==['('] and z[-1:]==[')']: z=z[1:-1]
    return z

def check_count_contract(v,tables,views):
    need(v['view_names']==sorted(views), 'VERIFIED_VIEW_NAMES')
    need(set(v['table_counts'])==set(tables)-{REG}, 'VERIFIED_FACT_COUNT_KEYS')
    need(set(v['slice_counts'])==set(views), 'VERIFIED_SLICE_COUNT_KEYS')
    for x in (v['table_counts'],v['slice_counts']):
        need(all(type(n)==int and n>=0 for n in x.values()), 'VERIFIED_COUNT_FORMAT')

def port():
    host = os.environ.get('DOCKER_HOST')
    need(not host or host.startswith(('npipe://','unix://')), 'DOCKER_REMOTE_ENDPOINT')
    ctx=command(['docker','context','show'],'DOCKER_CONTEXT')
    ep=command(['docker','context','inspect',ctx,'--format','{{.Endpoints.docker.Host}}'],'DOCKER_CONTEXT_INSPECT')
    need(ep.startswith(('npipe://','unix://')), 'DOCKER_REMOTE_CONTEXT')
    state=command(['docker','inspect','--format','{{.State.Running}} {{.Config.Image}}',CONTAINER],'DOCKER_STATE')
    need(state=='true clickhouse/clickhouse-server:26.8.59.11','DOCKER_STATE_CHANGED')
    ports=json.loads(command(['docker','inspect','--format','{{json .NetworkSettings.Ports}}',CONTAINER],'DOCKER_PORTS'))
    active={k:v for k,v in ports.items() if v}
    need(set(active)=={'8123/tcp','9000/tcp'} and all(x['HostIp'] in ('127.0.0.1','::1') for vv in active.values() for x in vv),'DOCKER_PORTS_CHANGED')
    h=[int(x['HostPort']) for x in active['8123/tcp'] if x['HostIp']=='127.0.0.1']
    need(len(h)==1 and 0<h[0]<=65535,'DOCKER_HTTP_PORT')
    return h[0]

class DB:
    def __init__(self, p, password):
        self.port=p
        self.auth='Basic '+base64.b64encode(('analyst:'+password).encode('utf-8')).decode('ascii')
    def query(self,sql):
        need(re.match(r'^(SELECT|SHOW CREATE TABLE|DESCRIBE TABLE)\s',sql) is not None and ';' not in sql,'SQL_READ_ONLY_GUARD')
        c=http.client.HTTPConnection('127.0.0.1',self.port,timeout=90)
        try:
            c.request('POST','/?database=analytics&readonly=1&max_threads=1&max_execution_time=60&wait_end_of_query=1',
                      body=(sql+' FORMAT JSONEachRow').encode('utf-8'),headers={'Authorization':self.auth,'Content-Type':'text/plain; charset=utf-8'})
            r=c.getresponse()
            if r.status != 200:
                # Never print server error bodies, SQL, query IDs or secret headers.
                raise Stop('CLICKHOUSE_HTTP_'+str(r.status))
            body=r.read(8*1024*1024+1)
            need(len(body)<=8*1024*1024,'CLICKHOUSE_RESPONSE_LIMIT')
            return [json.loads(x) for x in body.decode('utf-8').splitlines() if x.strip()]
        finally: c.close()
    def one(self,sql):
        r=self.query(sql)
        need(len(r)==1,'CLICKHOUSE_ONE_ROW')
        return r[0]
    def show(self,n):
        r=self.one('SHOW CREATE TABLE analytics.'+ident(n))
        need(len(r)==1 and isinstance(next(iter(r.values())),str),'SHOW_CREATE_FORMAT')
        return next(iter(r.values()))
    def describe(self,n,cols):
        r=self.query('DESCRIBE TABLE analytics.'+ident(n))
        need([(x['name'],x['type']) for x in r]==list(cols.items()),'LIVE_COLUMN_SCHEMA_'+n)
        need(all(not x.get('default_type') and not x.get('default_expression') for x in r),'LIVE_COLUMN_DEFAULT_'+n)
    def canon(self,a,b):
        # Server SQL formatter handles parser-level layout/case. Hex literals avoid
        # SQL escaping or interpolation of the server-provided definition.
        r=self.one("SELECT formatQuerySingleLine(unhex('"+a.encode('utf-8').hex()+"')) AS a, formatQuerySingleLine(unhex('"+b.encode('utf-8').hex()+"')) AS b")
        return tokens(r['a'])==tokens(r['b'])

def registry(db,mark):
    rows=db.query('SELECT build_id,schema_sha256,input_plan_sha256,reconciliation_sha256,registered_utc,status FROM analytics.'+ident(REG))
    need(rows==[mark],'LIVE_REGISTRY_NOT_SINGLE_APPROVED_MARKER')

def counts(db,n,t,build,expected):
    key=', '.join(ident(x) for x in t['key'])
    # Exact tuple distinct, including NULL elements, not a probabilistic count.
    q=f"SELECT count() AS n, uniqExact(tuple({key})) AS u FROM analytics.{ident(n)} WHERE build_id = '{build}'"
    r=db.one(q)
    need(int(r['n'])==expected and int(r['u'])==expected,'LIVE_COUNT_OR_KEY_'+n)

def audit_live(db,mark,v,tables,views,ddl,view_ddl):
    info=db.one('SELECT version() AS v,currentUser() AS u,currentDatabase() AS d,getSetting(\'readonly\') AS ro')
    need(info['v']=='26.8.59.11' and info['u']=='analyst' and info['d']=='analytics' and int(info['ro'])==1,'LIVE_IDENTITY_VERSION_READONLY')
    registry(db,mark)
    say('LIVE_IDENTITY_AND_REGISTRY PASS')
    meta=db.query("SELECT name,engine,sorting_key,primary_key,partition_key,sampling_key FROM system.tables WHERE database='analytics' AND startsWith(name,'mart_')")
    actual={x['name']:x for x in meta}
    need(set(tables)|set(views) <= set(actual),'LIVE_OBJECT_MISSING')
    # Known test objects are not sources. Detect an unexpected published-view name.
    need({n for n in actual if n.startswith('mart_bi_')}==set(views),'LIVE_BI_VIEW_INVENTORY')
    for i,(n,t) in enumerate(sorted(tables.items()),1):
        x=actual[n]
        need(x['engine']=='MergeTree' and not x['partition_key'] and not x['sampling_key'],'LIVE_ENGINE_OR_PARTITION_'+n)
        expect=sort_tokens(sort_expr(t))
        need(sort_tokens(x['sorting_key'])==expect and sort_tokens(x['primary_key'])==expect,'LIVE_SORT_OR_PRIMARY_KEY_'+n)
        db.describe(n,t['columns'])
        show=db.show(n)
        # Check full physical DDL, tolerating only the server's standard default
        # index granularity and equivalent formatting of the single ORDER BY key.
        a=re.sub(r'\s+SETTINGS\s+index_granularity\s*=\s*8192\s*$','',show.strip(),flags=re.I)
        b=re.sub(r'\s+SETTINGS\s+index_granularity\s*=\s*8192\s*$','',ddl[n].strip(),flags=re.I)
        # Sorting expressions already checked exactly. Compare all tokens before ORDER BY.
        aa=re.split(r'\bORDER\s+BY\b',a,flags=re.I); bb=re.split(r'\bORDER\s+BY\b',b,flags=re.I)
        need(len(aa)==len(bb)==2 and tokens(aa[0])==tokens(bb[0]) and
             sort_tokens(aa[1])==sort_tokens(bb[1]),'LIVE_TABLE_DDL_'+n)
        if n!=REG: counts(db,n,t,mark['build_id'],v['table_counts'][n])
        if i%5==0 or i==len(tables): say(f'LIVE_TABLES_CHECKED {i}/22')
    security={'INVOKER':0,'DEFINER':0,'NONE':0,'IMPLICIT':0}
    for i,(n,w) in enumerate(sorted(views.items()),1):
        need(actual[n]['engine']=='View','LIVE_VIEW_ENGINE_'+n)
        src=tables[w['table']]
        cols={k:t for k,t in src['columns'].items() if k not in ('source_run','source_file')}
        db.describe(n,cols)
        show=db.show(n)
        expected=select_part(view_ddl[n]); observed=select_part(show)
        need(db.canon(expected,observed),'LIVE_VIEW_DEFINITION_'+n)
        head=show[:re.search(r'\bAS\s+SELECT\b',show,re.I).start()]
        mode=re.search(r'\bSQL\s+SECURITY\s+(INVOKER|DEFINER|NONE)\b',head,re.I)
        security[mode[1].upper() if mode else 'IMPLICIT']+=1
        counts(db,n,src,mark['build_id'],v['slice_counts'][n])
        if i%5==0 or i==len(views): say(f'LIVE_VIEWS_CHECKED {i}/59')
    registry(db,mark)
    say('LIVE_SCHEMAS_DEFINITIONS_COUNTS_KEYS PASS')
    say('VIEW_SECURITY_DECLARATIONS '+ ' '.join(f'{k}={x}' for k,x in security.items()))
    say('BI_RBAC_DEFERRED_11_2 (declaration is not effective-access proof)')

def offline_tests():
    need(tokens("SELECT `x`, 'a b'")==tokens("SELECT x,'a b'"),'SELFTEST_TOKEN_LAYOUT')
    need(tokens("SELECT 'a b'")!=tokens("SELECT 'ab'"),'SELFTEST_STRING_PRESERVATION')
    need(tokens('x != 1')!=tokens('x = 1'),'SELFTEST_OPERATOR_PRESERVATION')
    need(sort_tokens('tuple(`x`, y)')==sort_tokens('x, y'),'SELFTEST_SORT')
    sample='CREATE VIEW analytics.`mart_bi_test` AS SELECT x FROM analytics.mart_x;'
    need(select_part(sql_definitions(sample,'VIEW')['mart_bi_test'])=='SELECT x FROM analytics.mart_x','SELFTEST_DDL')
    need(sort_expr(dict(key=['build_id','day'],columns={'build_id':'String','day':'Nullable(Date32)'}))=="`build_id`, isNull(`day`), ifNull(`day`, toDate32('1970-01-01'))",'SELFTEST_NULL_SORT')
    commented="-- generated; safe comment\n/* nested /* ; */ comment */\nCREATE TABLE IF NOT EXISTS analytics . `mart_x` (x String DEFAULT 'a;--b') ENGINE = MergeTree ORDER BY x; -- trailer"
    parsed=sql_definitions(commented,'TABLE')
    need(set(parsed)=={'mart_x'} and "'a;--b'" in parsed['mart_x'] and 'IF NOT EXISTS' not in parsed['mart_x'],'SELFTEST_DDL_COMMENTS_AND_GUARD')
    need(len(sql_definitions(sample+"\n/* delimiter ; */\nCREATE VIEW analytics.mart_bi_other AS SELECT 'a;/*b*/' AS x;",'VIEW'))==2,'SELFTEST_DDL_QUOTED_DELIMITER')
    for bad,code in [(sample+' DROP TABLE analytics.mart_x;', 'UNEXPECTED_STATEMENT'),(sample+' CREATE TABLE analytics.mart_x(x String);','UNEXPECTED_CREATE_KIND'),(sample+sample,'DUPLICATE'),(sample+' /* unclosed','UNCLOSED_COMMENT'),("CREATE VIEW analytics.mart_bi_other AS SELECT 'unclosed",'UNCLOSED_QUOTE'),('CREATE VIEW other.mart_bi_x AS SELECT 1;','UNSUPPORTED_CREATE_HEADER')]:
        try: sql_definitions(bad,'VIEW')
        except Stop as e: need(str(e)=='PINNED_VIEW_DDL_'+code,'SELFTEST_DDL_REJECTION_CODE')
        else: raise Stop('SELFTEST_DDL_REJECTION_MISSING')
    say('OFFLINE_HELPER_TESTS PASS')

def main():
    say('STAGE_11_1B_READ_ONLY_PUBLICATION_AUDIT')
    try:
        need(sys.version_info[:2]==(3,13),'PYTHON_VERSION')
        offline_tests()
        status=git()
        say('GIT_HEAD_INDEX PASS')
        l=Ledger()
        mark,v,raw=audit_manifests(l)
        tables,views=parse_interface(IFACE.read_text(encoding='utf-8-sig'))
        schema_definitions(raw,tables)
        check_count_contract(v,tables,views)
        physical=MET/RUNS['10.2a']/'create_marts.sql'
        l.digest(physical)
        # The DDL must be anchored in the final input ledger, not merely present.
        m=l.load(FINAL/'manifest.json')
        need(inside(physical) in {inside(ROOT/x) for x in m['inputs_sha256']},'PHYSICAL_DDL_NOT_ANCHORED')
        ddl=sql_definitions(physical.read_text(encoding='utf-8-sig'),'TABLE')
        need(set(ddl)==set(tables),'PINNED_TABLE_DDL_INVENTORY')
        say('PINNED_TABLE_DDL_PARSE PASS')
        vd=sql_definitions((PUB/'create_bi_views.sql').read_text(encoding='utf-8-sig'),'VIEW')
        need(set(vd)==set(views),'PINNED_VIEW_DDL_INVENTORY')
        say('PINNED_VIEW_DDL_PARSE PASS')
        say('PINNED_SCHEMA_DDL_INTERFACE PASS')
        p=port()
        say('LOCAL_HTTP_ENDPOINT PASS')
        need(sys.stdin.isatty(),'INTERACTIVE_PASSWORD_REQUIRED')
        with warnings.catch_warnings():
            warnings.simplefilter('error',getpass.GetPassWarning)
            pw=getpass.getpass('Local ClickHouse analyst password (hidden input): ')
        need(bool(pw),'PASSWORD_EMPTY')
        db=DB(p,pw); del pw
        audit_live(db,mark,v,tables,views,ddl,vd)
        del db
        l.stable()
        need(git()==status,'GIT_CHANGED_DURING_AUDIT')
        say('FILES_AND_GIT_STABLE PASS')
    except Stop as e:
        say('STAGE_11_1B STOP '+str(e)); return 1
    except (Exception,KeyboardInterrupt) as e:
        # No exception text or traceback; no paths, credentials, SQL fragments or values.
        say('STAGE_11_1B STOP '+type(e).__name__); return 1
    say('LIMITATION=historical_exact_reconciliation_anchored_current_counts_keys_only')
    say('STAGE_11_1B PASS')
    return 0

if __name__=='__main__':
    raise SystemExit(main())
