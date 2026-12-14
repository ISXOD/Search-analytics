"""Stage 10.2a. Pure schema/transport code; no connection or database writes."""
import csv
import datetime as dt
import json
import math
import re
import run_marts_101b as B

A=B.A; need=A.need
PIN='marts_101b_20261214T042841Z_d4b8fb5e'
COMMON={'build_id':'String','source_run':'String','source_file':'String'}
CK={'record_id':'String','segment_type':'String','entry_index':'UInt64'}

def cols(names, typ): return dict.fromkeys(names.split(),typ)
def nullable(typ): return 'Nullable('+typ+')'
DIAG={**cols('n d contributing_clusters max_d event_clusters failure_clusters','UInt64'), 'sum_d_squared':'UInt128', **cols('effective_clusters max_denominator_share',nullable('Float64'))}
def prefix(d,p,optional=False):
    return {p+k:nullable(t) if optional and not t.startswith('Nullable(') else t for k,t in d.items()}
RATE=cols('rate_percent reference_percent gap_pp relative_gap_percent coverage_percent',nullable('Float64'))
REF=cols('reference_n reference_d',nullable('UInt64'))
CI=cols('ci_low_pp ci_high_pp',nullable('Float64'))
SUMMARY={**cols('all_positive any_undefined any_small','UInt8'),'scenario_count':'UInt64'}
SIZE={**cols('baseline_percent treatment_percent mde_pp relative_mde_percent alpha power_target normal_approx_power expected_control_events expected_treatment_events','Float64'),**cols('n_per_arm total_n independent_power_inversion_n','UInt64')}
DESIGN_TEXT=cols('source eligibility treatment control assignment unit exposure outcome hypothesis gate missing srm stopping baseline assignment_risk','String')
J={
'mart_statistics':(CK,{**cols('rule segment_status status analysis_status','String'),'p_reason':nullable('String'),'segment_key':nullable('String'),'exclusion_reason':nullable('String'),**cols('selected in_family','UInt8'),**prefix(DIAG,'focal_'),**prefix(DIAG,'pooled_',True),'union_clusters':nullable('UInt64'),'population_denominator':'UInt64',**RATE,**REF,**CI,**cols('se_pp p_raw p_holm',nullable('Float64')),'holm_reject_exploratory':nullable('UInt8'),'flags':'Array(String)','family_size':'UInt64'}),
'mart_statistics_peers':({**CK,'component_id':'UInt64'},{**DIAG,**cols('peer_segment_type peer_segment_status','String'),'peer_segment_key':nullable('String')}),
'mart_sensitivity':({**CK,'scenario':'String'},{**cols('rule direction status','String'),**cols('focal_n focal_d population_denominator','UInt64'),**REF,**RATE,'delta_gap_pp':nullable('Float64'),'small_focal_or_peer':'UInt8',**cols('excluded_sessions excluded_queries',nullable('UInt64'))}),
'mart_sensitivity_peers':({**CK,'scenario':'String','component_id':'UInt64'},cols('n d','UInt64')),
'mart_experiment_screening':(CK,{'selection_order':'UInt64','segment_key':nullable('String'),'gap_pp':nullable('Float64'),**CI,'p_holm':nullable('Float64'),'inference_status':'String','flags':'Array(String)','screen_pass':'UInt8','reasons':'Array(String)',**SUMMARY}),
'mart_experiment_design':({}, {'experiment_status':'String','status':'String',**prefix(CK,'candidate_',True),**DESIGN_TEXT,'guardrails_json':'String','limitations':'Array(String)','primary_alpha':'Float64','primary_power':'Float64','primary_mde_pp':'Float64','primary_illustrative_minimum_useful_pp':'Float64','primary_allocation':'String',**prefix(SIZE,'planning_')}),
'mart_experiment_scenarios':({'scenario_index':'UInt64'},{**SIZE,'experiment_status':'String'})}

