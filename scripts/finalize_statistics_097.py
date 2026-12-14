"""Stage 09 final audit and explicit staging. No real data or hashes on stdout."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile
import time
import os
import sys

import run_statistics_096 as R
P = R.P
ROOT = P.ROOT

class Guard(Exception):
    pass

def need(ok, label):
    if not ok:
        raise Guard(label)

RUNS = {
    '091b': ('statistics_091b_20261214T025556Z_02f3e5e5', ('comparison_plan.json', 'source_metadata.tsv')),
    '092a': ('statistics_092a_20261214T030049Z_60fa31fb', ('session_contributions.jsonl', 'component_index.json', 'component_diagnostics.json', 'source_metadata.tsv')),
    '092b': ('statistics_092b_20261214T030756Z_bb19f574', ('benchmark.json', 'bootstrap_patterns.json', 'source_metadata.tsv')),
    '093': ('statistics_093_20261214T031404Z_3ed40390', ('inference.json', 'simulation.json', 'source_metadata.tsv')),
    '094': ('statistics_094_20261214T032546Z_aed8c5c1', ('sensitivity.json', 'source_metadata.tsv')),
    '095': ('statistics_095_20261214T034133Z_938ac138', ('experiment_design.json', 'experiment_design.local.md', 'source_metadata.tsv')),
    '096': ('statistics_096_20261214T034753Z_96ea406d', ('statistics.local.md', 'statistics.local.html', 'report_validation.json', 'source_metadata.tsv')),
}
EXPECTED = {
    "docs/statistics_protocol.md": "823577e97c125202309a905f35f04bff84813cd02722d030e3038e64033ab1c8",
    "scripts/run_statistics_091a_synthetic.py": "a8029fa008acffec6d9649a70ad9ad758acbeaf96e598d86e4100bfea5bbee20",
    "scripts/run_statistics_091b.py": "3049074d2e271419612738712c890b98ebadd57241143a30c808294f70e57841",
    "sql/metrics/statistics/PREFLIGHT_091B.md": "80f36bc9a33fb817f52678d8f6a8a7c0b9bd5cf4b8e1bf12bc9d1a753addcba5",
    "scripts/run_statistics_092a.py": "cccb070e8972e7af9eb2084265498765551577ef0e227e9610b41500a99d6200",
    "sql/metrics/statistics/CONTRIBUTIONS_092A.md": "25a37a18938aedd1df0c124c6b3b609f1a5ed7189214e4a5865efa387b3ba07b",
    "scripts/run_statistics_092b.py": "c442e9fe41de9c0c6b7d41d24d3dfef21f4faa94a9fe60d3514fecc086c84f5f",
    "sql/metrics/statistics/BENCHMARK_092B.md": "74bdd3b2e405f2936ef0213be0cb357807631c3d5579081eccf3f05c147d4761",
    "scripts/run_statistics_093.py": "0b15f6d79d5e4a6533445c4bb353b284a21d444dce42ff604f64f86ec1d89c48",
    "sql/metrics/statistics/INFERENCE_093.md": "697bf7db32a8ed83775e5d318151d158f0f478ba00ea0379f761264742bc6b2b",
    "scripts/run_statistics_094.py": "d3b1d1752e635f2d1c8e61bf1da38c0c3a417967d3bfc0a6e460b80f9c29738d",
    "sql/metrics/statistics/SENSITIVITY_094.md": "9f35178e38be170fc20eb82c2231eda13f7c1bf21a5d12737f09fb8617e68a14",
    "scripts/run_statistics_095.py": "9869d66f3b675700c7ebb663aabf23d659e3f24a46aa35c66abade0d21d38fe7",
    "reports/experiment_design.md": "94237e7756e2f65809e04dc24212c773722395ecd44583cfd958e4ec66fc7df0",
    "sql/metrics/statistics/EXPERIMENT_095.md": "aa7c8b6a7aa12f150fde3fc898b98a48d869fa5ba34b55b3247204085478ff81",
    "scripts/run_statistics_096.py": "739efbe4d555beb70960e4206c91c11ad7c8866b5d7cfd6a96121038b7183b8d",
    "docs/statistics_output_schema.md": "e09f0831301f44f1a593edc4cb50ad74091f60e5696a6967e4812bd3f789c3ca",
    "reports/statistics.md": "f4b85151fd0075f642588b0863cb4805ba2e22bf9eb259a15f3d1872674078e5",
    "sql/metrics/statistics/REPORT_096.md": "225b8ec60251487194d196fd406f3aa4b6a8005b3826bce3d70dd5ab740f30c4",
    "notebooks/hypothesis_testing.ipynb": "af1c30773bff26102723b541eefa8137b5ed3bcbb8359938398bb97e354c699d",
    "sql/metrics/statistics/README.md": "caf57d189f81ffd3f0c9bf2347b9abcfb2d931b5cc66a94c50d5ea82a7c84752",
    "sql/metrics/statistics/STAGE_09.md": "2b95be43ab29b21dfc5093197329a02b1a9ae7b3129267d11f790af13f775664"
}
CTX = 'docs/PROJECT_CONTEXT.md'
CTX_OLD_SHA = '9230d6cc72fffe08958fbcbac383a00d6c82a51589fa16ed89b861ce3fe8b67b'
HEADER = 'Актуальная редакция: 14.12.2026. Этапы 06–08 завершены, коммиты `6cc498d`, `bcd4878`, `943ebf0` подтверждены. 09.1a–09.6: PASS по локальным логам; 09.7: финальная сверка и подготовка Git, коммит ожидает подтверждения. Исторические разделы 1–14 сохранены; актуальный статус в разделе 15. Реальные результаты остаются локально в игнорируемом `data/metrics/`.'
APPEND = '''## 15. Этап 09: статистическая устойчивость и дизайн эксперимента

Актуализация 14.12.2026. Предыдущий HEAD `943ebf0` (Implement and validate search segmentation and growth opportunities) подтверждён пользователем; предыдущие исторические записи о незавершённом коммите 08 оставлены для истории. 09.1a–09.6: синтетические и применимые локальные production-проверки PASS. 09.7: подготовка финального коммита, hash нового коммита пока неизвестен. Полный журнал проверок, timings и закреплённых run directories: `sql/metrics/statistics/STAGE_09.md`; воспроизведение и список файлов: `sql/metrics/statistics/README.md`. Хешированные документы и runners сохранены неизменными; статус 09.6 в `reports/statistics.md` уточнён в STAGE_09.

Методология KPI 1.0, отдельный статистический протокол 0.1 (`docs/statistics_protocol.md`). Frozen family M25/result_size, M28/category_l1, M28/price_bucket, M06/search_count; до двух приоритетных гипотез. На 09.1b зафиксированы сравнения и peers, 09.2a построены sparse session contributions, 09.2b проверены compressed multinomial bootstrap и worker determinism. 09.3: joint cluster delta method, bootstrap median при достаточности данных, Holm по полному frozen family, индивидуальные CI; медиана без формального p. Независимость сессий остаётся допущением. 09.4: четыре boundary сценария и strict альтернативы First-touch, 30/60 min, фиксированный peer set; Relaxed не рассчитан из-за иной eligibility. 09.5: сценарный sample size и будущий A/B design (либо conditional example), sticky user assignment, ITT purchase за 24h; experiment_tested=false. 09.6: reconciliation, deterministic HTML/Markdown, синтетические notebook cells и empty outputs PASS; visual_review=false, интерактивный Jupyter на машине пользователя не подтверждён. Формулы KPI не менялись, M10/M16/M17 blocked, DB не использовалась, постоянных объектов не создано. Runtime stdlib Python 3.13; новые библиотеки не устанавливались.

Технический PASS не доказывает наличие эффекта, статистическую значимость, причинность, выполнение всех bootstrap итераций или прохождение candidate screen. Реальные результаты не передавались в чат. 09.3 inference wall 0.01 s не определяет статистический статус. Пороги эффекта и guardrails условны, baseline/power сценарные, будущая eligible population и flow не подтверждены. Запрещено выдавать A/B design за проведённый эксперимент. Post-selection и конфаундинг сохраняются. Все реальные результаты, peer keys, manifests, графики и local reports только в `data/metrics/`.

Производительность: 09.2a stream 88.89 s wall / 88.14 s CPU, compact repeat 4.69/4.66 s, total 95.07 s. 09.2b benchmark 256 draws, 1/2/4/6 workers 0.71/0.78/1.13/1.55 s wall; выбран 1 worker для этой нагрузки, benchmark_kind и subsampling flag локальны, peak RAM не измерен. 09.3 total 9.04 s, 09.4 total 323.77 s (boundary 283.20 s, alternative 35.97 s), 09.5 0.53 s, 09.6 0.64 s. Не выдавать сравнение разных фаз за speedup. На 10 сначала переиспользовать готовые артефакты и минимизировать проходы; тяжёлые фазы benchmark на фиксированных данных, учитывать cold startup и измерять RAM/CPU по возможности.

09.7 проверяет сохранённые stage09 outputs, code/manifest anchors и compact report, не повторяет тяжёлые upstream вычисления; до коммита проверить staged allowlist и diff. Удаления stage07_prompt.md и stage08_prompt.md не включать автоматически. Не публиковать реальные результаты без письменного разрешения Coveo.

Следующий этап 10: аналитические витрины данных. Использовать `docs/metrics_output_schema.md`, `docs/funnel_output_schema.md`, `docs/segmentation_output_schema.md`, `docs/statistics_output_schema.md` и проверенные локальные outputs 06–09. Статистику/эксперимент отделить от KPI; хранить точные компоненты, grain, модель, scope, date_basis, coverage и NULL. Не суммировать overlapping memberships, разные модели, сценарии и временные основы; не усреднять rates, M08 из четырёх компонентов, воронки из Ni. Сначала план витрин, проверка контрактов и synthetic oracle; постоянные объекты ClickHouse только после согласования. BI этап 11, финальная упаковка этап 12. Промт передачи и свежие Git log/status сообщить в новом чате; реальные файлы не прикладывать.
'''

def digest_text(s):
    return hashlib.sha256(s.encode('utf-8')).hexdigest()

def context_update(s, expected=CTX_OLD_SHA):
    need(digest_text(s) == expected, 'context_source_differs_no_overwrite')
    lines = s.splitlines(keepends=True)
    need(lines[0].startswith('# Search Analytics |') and lines[2].startswith('Актуальная редакция:') and '\n## 14.' in s and '\n## 15.' not in s, 'context_structure')
    lines[2] = HEADER + '\n'
    return ''.join(lines).rstrip() + '\n\n' + APPEND

def manifest_audit(root, runs, fp):
    folders = {k: root/'data/metrics'/name for k,(name,_) in runs.items()}
    manifests = {}; paths = {}; anchors = {}
    for k, (_, names) in runs.items():
        folder = folders[k]; mp = folder/'manifest.json'
        fp.digest(mp); m = P.load(mp)
        need((m.get('checks'),m.get('methodology_version'),m.get('protocol_version')) == ('PASS','1.0','0.1'), 'run_manifest_status')
        need(set(m['outputs_sha256']) == set(names), 'run_output_inventory')
        manifests[k] = m; anchors[k] = P.normalized(m['inputs_sha256'])
        for n in names:
            f = folder/n; fp.verify(f,m['outputs_sha256'][n],'run_output_hash'); paths[k,n] = f
    all_stage_paths = {p.relative_to(root).as_posix(): p for p in list(paths.values())+[f/'manifest.json' for f in folders.values()]}
    linked = set()
    for k, anchor in anchors.items():
        for name, h in anchor.items():
            if name in all_stage_paths:
                fp.verify(all_stage_paths[name],h,'stage09_cross_manifest_anchor'); linked.add(name)
    for k in list(runs)[:-1]:
        need((folders[k]/'manifest.json').relative_to(root).as_posix() in linked,'missing_prior_manifest_anchor')
    fp.stable()
    return manifests, paths, anchors

def git(root,*args):
    p=subprocess.run(['git',*args],cwd=root,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    need(p.returncode==0,'git_command_failed')
    return p.stdout

def staged(root):
    return {x.decode('utf-8') for x in git(root,'diff','--cached','--name-only','--no-renames','-z').split(b'\0') if x}

def check_whitespace(root, allow):
    # Preserve immutable 096 contract bytes. Only one known blank-at-EOL is
    # permitted in that exact, hash-verified file, not a global relaxation.
    exception = 'docs/statistics_output_schema.md'
    result = subprocess.run(['git','diff','--cached','--check'],cwd=root,
                            stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                            env={**os.environ,'LC_ALL':'C'})
    if result.returncode == 0:
        return
    lines = result.stdout.splitlines()
    need(not result.stderr and len(lines)==2 and lines[0]==b'docs/statistics_output_schema.md:11: trailing whitespace.' and lines[1].startswith(b'+') and lines[1].endswith(b' '), 'unexpected_git_whitespace')
    git(root,'diff','--cached','--check','--',*[x for x in allow if x!=exception])
    git(root,'-c','core.whitespace=-blank-at-eol','diff','--cached','--check','--',exception)
    print('097 known_immutable_schema_line11_trailing_space: REVIEW (only approved exception)',flush=True)


def selftest():
    with tempfile.TemporaryDirectory() as d:
        root=Path(d); fp=P.Fingerprints(root); runs={'a':('one',('x.json',)),'b':('two',('x.json',))}
        prev={}
        for _,(name,_) in runs.items():
            folder=root/'data/metrics'/name; folder.mkdir(parents=True); x=folder/'x.json'; x.write_text('{}',encoding='utf-8'); mp=folder/'manifest.json'
            P.dump(mp,dict(checks='PASS',methodology_version='1.0',protocol_version='0.1',outputs_sha256={'x.json':P.sha(x)},inputs_sha256=prev))
            prev={p.relative_to(root).as_posix():P.sha(p) for p in (x,mp)}
        manifest_audit(root,runs,fp)
        (root/'data/metrics/one/x.json').write_text('{"tampered":true}',encoding='utf-8')
        try: manifest_audit(root,runs,P.Fingerprints(root))
        except (P.Stop,Guard): pass
        else: raise Guard('tamper_not_detected')
    s='# Search Analytics | test\n\nАктуальная редакция: test\n\n## 14. Test\n'
    new=context_update(s,digest_text(s)); need('## 14. Test' in new and '## 15.' in new,'context_fixture')
    try: context_update(s+'changed',digest_text(s))
    except Guard: pass
    else: raise Guard('context_overwrite_guard')
    print('097 synthetic_manifest_tamper_and_context_guard: PASS',flush=True)

def production():
    start=time.perf_counter(); fp=P.Fingerprints(ROOT)
    need(git(ROOT,'rev-parse','--short=7','HEAD').decode().strip()=='943ebf0','unexpected_HEAD')
    need(not staged(ROOT),'staging_not_empty')
    need(not git(ROOT,'ls-files','--','data/','.env'),'tracked_local_data_or_secret')
    for name,sha in EXPECTED.items(): fp.verify(ROOT/name,sha,'safe_package_bytes_changed')
    original=(ROOT/CTX).read_text(encoding='utf-8-sig'); updated=context_update(original)
    allow=sorted(set(EXPECTED)|{CTX,'scripts/finalize_statistics_097.py'})
    need(len(allow)==24,'allowlist_count')
    print('097 approved_source_files_head_and_empty_staging: PASS',flush=True)
    print('097 verify_saved_stage09_outputs: RUN',flush=True)
    m,p,a=manifest_audit(ROOT,RUNS,fp)
    for anchors in a.values():
        for name,sha in anchors.items():
            if name in EXPECTED: fp.verify(ROOT/name,sha,'source_manifest_anchor')
    ref=P.meta(P.tsv(p['091b','source_metadata.tsv']))
    for k,(name,names) in RUNS.items():
        need(P.meta(P.tsv(p[k,'source_metadata.tsv']))==ref,'source_metadata_chain')
        for n in ('manifest.json',)+names:
            rel=f'data/metrics/{name}/{n}'
            proc=subprocess.run(['git','check-ignore','-q',rel],cwd=ROOT,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            need(proc.returncode==0,'local_output_not_ignored')
    print('097 saved_outputs_cross_anchors_metadata_and_ignore: PASS',flush=True)
    plan,inf,sens,exp,bench,sim,index=(P.load(p[k,n]) for k,n in [('091b','comparison_plan.json'),('093','inference.json'),('094','sensitivity.json'),('095','experiment_design.json'),('092b','benchmark.json'),('093','simulation.json'),('092a','component_index.json')])
    ids=R.validate(plan,inf,sens,exp,bench,sim,index)
    profiles={k:m[k].get('performance',{}) for k in ('091b','092a','092b','093','094','095')}
    md,ht=R.render(plan,inf,sens,exp,bench,sim,ids,profiles).outputs()
    norm=lambda x:x.replace('\r\n','\n')
    need(norm(md)==p['096','statistics.local.md'].read_text(encoding='utf-8') and norm(ht)==p['096','statistics.local.html'].read_text(encoding='utf-8'),'report_render_reconciliation')
    rv=P.load(p['096','report_validation.json']); need(rv['checks']=='PASS' and rv['analysis_status']=='exploratory' and rv['experiment_status']=='not_run' and rv['notebook_outputs_empty'] is True and rv['visual_review']=='not_run','report_status')
    nb=P.load(ROOT/'notebooks/hypothesis_testing.ipynb'); need(all(c.get('outputs',[])==[] and c.get('execution_count') is None for c in nb['cells']),'notebook_outputs')
    fp.stable(); print('097 compact_report_holm_design_and_notebook: PASS',flush=True)
    need((ROOT/CTX).read_text(encoding='utf-8-sig')==original,'context_changed_during_validation')
    need(not staged(ROOT),'staging_changed_during_validation')
    ctx=ROOT/CTX; tmp=ctx.with_name(ctx.name+'.097.tmp'); need(not tmp.exists(),'context_temp_exists')
    try:
        tmp.write_text(updated,encoding='utf-8',newline='\n'); os.replace(tmp,ctx)
    finally:
        if tmp.exists(): tmp.unlink()
    print('097 context_updated: PASS',flush=True)
    git(ROOT,'add','--',*allow)
    need(staged(ROOT)==set(allow),'staged_allowlist_mismatch')
    for name in allow:
        need(git(ROOT,'hash-object','--path='+name,name).strip()==git(ROOT,'rev-parse',':'+name).strip(),'index_worktree_mismatch')
    check_whitespace(ROOT,allow)
    print(f'097 staged_allowlist_and_diff_check: PASS ({len(allow)} files)',flush=True)
    print(f'097 profile: wall {time.perf_counter()-start:.2f}s',flush=True)
    print('stage09_097_prepare_commit: PASS; commit_created=false; visual_review=false',flush=True)

def main():
    parser=argparse.ArgumentParser(); parser.add_argument('--prepare-commit',action='store_true'); args=parser.parse_args()
    try:
        selftest()
        if args.prepare_commit: production()
    except (Exception,KeyboardInterrupt) as e:
        # All labels from Guard are fixed code strings; suppress arbitrary data from exceptions.
        print('stage09_097: FAIL; reason='+ (str(e) if isinstance(e,Guard) else type(e).__name__) +'; inspect locally; no commit created',flush=True)
        return 1
    return 0

if __name__=='__main__':
    sys.exit(main())
