"""10.2b: server integration on isolated synthetic objects only; no production writes."""
import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path
import re
import shlex
import subprocess
import sys
import time
import uuid
import marts_contract as C
import run_marts_102a as PRE
A=C.A; B=C.B; P=A.P; ROOT=A.ROOT; need=A.need
PIN='marts_102a_20261214T043759Z_a2192feb'
GOOD='synthetic_complete'; PART='synthetic_partial'
REG='mart_build_registry'; KPI='mart_kpi'


def expected_ddl(defs):
    return '-- Stage 10.2a: generated DDL ONLY; do not execute yet. No IF NOT EXISTS.\n\n'+'\n\n'.join(C.ddl(n,d) for n,d in sorted(defs.items()))+'\n'


def pinned():
    fp=P.Fingerprints(ROOT); folder=P.MET/PIN; design=P.MET/C.PIN
    fp.digest(folder/'manifest.json'); m=P.load(folder/'manifest.json')
    need(m['stage']=='10.2a' and m['checks']=='PASS' and m['pinned_design']==C.PIN and m['methodology_version']=='1.0' and m['protocol_version']=='0.1' and m['ddl_executed'] is False and m['data_loaded'] is False,'prepare_manifest')
    need(set(m['outputs_sha256'])=={'schema.json','create_marts.sql'},'prepare_outputs')
    for f,h in m['outputs_sha256'].items(): fp.verify(folder/f,h,'prepare_output_hash')
    inputs=P.normalized(m['inputs_sha256'])
    for path,h in inputs.items(): fp.verify(path,h,'prepare_input_hash')
    for p in (design/'manifest.json',design/'physical_plan.json',Path(C.__file__),Path(PRE.__file__)):
        need(p.resolve().relative_to(ROOT).as_posix() in inputs,'prepare_anchor')
    plan=P.load(design/'physical_plan.json'); need(plan['head']==A.HEAD and plan['pinned_runs']==A.RUNS,'design_anchor')
    defs=C.schema(plan); need(defs==P.load(folder/'schema.json') and (folder/'create_marts.sql').read_bytes()==expected_ddl(defs).encode(),'schema_ddl_anchor')
    fp.digest(Path(__file__)); fp.stable(); return defs,fp


def sample(t,i):
    b=C.base_type(t)
    if t.startswith('Nullable(') and i==0: return None
    if b=='String': return 'synthetic_a' if i==0 else 'synthetic_б\\quote"'
    if b=='Array(String)': return [] if i==0 else ['synthetic','строка\t"\\']
    if b=='Date32': return '1970-01-01' if i==1 else '2020-01-06'
    if b=='UInt8': return i+1
    if b=='UInt64': return 2**53+i
    if b=='UInt128': return 2**100+i
    if b=='Float64': return .125 if i==0 else -1.234567890123
    raise A.Guard('fixture_type')


def shape_row(d,i,build=GOOD):
    return C.checked({**{k:sample(t,i) for k,t in d['columns'].items()},**C.common(build,'synthetic','type_fixture')},d)


def metric(d,rec,day,n,den,parts=None):
    r={k:None for k in d['columns']}; r.update(C.common(GOOD,'synthetic','ratio_fixture'))
    r.update(record_id=rec,scope='day',date_basis='query_timestamp' if rec=='M09' else 'session_cohort_start',period_start=day,period_end=(dt.date.fromisoformat(day)+dt.timedelta(days=1)).isoformat(),record_type='metric',unit='percent',methodology_version='1.0',numerator=n,denominator=den,value=None if not den else 100*n/den)
    if parts is not None:
        a,b,c,e=parts; r.update(zip(A.M.COLS[-4:],parts)); r.update(unit='percentage_points',value=100*(a/b-c/e) if b and e else None)
    return C.checked(r,d)