def schema(plan):
    need(plan['stage']=='10.1b' and plan['engine']=='MergeTree' and plan['partitioning']=='none','plan_contract')
    expected={B.spec(k,n)[0] for k,names in A.FILES.items() for n in names if n.endswith('.tsv')}
    need(set(plan['tsv_tables'])==expected and len(expected)==14 and set(plan['stats_tables'])==set(J),'table_inventory')
    out={}
    for name,t in plan['tsv_tables'].items():
        expected_cols=dict(COMMON); expected_sources={(k,n) for k,names in A.FILES.items() for n in names if n.endswith('.tsv') and B.spec(k,n)[0]==name}
        need(len(t['sources'])==len(expected_sources) and {(s['run'],s['file']) for s in t['sources']}==expected_sources,'source_mapping')
        for s in t['sources']:
            _,key=B.spec(s['run'],s['file']); need(list(key)==t['key'] and len(s['header'])==len(set(s['header'])) and set(key)<=set(s['header']),'source_key')
            for c in s['header']:
                ty=B.kind(c); expected_cols[c]=ty if c in key and c not in B.NULL_KEY else nullable(ty)
        need(expected_cols==t['columns'] and t['rows']==sum(s['rows'] for s in t['sources']),'tsv_schema_contract')
        out[name]={'key':['build_id']+t['key'],'columns':expected_cols}
    for name,(key,fields) in J.items():
        need(plan['stats_tables'][name]['key']==list(key),'json_schema_key')
        out[name]={'key':['build_id']+list(key),'columns':{**COMMON,**key,**fields}}
    out['mart_build_registry']={'key':['build_id'],'columns':{'build_id':'String','schema_sha256':'String','input_plan_sha256':'String','reconciliation_sha256':'String','registered_utc':'String','status':'String'}}
    return out

def ident(s):
    need(isinstance(s,str) and re.fullmatch(r'[a-z][a-z0-9_]*',s) is not None,'sql_identifier'); return '`'+s+'`'
def base_type(t): return t[9:-1] if t.startswith('Nullable(') else t

def valid(v,t):
    if v is None:
        need(t.startswith('Nullable('),'unexpected_null'); return None
    t=base_type(t)
    if t=='String': need(isinstance(v,str),'string_type'); return v
    if t=='Array(String)': need(isinstance(v,list) and all(isinstance(x,str) for x in v),'array_type'); return v
    if t=='Date32':
        need(type(v) is str and v!=A.NULL,'date_type'); return B.typed('period_start',v)
    if t=='Float64': need(type(v) in (int,float) and math.isfinite(v),'float_type'); return float(v)
    if t in ('UInt8','UInt64','UInt128'):
        if type(v) is bool and t=='UInt8': v=int(v)
        need(type(v) is int and 0<=v<2**int(t[4:]),'uint_type_range'); return v
    raise A.Guard('unknown_target_type')

def checked(r,definition):
    need(set(r)==set(definition['columns']),'target_columns'); return {k:valid(r[k],t) for k,t in definition['columns'].items()}

def ddl(name,d):
    need(name.startswith('mart_'),'object_prefix'); sort=[]
    for c in d['key']:
        q=ident(c); t=d['columns'][c]
        if t.startswith('Nullable('):
            fallback={'Date32':"toDate32('1970-01-01')",'String':"''",'UInt8':'toUInt8(0)'}[base_type(t)]
            sort.extend([f'isNull({q})',f'ifNull({q}, {fallback})'])
        else: sort.append(q)
    # Types are constructed from static allowlists and checked by schema().
    fields=',\n    '.join(ident(c)+' '+t for c,t in d['columns'].items())
    return f'CREATE TABLE analytics.{ident(name)} (\n    {fields}\n) ENGINE = MergeTree\nORDER BY ({", ".join(sort)});'

def common(build,run,file): return dict(build_id=build,source_run=run,source_file=file)
def comparison(c): return {k:c[k] for k in CK}
def select(r,fields): return {k:r[k] for k in fields}
def seg(v):
    need(v is None or type(v) in (str,int),'segment_key_type'); return None if v is None else str(v)
