"""10.1b: read-only schema review and physical plan. No DDL or data load."""
import argparse, csv, datetime as dt, json, math, re, subprocess, sys, time, uuid
from pathlib import Path
import run_marts_101a as A
P=A.P; ROOT=A.ROOT; need=A.need; NULL=A.NULL
BASE=A.BASE; FUN=A.FUN; SEG=A.SEG
PIN='marts_101a_20261214T041219Z_ed1a5eff'
# (table, exact logical key within build). Different shape, different table.
def spec(k,n):
    if k=='06': return ('mart_kpi_boundary_comparison',('scope','record_id')) if n=='boundary_comparison.tsv' else ('mart_kpi',BASE)
    if k=='078':
        special={
            'model_comparison.tsv':('mart_model_comparison',('model_id','record_id','stage')),
            'model_coverage.tsv':('mart_model_coverage',('model_id','diagnostic')),
            'boundary_comparison.tsv':('mart_funnel_boundary_comparison',('scope','record_id','model_id','stage','rate_type')),
            'boundary_populations.tsv':('mart_boundary_population',('scope',)),
            'session_population_dynamics.tsv':('mart_population',FUN)}
        if n in special: return special[n]
        if n.startswith('funnel_'): return 'mart_funnel',FUN+('stage',)
        if n.startswith('attribution_coverage_'): return 'mart_attribution_coverage',FUN+('status',)
        if n.startswith('attribution_'): return 'mart_attribution',FUN
    if k in ('082','083','084','085'):
        return ('mart_segment_funnel',SEG+('stage',)) if 'funnel' in n else ('mart_segment_kpi',SEG)
    if k=='086': return ('mart_opportunity' if n=='opportunity_snapshot.tsv' else 'mart_opportunity_week',SEG+('stage',))
    raise A.Guard('unmapped_tsv')
TEXT=set('record_id record_type scope date_basis model_id unit methodology_version segment_type segment_status segment_key denominator_status cumulative_denominator_status step_denominator_status status diagnostic rate_type delta_unit reference_rule weekly_status shortlist_family'.split())
DATES={'period_start','period_end'}
UINT=set('numerator denominator stage sessions_count cumulative_denominator step_denominator loss_count population_denominator baseline_numerator baseline_denominator scenario_numerator scenario_denominator excluded_sessions excluded_queries reference_peer_count reference_numerator reference_denominator rank_within_group weekly_comparable weekly_below_reference weekly_comparable_denominator'.split())|set(A.M.COLS[-4:])
FLOAT=set('value cumulative_rate step_rate loss_rate known_empty_rate unknown_rate coverage_percent baseline_value scenario_value delta delta_pp excluded_session_percent excluded_query_percent excluded_sessions_rate excluded_queries_rate value_percent reference_percent gap_pp opportunity_count weekly_comparable_coverage_percent'.split())
BOOL={'eligible_for_weekly_screen'}
NULL_KEY={'period_start','stage','segment_key'} # stage nullable in comparison and opportunity only

def kind(c):
    if c in TEXT: return 'String'
    if c in DATES: return 'Date32'
    if c in BOOL or c=='stage': return 'UInt8'
    if c in UINT or re.fullmatch(r'd_[a-z0-9_]+',c): return 'UInt64'
    if c in FLOAT: return 'Float64'
    raise A.Guard('unclassified_header')

def typed(c,v):
    t=kind(c)
    if v==NULL: return None
    if t=='String':
        need(bool(v) and not any(ord(x)<32 for x in v),'invalid_string')
        return v
    if c in BOOL:
        need(v in ('True','False','0','1'),'invalid_bool'); return int(v in ('True','1'))
    if t=='Date32':
        d=dt.date.fromisoformat(v); need(d.isoformat()==v and 1900<=d.year<=2299,'date_range'); return v
    if t.startswith('UInt'):
        need(bool(re.fullmatch(r'[0-9]+',v)),'integer_syntax'); n=int(v); need(n<2**(8 if t=='UInt8' else 64),'integer_range')
        if c=='stage': need(1<=n<=4,'stage_range')
        return n
    n=float(v); need(math.isfinite(n),'nonfinite'); return n