def synthetic(defs):
    data={n:[] for n in defs if n!=REG}
    # Structural stress for every TSV field/type, not purported real KPI records.
    for n in data:
        if n not in C.J:
            d=defs[n]; data[n]=[shape_row(d,i) for i in (0,1)]
    # Real upstream statistical projection on the existing artificial fixture.
    for n,_,f,r in C.project_stats(*PRE.fixture_stats()):
        data[n].append(C.checked({**C.common(GOOD,'synthetic',f),**r},defs[n]))
    # Exact UInt128 stress, isolated by an artificial key, no statistical meaning.
    d=defs['mart_statistics']; r=shape_row(d,1); data['mart_statistics'].append(r)
    # Independent known-value KPI checks on a fixed synthetic two-day slice.
    d=defs[KPI]
    data[KPI]+= [metric(d,'M09','2020-01-06',50,100),metric(d,'M09','2020-01-07',90,900),metric(d,'M09','2020-01-08',0,0),metric(d,'M08','2020-01-06',None,None,(20,100,10,100)),metric(d,'M08','2020-01-07',None,None,(30,300,30,300))]
    # Two otherwise identical logical keys differing only in NULL vs sentinel date.
    r=shape_row(d,0); r.update(record_id='synthetic_null_key',period_start=None,period_end=None)
    data[KPI]+=[C.checked(r,d),C.checked(dict(r,period_start='1970-01-01'),d)]
    need(all(data.values()),'fixture_table_coverage'); au=C.Audit(defs,GOOD)
    for n,rs in data.items():
        for r in rs: au.feed(n,r)
        for _,body,count in C.batches(((n,r) for r in rs),max_rows=4): C.insert_payload(n,defs[n],body,count)
    au.finish({n:len(rs) for n,rs in data.items()}); return data


def normalized(r,d):
    need(set(r)==set(d['columns']),'server_columns')
    out={}
    for k,t in d['columns'].items():
        v=r[k]; b=C.base_type(t)
        # JSON may quote wide unsigned integers. Never go via float.
        if b.startswith('UInt') and isinstance(v,str):
            need(re.fullmatch(r'0|[1-9][0-9]*',v) is not None,'server_integer_syntax'); v=int(v)
        out[k]=C.valid(v,t)
    return out


def reconcile(expected,actual,d):
    def index(rs):
        result={}
        for raw in rs:
            r=normalized(raw,d); k=tuple(r[c] for c in d['key']); need(k not in result,'server_duplicate_key'); result[k]=r
        return result
    x,y=index(expected),index(actual); need(x.keys()==y.keys(),'server_missing_or_extra_key')
    for k,r in x.items():
        for c,t in d['columns'].items():
            a,b=r[c],y[k][c]
            if C.base_type(t)=='Float64' and a is not None and b is not None: need(abs(a-b)<=1e-9,'server_float_mismatch')
            else: need(a==b,'server_value_mismatch')


def rewrite(sql,name,target):
    need(re.fullmatch(r'mart_test_102b_[0-9a-f]{12}_[a-z0-9_]+',target) is not None,'test_namespace')
    old='analytics.'+C.ident(name); new='analytics.'+C.ident(target)
    need(sql.count(old)==1,'test_rewrite'); return sql.replace(old,new,1)


class Server:
    def __init__(self,defs,token):
        self.defs=defs; self.prefix='mart_test_102b_'+token+'_'; self.names={n:self.prefix+n[5:] for n in defs}; self.view=self.prefix+'published_kpi'
        self.targets=set(self.names.values())|{self.view}
    def ref(self,n):
        need(n in self.targets,'test_target'); return 'analytics.'+C.ident(n)
    def exec_ddl(self,sql,label):
        # Only caller-generated CREATE statements for freshly allocated test names.
        need(re.match(r'CREATE (TABLE|VIEW) analytics\.`'+self.prefix+r'[a-z0-9_]+`\s',sql) is not None,'test_ddl')
        A.run_command(A.CLIENT,label,sql.encode('utf-8'))
    def read(self,sql,label): return A.query(sql,label)
    def send(self,n,rs):
        d=self.defs[n]; name=self.names[n]
        if not rs: return
        for _,body,count in C.batches(((n,r) for r in rs),max_rows=4):
            if n==REG:
                need(count==1,'registry_batch'); C.checked(json.loads(body),d)
                sql=f'INSERT INTO analytics.{C.ident(n)} ({", ".join(C.ident(c) for c in d["columns"])}) SETTINGS input_format_skip_unknown_fields=0, input_format_allow_errors_num=0, input_format_allow_errors_ratio=0, input_format_null_as_default=0 FORMAT JSONEachRow'
            else:
                payload=C.insert_payload(n,d,body,count); head,_,tail=payload.partition(b'\n'); need(tail==body,'transport_payload'); sql=head.decode('utf-8')
            sql=rewrite(sql,n,name)
            # Query text is schema only; payload stays on stdin, not command line.
            client=A.CLIENT[:-1]+[A.CLIENT[-1]+' --query='+shlex.quote(sql)]
            A.run_command(client,'test_insert_'+n,body)
    def rows(self,n,build):
        need(build in (GOOD,PART),'test_build'); fields=', '.join(C.ident(c) for c in self.defs[n]['columns'])
        return self.read(f'SELECT {fields} FROM {self.ref(self.names[n])} WHERE build_id={B.quote_sql(build)}','test_read_'+n)
    def once(self,n,rs,build):
        existing=self.rows(n,build)
        if existing:
            reconcile(rs,existing,self.defs[n]); return 'reused'
        self.send(n,rs); reconcile(rs,self.rows(n,build),self.defs[n]); return 'inserted'