def ci(r):
    v=r['ci_pp']; need(v is None or (isinstance(v,list) and len(v)==2 and v[0]<=v[1]),'ci_shape'); return dict(ci_low_pp=None if v is None else v[0],ci_high_pp=None if v is None else v[1])
def diag(d,p,optional=False):
    need(d is not None or optional,'missing_diagnostic'); return {p+k:None if d is None else d[k] for k in DIAG}

def project_stats(inf,sens,exp,idx):
    """Yield source-relative typed projections. Never recompute historical inference."""
    index={r['component_id']:r for r in idx['component_order']}; need(len(index)==len(idx['component_order']),'component_duplicate')
    need(inf['analysis_status']=='exploratory' and exp['experiment_status']=='not_run','analysis_status')
    for r in inf['records']:
        c=comparison(r['comparison']); rule=r['comparison']['rule']
        yield 'mart_statistics','093','inference.json',{**c,'rule':rule,**select(r,'segment_status status p_reason exclusion_reason selected in_family union_clusters population_denominator se_pp p_raw p_holm holm_reject_exploratory flags'.split()),'segment_key':seg(r['segment_key']),**diag(r['focal'],'focal_'),**diag(r['pooled_reference'],'pooled_',True),**select(r,RATE),**select(r,REF),**ci(r),'family_size':inf['family_size'],'analysis_status':inf['analysis_status']}
        need([p['component_id'] for p in r['peers']]==r['comparison']['component_ids'][1:],'fixed_peer_ids')
        for p in r['peers']:
            z=index[p['component_id']]; need((p['n'],p['d'])==(z['expected_n'],z['expected_d']),'peer_components')
            yield 'mart_statistics_peers','093','inference.json',{**c,'component_id':p['component_id'],**diag(p,''),'peer_segment_type':z['segment_type'],'peer_segment_status':z['segment_status'],'peer_segment_key':seg(z['segment_key'])}
    for r in sens['records']:
        c={**comparison(r['comparison']),'scenario':r['scenario']}
        yield 'mart_sensitivity','094','sensitivity.json',{**c,'rule':r['comparison']['rule'],**select(r,'direction status focal_n focal_d population_denominator delta_gap_pp small_focal_or_peer'.split()),**select(r,RATE),**select(r,REF),**{k:r.get(k) for k in ('excluded_sessions','excluded_queries')}}
        for p in r['peer_components']: yield 'mart_sensitivity_peers','094','sensitivity.json',{**c,**select(p,('component_id','n','d'))}
    for r in exp['screening']:
        yield 'mart_experiment_screening','095','experiment_design.json',{**comparison(r['comparison']),**select(r,'selection_order gap_pp p_holm inference_status flags screen_pass reasons'.split()),'segment_key':seg(r['segment_key']),**ci(r),**select(r['sensitivity_summary'],SUMMARY)}
    d=exp['design']; candidate=d['candidate']; p=d['sample_size_primary']; need((candidate is None)==(d['status']=='conditional_example'),'design_candidate_status')
    yield 'mart_experiment_design','095','experiment_design.json',{'experiment_status':'not_run','status':d['status'],**{ 'candidate_'+k:None if candidate is None else candidate['comparison'][k] for k in CK},**select(d,DESIGN_TEXT),'guardrails_json':json.dumps(d['guardrails'],ensure_ascii=False,allow_nan=False,separators=(',',':')),'limitations':d['limitations'],**{'primary_'+k:p[k] for k in ('alpha','power','mde_pp','illustrative_minimum_useful_pp','allocation')},**{'planning_'+k:p['planning'][k] for k in SIZE}}
    seen=set()
    for i,r in enumerate(exp['sample_size_scenarios']):
        k=tuple(r[k] for k in ('baseline_percent','mde_pp','power_target','alpha')); need(k not in seen and r['total_n']==2*r['n_per_arm'],'scenario_key_or_count'); seen.add(k)
        yield 'mart_experiment_scenarios','095','experiment_design.json',{'scenario_index':i,**select(r,SIZE),'experiment_status':'not_run'}