def near(v,e):
    need(v is None if e is None else v is not None and abs(v-e)<=1e-9,'formula_mismatch')
def rate(n,d,f=100): return None if d==0 else f*n/d

def validate_row(table,r):
    if 'methodology_version' in r: need(r['methodology_version']=='1.0','methodology')
    if r.get('record_id') in ('M10','M16','M17'): raise A.Guard('blocked_metric')
    if 'period_end' in r and 'period_start' in r:
        s,e=r['period_start'],r['period_end']; need((s is None)==(e is None),'period_null_pair')
        if s is not None:
            scope=r['scope']; start=dt.date.fromisoformat(s); end=dt.date.fromisoformat(e)
            need(scope in ('day','week') and end-start==dt.timedelta(days=1 if scope=='day' else 7),'period_length')
            need(scope!='week' or start.weekday()==0,'week_start')
    if 'segment_key' in r:
        need((r['segment_status']=='present')==(r['segment_key'] is not None),'segment_null_status')
    if table in ('mart_kpi','mart_segment_kpi','mart_attribution','mart_attribution_coverage'):
        n,d,v=r['numerator'],r['denominator'],r['value']; u=r['unit']
        if r['record_id']=='M08':
            a,b,c,e=(r[x] for x in A.M.COLS[-4:]); need(n is None and d is None and all(x is not None for x in (a,b,c,e)) and a<=b and c<=e,'m08_components'); near(v,100*(a/b-c/e) if b and e else None)
        elif u=='percent':
            need(n is not None and d is not None and n<=d,'ratio_bounds'); near(v,rate(n,d))
        elif u in ('queries_per_session','entries_per_query'):
            need(n is not None and d is not None,'mean_components'); near(v,rate(n,d,1))
        elif u in ('sessions','queries','rows'):
            need(n is not None and d is None,'count_components'); near(v,n)
        else: raise A.Guard('unexpected_unit')
    if table in ('mart_funnel','mart_segment_funnel'):
        n,d,p=r['sessions_count'],r['cumulative_denominator'],r['step_denominator']; need(all(x is not None for x in (n,d,p)) and n<=p<=d,'funnel_bounds')
        near(r['cumulative_rate'],rate(n,d)); near(r['step_rate'],rate(n,p))
        if r['stage']==1: need(n==p==d and r['loss_count'] is None and r['loss_rate'] is None,'stage1')
        else: need(r['loss_count']==p-n,'loss_count'); near(r['loss_rate'],rate(p-n,p))

def inspect_tsv(path,table,key,header,seen,dictionary):
    with path.open(encoding='utf-8-sig',newline='') as f:
        rd=csv.DictReader(f,delimiter='\t',strict=True); fields=rd.fieldnames or []
        need(fields==header and len(fields)==len(set(fields)) and set(key)<=set(fields),'header_or_key')
        for c in fields: kind(c)
        total=0
        for raw in rd:
            need(None not in raw and None not in raw.values(),'row_width')
            r={c:typed(c,raw[c]) for c in fields}; kk=tuple(r[c] for c in key)
            need(all(v is not None or c in NULL_KEY for c,v in zip(key,kk)),'null_key')
            need(kk not in seen,'cross_file_duplicate'); seen.add(kk)
            validate_row(table,r)
            if 'segment_key' in r: need(tuple(r[c] for c in ('segment_type','segment_status','segment_key')) in dictionary,'dictionary_membership')
            total+=1
        return total

def quote_sql(s): return "'"+s.replace('\\','\\\\').replace("'","\\'")+"'"
def select_body(s):
    # Only CREATE VIEW definitions from controlled SQL or SHOW CREATE. Header may include column list / SQL SECURITY.
    m=re.search(r'\bAS\s+(?=WITH\b|SELECT\b)',s,re.I)
    need(m is not None,'view_select_missing'); return s[m.end():].split(';',1)[0].strip()