def reject(fn,label):
    try: fn()
    except A.Guard: return
    raise A.Guard(label)


def selftest():
    d={'key':['build_id','k'],'columns':{'build_id':'String','k':'UInt128','v':'Nullable(Float64)'}}
    r={'build_id':GOOD,'k':2**100+7,'v':None}; reconcile([r],[dict(r,k=str(r['k']))],d)
    reject(lambda:reconcile([r],[r,r],d),'duplicate_not_detected'); reject(lambda:reconcile([r],[],d),'missing_not_detected'); reject(lambda:reconcile([r],[dict(r,k=r['k']+1)],d),'wide_integer_not_detected'); reject(lambda:reconcile([r],[dict(r,v=0.)],d),'null_not_detected')
    reject(lambda:normalized(dict(r,k=float(r['k'])),d),'float_integer_not_detected')
    t='mart_test_102b_012345abcdef_kpi'; need(rewrite('CREATE TABLE analytics.`mart_kpi` (x UInt64)','mart_kpi',t).startswith('CREATE TABLE analytics.`'+t+'`'),'rewrite_guard')
    reject(lambda:rewrite('CREATE TABLE analytics.`mart_kpi` (x UInt64)','mart_kpi','mart_kpi'),'namespace_not_detected')
    print('102b_offline_reconciliation_and_namespace_guards: PASS; server_tested=false',flush=True)