def tsv_rows(path,header,table,definition,build,run):
    with path.open(encoding='utf-8-sig',newline='') as f:
        rd=csv.DictReader(f,delimiter='\t',strict=True); need(rd.fieldnames==header,'loader_header')
        for raw in rd:
            need(None not in raw and None not in raw.values(),'loader_width'); r={c:B.typed(c,v) for c,v in raw.items()}; B.validate_row(table,r)
            yield checked({**dict.fromkeys(definition['columns']),**common(build,A.RUNS[run],path.name),**r},definition)

def rows(plan,defs,dirs,build):
    need(re.fullmatch(r'[a-z0-9_]{1,80}',build) is not None,'build_id')
    for name,t in plan['tsv_tables'].items():
        for s in t['sources']:
            for r in tsv_rows(dirs[s['run']]/s['file'],s['header'],name,defs[name],build,s['run']): yield name,r
    docs=[A.P.load(dirs[k]/f) for k,f in [('093','inference.json'),('094','sensitivity.json'),('095','experiment_design.json'),('092a','component_index.json')]]
    for name,k,f,r in project_stats(*docs): yield name,checked({**common(build,A.RUNS[k],f),**r},defs[name])

def encode(r): return (json.dumps(r,ensure_ascii=False,allow_nan=False,separators=(',',':'))+'\n').encode('utf-8')

def batches(stream,max_rows=1000,max_bytes=1024*1024):
    need(max_rows>0 and max_bytes>0,'batch_limits'); name=None; buf=[]; size=0
    for n,r in stream:
        b=encode(r); need(len(b)<=max_bytes,'row_too_large')
        if buf and (n!=name or len(buf)>=max_rows or size+len(b)>max_bytes):
            yield name,b''.join(buf),len(buf); buf=[]; size=0
        name=n; buf.append(b); size+=len(b)
    if buf: yield name,b''.join(buf),len(buf)

class Audit:
    def __init__(self,defs,build): self.defs=defs; self.build=build; self.keys={n:set() for n in defs if n!='mart_build_registry'}
    def feed(self,name,r):
        need(r['build_id']==self.build,'mixed_build'); k=tuple(r[c] for c in self.defs[name]['key']); need(k not in self.keys[name],'duplicate_target_key'); self.keys[name].add(k)
    def finish(self,expected): need({n:len(s) for n,s in self.keys.items()}==expected,'target_counts')

def insert_payload(name,definition,body,count):
    """Prepare stdin query+payload for a later explicitly authorized executor.

    Never launches a process; rejects all non-mart names, missing fields, malformed
    JSON, noncanonical data and duplicate keys within a batch. Cross-batch audit
    and fresh build preflight must run before any real execution.
    """
    need(name.startswith('mart_') and name!='mart_build_registry','insert_target')
    allowed={B.spec(k,n)[0] for k,names in A.FILES.items() for n in names if n.endswith('.tsv')}|set(J)
    need(name in allowed and 0<count<=1000 and len(body)<=1024*1024,'insert_batch_limits')
    data=[json.loads(line) for line in body.split(b'\n') if line]; need(len(data)==count,'insert_batch_count')
    seen=set(); builds=set()
    for r in data:
        row=checked(r,definition); need(row==r,'insert_batch_type'); k=tuple(row[c] for c in definition['key']); need(k not in seen,'insert_batch_duplicate'); seen.add(k); builds.add(r['build_id'])
    need(len(builds)==1 and b''.join(encode(r) for r in data)==body,'insert_batch_canonical')
    columns=', '.join(ident(c) for c in definition['columns'])
    sql=f'INSERT INTO analytics.{ident(name)} ({columns}) SETTINGS input_format_skip_unknown_fields=0, input_format_allow_errors_num=0, input_format_allow_errors_ratio=0, input_format_null_as_default=0 FORMAT JSONEachRow\n'
    return sql.encode('utf-8')+body