def canonical(sql,label):
    rows=A.query('SELECT formatQuery('+quote_sql(sql)+') AS canonical',label)
    need(len(rows)==1 and isinstance(rows[0].get('canonical'),str),'canonical_response'); return rows[0]['canonical']

GRANT_PERMS=('CREATE TABLE','CREATE VIEW','INSERT','SELECT')
GRANT_SETTINGS="SELECT toUInt64(getSetting('readonly')) AS readonly, toUInt8(getSetting('allow_ddl')) AS allow_ddl"

def grant_probe(perm):
    # Only fixed inspection statements in the user's ordinary session. No SET,
    # GRANT, DDL, INSERT or arbitrary SQL. Do not override server profile limits.
    if perm is None:
        sql=GRANT_SETTINGS
    else:
        need(perm in GRANT_PERMS,'grant_probe_not_allowlisted')
        sql='CHECK GRANT '+perm+' ON analytics.*'
    return [json.loads(x) for x in A.run_command(A.CLIENT,'grant_probe',sql.encode('utf-8')).splitlines() if x.strip()]

def numeric_flag(v, allowed, label, boolean=False):
    # JSONEachRow can encode integers as strings; Bool as true/false.
    if type(v) is bool:
        need(boolean,label); v=int(v)
    elif type(v) is str:
        if boolean and v in ('true','false','True','False'):
            v=int(v.lower()=='true')
        else:
            need(v in tuple(str(n) for n in allowed),label); v=int(v)
    need(type(v) is int and v in allowed,label)
    return v

def grant_value(rs):
    need(len(rs)==1 and isinstance(rs[0],dict) and len(rs[0])==1,'grant_response')
    return numeric_flag(next(iter(rs[0].values())),(0,1),'grant_response_value',True)==1

def grant_settings_values(rs):
    need(len(rs)==1 and isinstance(rs[0],dict) and set(rs[0])=={'readonly','allow_ddl'},'grant_settings_response')
    ro=numeric_flag(rs[0]['readonly'],(0,1,2),'grant_readonly_value')
    ddl=numeric_flag(rs[0]['allow_ddl'],(0,1),'grant_allow_ddl_value',True)
    return ro,ddl

def review_grants():
    ro,ddl=grant_settings_values(grant_probe(None))
    print(f'grant_session_settings: readonly={ro}; allow_ddl={ddl}',flush=True)
    grants={}
    for perm in GRANT_PERMS:
        constrained=grant_value(A.query('CHECK GRANT '+perm+' ON analytics.*','check_grant_readonly'))
        ordinary=grant_value(grant_probe(perm)); grants[perm]=ordinary
        print('grant_'+perm.lower().replace(' ','_')+': readonly='+str(int(constrained))+'; default='+str(int(ordinary)),flush=True)
    need(ro==0 and ddl==1,'default_session_write_settings_restricted')
    need(all(grants.values()),'required_database_grant_missing')
    return grants