def integration():
    start=time.monotonic(); need(A.git('rev-parse','HEAD').strip()==A.HEAD,'head'); status=A.git('status','--porcelain=v1','--untracked-files=normal'); need(not A.git('ls-files','--','data/'),'tracked_local_data')
    defs,fp=pinned(); data=synthetic(defs); print('102b_pinned_schema_and_synthetic_rows: PASS',flush=True)
    env=A.query('SELECT currentDatabase() AS db,currentUser() AS usr,version() AS ver','test_environment'); need(env==[dict(db='analytics',usr='analyst',ver='26.8.59.11')],'server_identity')
    B.review_grants(); token=uuid.uuid4().hex[:12]; s=Server(defs,token)
    need(not s.read('SELECT name FROM system.tables WHERE database=\'analytics\' AND startsWith(name,'+B.quote_sql(s.prefix)+')','test_namespace_inventory'),'test_namespace_exists')
    run=P.MET/('marts_102b_'+dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'_'+token); rel=run.relative_to(ROOT).as_posix()
    for f in ('test_objects.json','manifest.json'): need(subprocess.run(['git','check-ignore','-q','--',rel+'/'+f],cwd=ROOT).returncode==0,'ignore')
    run.mkdir(exist_ok=False); P.dump(run/'test_objects.json',dict(prefix=s.prefix,tables=s.names,view=s.view,synthetic_only=True)); print('local_run_directory: '+rel,flush=True)
    for n,d in sorted(defs.items()):
        s.exec_ddl(rewrite(C.ddl(n,d),n,s.names[n]),'test_create_'+n)
        ds=s.read('DESCRIBE TABLE '+s.ref(s.names[n]),'test_describe_'+n)
        need([(r['name'],r['type']) for r in ds]==list(d['columns'].items()),'test_schema_'+n)
        engine=s.read('SELECT engine FROM system.tables WHERE database=\'analytics\' AND name='+B.quote_sql(s.names[n]),'test_engine_'+n); need(engine==[{'engine':'MergeTree'}],'test_engine')
        if n!=REG: need(s.once(n,data[n],GOOD)=='inserted','fresh_load')
        print('102b_'+n+': PASS',flush=True)
    # Independent SQL aggregates; fixed slice excludes structural stress records.
    k=s.ref(s.names[KPI]); filt="build_id='synthetic_complete' AND source_file='ratio_fixture' AND record_id="
    got=s.read(f"SELECT sum(numerator) AS n,sum(denominator) AS d,100*sum(numerator)/nullIf(sum(denominator),0) AS rate FROM {k} WHERE {filt}'M09'",'test_weighted_ratio')
    need(len(got)==1 and int(got[0]['n'])==140 and int(got[0]['d'])==1000 and abs(got[0]['rate']-14.)<1e-9,'weighted_ratio')
    a,b,c,e=map(C.ident,A.M.COLS[-4:]); got=s.read(f"SELECT 100*(sum({a})/nullIf(sum({b}),0)-sum({c})/nullIf(sum({e}),0)) AS pp FROM {k} WHERE {filt}'M08'",'test_m08')
    need(len(got)==1 and abs(got[0]['pp']-2.5)<1e-9,'m08_sql')
    got=s.read(f"SELECT 100*numerator/nullIf(denominator,0) AS rate FROM {k} WHERE {filt}'M09' AND period_start=toDate32('2020-01-08')",'test_zero_denominator'); need(got==[{'rate':None}],'zero_denominator')
    got=s.read(f"SELECT count() AS n, countIf(isNull(period_start)) AS z FROM {k} WHERE build_id='{GOOD}' AND record_id='synthetic_null_key'",'test_null_key'); need(len(got)==1 and int(got[0]['n'])==2 and int(got[0]['z'])==1,'null_key_distinction')
    print('102b_sql_ratio_m08_null_and_zero: PASS',flush=True)
    # Replay every table: no INSERT when complete, verified match; partial never auto-appended.
    for n,rs in data.items(): need(s.once(n,rs,GOOD)=='reused','idempotence')
    partial=[dict(data[KPI][0],build_id=PART)]; s.send(KPI,partial)
    reject(lambda:s.once(KPI,partial+[dict(data[KPI][1],build_id=PART)],PART),'partial_retry_not_rejected')
    # Duplicate on intentionally invalid test build, not in complete build.
    s.send(KPI,partial); reject(lambda:reconcile(partial,s.rows(KPI,PART),defs[KPI]),'server_duplicate_not_rejected')
    print('102b_idempotence_partial_and_duplicate: PASS',flush=True)
    reg=s.ref(s.names[REG]); view=s.ref(s.view)
    s.exec_ddl(f"CREATE VIEW {view} AS SELECT * FROM {k} WHERE build_id IN (SELECT build_id FROM {reg} WHERE status='PASS')",'test_create_view')
    def visible(): return s.read('SELECT build_id,count() AS n FROM '+view+' GROUP BY build_id','test_visible')
    need(visible()==[],'unregistered_visible'); fp.stable()
    # Complete marker only after validating every table. This is a synthetic registry.
    for n,rs in data.items(): reconcile(rs,s.rows(n,GOOD),defs[n])
    need(s.rows(REG,GOOD)==[],'registry_already_registered')
    marker=dict(build_id=GOOD,schema_sha256=P.sha(P.MET/PIN/'schema.json'),input_plan_sha256=hashlib.sha256(b'synthetic_fixture').hexdigest(),reconciliation_sha256=hashlib.sha256(b'synthetic_roundtrip_pass').hexdigest(),registered_utc=dt.datetime.now(dt.timezone.utc).isoformat(),status='PASS')
    s.send(REG,[marker]); reconcile([marker],s.rows(REG,GOOD),defs[REG]); v=visible(); need(len(v)==1 and v[0]['build_id']==GOOD and int(v[0]['n'])==len(data[KPI]),'publication_visibility')
    need(s.rows(REG,PART)==[],'partial_registered'); print('102b_registry_and_view_visibility: PASS',flush=True)
    fp.stable(); need(A.git('rev-parse','HEAD').strip()==A.HEAD and A.git('status','--porcelain=v1','--untracked-files=normal')==status,'git_changed')
    P.dump(run/'manifest.json',dict(stage='10.2b',checks='PASS',pinned_prepare=PIN,inputs_sha256=fp.hashes,outputs_sha256={'test_objects.json':P.sha(run/'test_objects.json')},server_tested=True,synthetic_only=True,production_ddl=False,production_loaded=False,objects_retained=True,wall_seconds=time.monotonic()-start))
    print('stage10_102b_integration: PASS; server_tested=true; synthetic_only=true; production_ddl=false; production_loaded=false',flush=True)


if __name__=='__main__':
    ap=argparse.ArgumentParser(); m=ap.add_mutually_exclusive_group(required=True); m.add_argument('--reference-only',action='store_true'); m.add_argument('--integration',action='store_true'); args=ap.parse_args()
    try:
        selftest()
        if args.integration: integration()
    except (Exception,KeyboardInterrupt) as e:
        print('stage10_102b: STOP ('+(str(e) if isinstance(e,A.Guard) else type(e).__name__)+'); no automatic cleanup or retry',file=sys.stderr,flush=True); sys.exit(1)