def grant_selftest():
    from unittest.mock import patch
    from contextlib import redirect_stdout
    from io import StringIO
    def reject(f,label):
        try: f()
        except A.Guard as e:
            need(str(e)==label,'grant_test_wrong_guard'); return
        raise A.Guard('grant_test_negative_not_rejected')
    for ro in (0,'0'):
        for ddl in (1,'1',True,'true','True'):
            need(grant_settings_values([{'readonly':ro,'allow_ddl':ddl}])==(0,1),'grant_settings_positive')
    for ddl in (0,'0',False,'false','False'):
        need(grant_settings_values([{'readonly':'2','allow_ddl':ddl}])==(2,0),'grant_settings_restricted')
    for v in (None,2,'yes',1.0,[],{}):
        reject(lambda:grant_settings_values([{'readonly':0,'allow_ddl':v}]),'grant_allow_ddl_value')
    for v in (True,False,None,3,'true',0.0):
        reject(lambda:grant_settings_values([{'readonly':v,'allow_ddl':1}]),'grant_readonly_value')
    for v in (True,'true',1,'1'):
        need(grant_value([{'result':v}]),'grant_positive')
    for v in (False,'false',0,'0'):
        need(not grant_value([{'result':v}]),'grant_negative')
    def run(ro=0,ddl=True,missing=None):
        def probe(perm):
            return [{'readonly':ro,'allow_ddl':ddl}] if perm is None else [{'result':perm!=missing}]
        with patch(__name__+'.grant_probe',side_effect=probe), patch.object(A,'query',side_effect=lambda sql,label:[{'result':sql.startswith('CHECK GRANT SELECT ')}]), redirect_stdout(StringIO()):
            return review_grants()
    need(all(run().values()),'grant_mock_default')
    reject(lambda:run(ro=1),'default_session_write_settings_restricted')
    reject(lambda:run(ddl=False),'default_session_write_settings_restricted')
    reject(lambda:run(missing='INSERT'),'required_database_grant_missing')
    reject(lambda:grant_probe('DROP TABLE'),'grant_probe_not_allowlisted')
    print('101b_grant_json_and_policy_guards: PASS; server_tested=false',flush=True)

def review_db(db,old):
    need(db['show_create']==old['show_create'] and db['describe']==old['describe'] and db['grants']==old['grants'],'inventory_schema_or_grants_changed')
    refs={f'stg_{s}':ROOT/'sql/quality/staging'/f'01_create_{s}.sql' for s in A.RAW_FIELDS}
    refs['int_session_population']=ROOT/'sql/metrics/01_session_population.sql'
    for name,p in refs.items():
        actual=select_body(db['show_create'][name][0]['statement']); expected=select_body(p.read_text(encoding='utf-8-sig'))
        need(canonical(actual,'live_view_parse')==canonical(expected,'source_view_parse'),'view_definition_mismatch_'+name)
        print('view_definition_'+name+': PASS',flush=True)
    rows=A.query("SELECT name,sorting_key,partition_key,primary_key FROM system.tables WHERE database='analytics' AND name IN ('raw_browsing','raw_search','raw_products')",'raw_keys')
    need(len(rows)==3 and all(r['sorting_key'].replace(' ','').strip('()')=='source_file_version,source_row_number' and r['primary_key'].replace(' ','').strip('()')=='source_file_version,source_row_number' and not r['partition_key'] for r in rows),'raw_key_definition')
    grants=review_grants()
    print('view_definitions_raw_keys_and_grants: PASS; writes_not_tested=true',flush=True)
    return grants

def build_plan(g,inventory):
    dic=set(A.B.dictionary(P.load(g.dirs['081c']/'segment_dictionary.json')))
    import run_segmentation_081_membership as membership
    import run_segmentation_084 as session
    dic.update(('result_size',x,None) if x in ('missing','invalid') else ('result_size','present',x) for x in membership.SIZES)
    dic.update((t,'present',x) for t,bins in session.BINS.items() for x in bins)
    tables={}; seen={}
    for k,names in A.FILES.items():
        for n in names:
            if not n.endswith('.tsv'): continue
            table,key=spec(k,n); p=g.dirs[k]/n; rel=g.rel(p); info=inventory[rel]; header=info['header']
            t=tables.setdefault(table,dict(key=list(key),sources=[],columns={},rows=0,source_bytes=0)); need(t['key']==list(key),'table_key_conflict')
            try: count=inspect_tsv(p,table,key,header,seen.setdefault(table,set()),dic)
            except A.Guard as e: raise A.Guard(k+'_'+n+'_'+str(e)) from None
            need(count==info['rows'],'inventory_row_count')
            t['rows']+=count; t['source_bytes']+=p.stat().st_size
            t['sources'].append(dict(run=k,file=n,header=header,rows=count))
            for c in header:
                typ=kind(c); t['columns'][c]=typ if c in key and c not in NULL_KEY else 'Nullable('+typ+')'
    for t in tables.values():
        # No nullable primary-key columns; null-aware expressions generated at 10.2.
        t['order_by_logical']=['build_id']+t['key']; t['columns']={'build_id':'String','source_run':'String','source_file':'String',**t['columns']}
    return tables

def stats_inventory(g):
    # Compact JSON only. Upstream R.validate already reconciled frozen comparisons,
    # peers, Holm, sensitivity and prospective design. Here freeze physical key sets.
    inf=P.load(g.dirs['093']/'inference.json'); sens=P.load(g.dirs['094']/'sensitivity.json'); exp=P.load(g.dirs['095']/'experiment_design.json')
    def key(r):
        c=r['comparison']; k=(c['record_id'],c['segment_type'],c['entry_index'])
        need(isinstance(k[0],str) and isinstance(k[1],str) and type(k[2]) is int and 0<=k[2]<2**64,'comparison_key_type'); return k
    def unique(keys):
        ks=list(keys); need(len(ks)==len(set(ks)),'json_duplicate_key'); return set(ks)
    ik=unique(key(r) for r in inf['records']); pk=unique(key(r)+(p['component_id'],) for r in inf['records'] for p in r['peers'])
    sk=unique(key(r)+(r['scenario'],) for r in sens['records']); sp=unique(key(r)+(r['scenario'],p['component_id']) for r in sens['records'] for p in r['peer_components'])
    ek=unique(key(r) for r in exp['screening']); summary=unique(key(r) for r in sens['summaries'])
    need({k[:3] for k in sk}<=ik and {k[:3] for k in pk}<=ik and {k[:4] for k in sp}<=sk and {k[:3]+(k[4],) for k in sp}<=pk and ek==summary and ek<=ik,'json_parent_key')
    for r in inf['records']:
        for d in [r['focal'],*r['peers'],r['pooled_reference']]:
            if d is None: continue
            for c in ('n','d','contributing_clusters','max_d','event_clusters','failure_clusters','sum_d_squared'):
                x=d[c]; need(type(x) is int and 0<=x<2**(128 if c=='sum_d_squared' else 64),'json_component_range')
    sc=unique(tuple(r[c] for c in ('baseline_percent','mde_pp','power_target','alpha')) for r in exp['sample_size_scenarios'])
    need(exp['experiment_status']=='not_run' and inf['analysis_status']=='exploratory','json_status')
    c=['record_id','segment_type','entry_index']
    return {n:dict(key=k,rows=z,source=src) for n,k,z,src in (
        ('mart_statistics',c,len(ik),'093/inference.json'),('mart_statistics_peers',c+['component_id'],len(pk),'093/inference.json + 092a/component_index.json'),
        ('mart_sensitivity',c+['scenario'],len(sk),'094/sensitivity.json'),('mart_sensitivity_peers',c+['scenario','component_id'],len(sp),'094/sensitivity.json'),
        ('mart_experiment_screening',c,len(ek),'095/experiment_design.json'),('mart_experiment_design',[],1,'095/experiment_design.json'),
        ('mart_experiment_scenarios',['scenario_index'],len(sc),'095/experiment_design.json'))}


def fixture_roundtrip():
    import tempfile
    import finalize_funnel_078 as F
    import run_segmentation_083 as Q
    import run_segmentation_084 as S
    import run_funnel_071_production as W
    b,q=F.S.normalize(F.S.load('metrics_synthetic_fixture.json'))
    links={m:sorted(F.D.ref.oracle(b,q,m),key=F.bd.attr.AK) for m in F.MOD}
    times=F.D.fixture_times(b,q); sessions=F.bd.m74.source_sessions(b,q); stream=F.bd.m74.fixture_stream(b,q)
    f13,_=F.S.oracle(b,q); f14,_=F.D.m14.reference(b,q); f15,primary,*_=F.bd.m15ref.reference(b,q)
    mf=[]; mm=[]
    for m,ls in links.items():
        _,_,ff,met=F.D.ref.snapshot(b,q,ls,m); mf.extend(ff); mm.extend(met)
    fs,ms=F.snapshot(f13,f14,f15,mf,mm,primary)
    acc=F.D.process(iter(sessions),iter(times),iter(stream),{m:iter(ls) for m,ls in links.items()}); df,dm,dc,dp=F.D.output(acc)
    weak=sorted(F.bd.m15ref.inclusive_reference(b,q),key=F.bd.attr.AK)
    comps,_=F.bd.aggregate(iter(sessions),iter(times),iter(stream),iter(links['last_touch']),iter(weak),F.bd.bounds(times)); bf,bm,bc,bp,cmp=F.bd.render(comps)
    groups,_,_=S.accumulate(*S.synthetic_inputs(b,q)); qq,_=Q.synthetic_rows()
    ss=list(S.metrics(groups)); sf=list(S.funnels(groups)); qs=list(Q.records(Q.primary(qq)))
    dic={(r['segment_type'],r['segment_status'],None if r['segment_key'] is None else str(r['segment_key'])) for r in ss+sf+qs}
    fixtures=[('078','funnel_snapshot.tsv',fs),('078','attribution_snapshot.tsv',ms),('078','funnel_dynamics.tsv',df),('078','attribution_dynamics.tsv',dm),('078','attribution_coverage_dynamics.tsv',dc),('078','session_population_dynamics.tsv',dp),('078','funnel_boundary.tsv',bf),('078','attribution_boundary.tsv',bm),('078','attribution_coverage_boundary.tsv',bc),('078','boundary_populations.tsv',bp),('078','boundary_comparison.tsv',cmp),('084','session_snapshot.tsv',ss),('084','session_funnel_snapshot.tsv',sf),('083','result_size_snapshot.tsv',qs)]
    seen={}
    with tempfile.TemporaryDirectory() as d:
        for k,n,rows in fixtures:
            table,key=spec(k,n); p=Path(d)/n
            if k=='078' and n=='funnel_snapshot.tsv': F.write_union(p,rows,F.FKEY)
            else: W.save_tsv(p,rows)
            with p.open(encoding='utf-8',newline='') as f: header=next(csv.reader(f,delimiter='\t'))
            need(inspect_tsv(p,table,key,header,seen.setdefault(table,set()),dic)==len(rows),'fixture_roundtrip_count')
    print('101b_upstream_fixture_roundtrip: PASS; server_tested=false',flush=True)


def selftest():
    import tempfile
    need(typed('stage','4')==4 and typed('eligible_for_weekly_screen','False')==0 and typed('value',NULL) is None,'synthetic_types')
    def reject(f):
        try: f()
        except (A.Guard,ValueError): return
        raise A.Guard('negative_not_rejected')
    for c,v in [('numerator','-1'),('stage','5'),('value','nan'),('denominator',str(2**64)),('unknown_field','1')]: reject(lambda:typed(c,v))
    need(select_body('CREATE VIEW x (a UInt8) AS SELECT 1;')=='SELECT 1','select_body')
    r=dict(record_id='M09',numerator=1,denominator=2,value=50.,unit='percent'); validate_row('mart_kpi',r); reject(lambda:validate_row('mart_kpi',dict(r,value=51.)))
    m=dict(record_id='M08',numerator=None,denominator=None,value=10.,unit='percentage_points',**dict(zip(A.M.COLS[-4:],(2,10,1,10))))
    validate_row('mart_kpi',m); reject(lambda:validate_row('mart_kpi',dict(m,value=0.)))
    with tempfile.TemporaryDirectory() as d:
        p=Path(d)/'a.tsv'; p.write_text('record_id\tscope\nM01\tbaseline\n',encoding='utf-8'); seen=set()
        need(inspect_tsv(p,'mart_kpi_boundary_comparison',('scope','record_id'),['record_id','scope'],seen,{})==1,'fixture_read')
        reject(lambda:inspect_tsv(p,'mart_kpi_boundary_comparison',('scope','record_id'),['record_id','scope'],seen,{}))
    print('101b_synthetic_contract_guards: PASS; server_tested=false',flush=True)

def production():
    start=time.monotonic(); need(A.git('rev-parse','HEAD').strip()==A.HEAD,'head'); status=A.git('status','--porcelain=v1','--untracked-files=normal')
    prev=P.MET/PIN; g,ref,inventory=A.source_gate(); g.fp.digest(prev/'manifest.json'); man=P.load(prev/'manifest.json'); need(man['checks']=='PASS' and man['stage']=='10.1a','preflight_manifest'); g.fp.verify(prev/'inventory.json',man['outputs_sha256']['inventory.json'],'preflight_inventory_hash'); old=P.load(prev/'inventory.json')
    prior=P.normalized(man['inputs_sha256']); g.fp.verify(Path(A.__file__),prior.get('scripts/run_marts_101a.py'),'preflight_runner_hash'); need(all(prior.get(k)==v for k,v in g.fp.hashes.items() if not k.startswith('data/metrics/'+PIN+'/')),'preflight_input_chain')
    need(inventory==old['inputs'],'compact_inventory_changed')
    tables=build_plan(g,inventory); print('typed_tsv_and_physical_keys: PASS',flush=True)
    stats=stats_inventory(g); print('statistics_physical_keys_and_component_ranges: PASS',flush=True)
    db=A.db_inventory(ref); grants=review_db(db,old['db'])
    for p in (Path(__file__),Path(A.__file__),ROOT/'docs/marts_dictionary.md',ROOT/'docs/bi_semantic_contract.md',ROOT/'sql/marts/README.md'): g.fp.digest(p)
    g.fp.stable(); need(A.git('rev-parse','HEAD').strip()==A.HEAD and A.git('status','--porcelain=v1','--untracked-files=normal')==status,'git_changed')
    run=P.MET/('marts_101b_'+dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'_'+uuid.uuid4().hex[:8]); rel=run.relative_to(ROOT).as_posix()
    for n in ('physical_plan.json','manifest.json'): need(subprocess.run(['git','check-ignore','-q','--',rel+'/'+n],cwd=ROOT).returncode==0,'ignore')
    run.mkdir(exist_ok=False)
    P.dump(run/'physical_plan.json',dict(stage='10.1b',head=A.HEAD,pinned_preflight=PIN,engine='MergeTree',partitioning='none',pinned_runs=A.RUNS,tsv_tables=tables,stats_tables=stats,publication='single explicit build_id selection; no automatic latest; append-only build registry proposal',grants=grants,resources=old['resources'],limitations=['No database writes or storage benchmark','TSV types and keys reviewed; statistics JSON keys and count ranges checked; full JSON projection and target column roundtrip pending 10.2','Grant check not actual write authorization','No full raw fingerprint']))
    P.dump(run/'manifest.json',dict(stage='10.1b',checks='PASS',methodology_version='1.0',protocol_version='0.1',inputs_sha256=g.fp.hashes,outputs_sha256={'physical_plan.json':P.sha(run/'physical_plan.json')},wall_seconds=time.monotonic()-start))
    print('local_run_directory: '+rel,flush=True); print('stage10_101b_design: PASS; ddl_executed=false; data_loaded=false; write_approval_pending=true',flush=True)

if __name__=='__main__':
    ap=argparse.ArgumentParser(); m=ap.add_mutually_exclusive_group(required=True); m.add_argument('--reference-only',action='store_true'); m.add_argument('--review',action='store_true'); args=ap.parse_args()
    try:
        selftest(); grant_selftest(); fixture_roundtrip()
        if args.review: production()
    except (Exception,KeyboardInterrupt) as e:
        print('stage10_101b: STOP ('+(str(e) if isinstance(e,A.Guard) else type(e).__name__)+')',file=sys.stderr,flush=True); sys.exit(1)
