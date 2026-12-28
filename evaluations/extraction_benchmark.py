"""Offline experiment orchestration; only prepare/scoring may read references.

Worker processes use the real public pipeline and original golden sources.
No expected values are passed through the source manifest or worker arguments.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import time
import zipfile
from urllib.parse import unquote, urlsplit

PROJECT = Path(__file__).resolve().parents[1]


def summarize_assessments(rows):
    """Aggregate explicit offline fact judgments, never pretend to infer truth.

    A failed document is reported as an execution failure, not silently scored
    as a set of wrong extracted values. Partial matches remain non-matches in
    strict agreement. Unresolved references cannot establish correctness.
    """
    from collections import Counter
    if len({r['fact_id'] for r in rows}) != len(rows):
        raise ValueError('Duplicate reference fact assessment.')
    result = {}
    allowed = {'match','partial','contradiction','missing','unresolved',
               'pipeline_failed','excluded'}
    for row in rows:
        if row['status'] not in allowed or row['reference_tier'] not in ('ai_draft','human_approved'):
            raise ValueError('Unknown assessment status or reference tier.')
    for tier in ('ai_draft','human_approved'):
        counts = Counter(r['status'] for r in rows if r['reference_tier']==tier)
        denominator = sum(counts[s] for s in ('match','partial','contradiction','missing'))
        result[tier] = {'counts':dict(counts),'assessed':denominator,
            'strict_agreement':counts['match']/denominator if denominator else None}
    return result


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix('.writing')
    temporary.write_text(json.dumps(value, indent=2, default=str, allow_nan=False))
    temporary.replace(path)


def source_manifest(root, documents):
    # Deliberately whitelist keys: even a polluted upstream manifest cannot
    # forward expected facts or review notes into inference.
    return [{'id': d['id'], 'path': d['path'],
             'source_sha256': digest(Path(root)/d['path'])} for d in documents]


def candidate_value(result, pointer):
    """Resolve an explicit JSON pointer without interpreting arbitrary code."""
    if not isinstance(pointer,str) or not pointer.startswith('/'):
        raise ValueError('Candidate links must be absolute JSON pointers.')
    try:
        for token in pointer[1:].split('/'):
            token=token.replace('~1','/').replace('~0','~')
            if isinstance(result,list):
                if not token.isdecimal(): raise ValueError('Invalid array index.')
                result=result[int(token)]
            else:
                result=result[token]
    except (KeyError,IndexError,TypeError) as error:
        raise ValueError('Candidate link does not resolve to saved extraction.') from error
    return result


def check_reference_access(event, args, protected):
    if event not in ('open', 'sqlite3.connect') or not args:
        return
    if not isinstance(args[0], (str, bytes, os.PathLike)):
        return
    name = os.fsdecode(args[0])
    if name.startswith('file:'):
        # SQLite accepts both file:/absolute/path and file:///absolute/path;
        # strip URI query parameters before checking the protected location.
        name = unquote(urlsplit(name).path)
    path = Path(name).resolve()
    if any(path == p or p in path.parents for p in protected):
        raise PermissionError('Inference may not read evaluation references.')


def prepare(root):
    # Exclusive creation prevents accidental replacement of a previous run.
    root.mkdir(parents=True, exist_ok=False)
    refs = root/'references'; refs.mkdir()
    draft = PROJECT/'evaluations/ground_truth/extraction_drafts/2026-10-04/reference.draft.json'
    shutil.copy2(draft, refs/'reference.draft.json')
    draft_hash = digest(draft)
    db = PROJECT/f'evaluations/ground_truth/extraction_reviews/{draft_hash}.sqlite3'
    decisions = {}
    if db.exists():
        # SQLite's backup API takes a coherent snapshot while the review UI
        # remains usable. Never copy a potentially live database file directly.
        with sqlite3.connect(f'file:{db}?mode=ro', uri=True) as live:
            with sqlite3.connect(refs/'reviews.sqlite3') as snapshot:
                live.backup(snapshot)
                rows = snapshot.execute('SELECT payload FROM decisions d WHERE revision=(SELECT MAX(revision) FROM decisions WHERE fact_id=d.fact_id)').fetchall()
                decisions = {r['fact_id']: r for row in rows for r in [json.loads(row[0])]}
    write_json(refs/'decisions.json', decisions)
    write_json(refs/'hashes.json', {p.name: digest(p) for p in refs.iterdir() if p.is_file()})
    with zipfile.ZipFile(root/'reference-backup.zip','x',zipfile.ZIP_DEFLATED) as archive:
        for p in refs.iterdir(): archive.write(p, p.name)
    golden = json.loads((PROJECT/'evaluations/golden_documents.json').read_text())
    documents = source_manifest(PROJECT, golden['documents'])
    write_json(root/'inputs.json', {'documents': documents,
        'classification_model':'deepseek-v4-flash','classification_effort':'medium',
        'extraction_model':'deepseek-v4-pro','extraction_effort':'high',
        'use_hierarchy':True,'reuse_cache':False,'max_batch_concurrency':5,
        'timeout_seconds':300,'max_output_tokens':8192})
    shutil.copy2(PROJECT/'data/pricing/opencode-zen-2026-10-02.json',root/'pricing.json')
    write_json(root/'code-hashes.json', {str(p.relative_to(PROJECT)):digest(p)
        for p in (PROJECT/'src/credit_agreement_extractor').glob('*.py')})
    write_json(root/'status.json', {'status':'prepared','document_count':len(documents),
        'reference_is_provisional':True,'human_decision_count':len(decisions)})
    print(json.dumps({'root':str(root),'documents':len(documents),'review_decisions':len(decisions)}),flush=True)


def prepare_recovery(root, baseline, *, classification_model=None, extraction_model=None):
    """Copy only verified source artifacts; never copy model checkpoints."""
    baseline=baseline.resolve()
    old=json.loads((baseline/'inputs.json').read_text())
    root.mkdir(parents=True,exist_ok=False)
    shutil.copytree(baseline/'references',root/'references')
    shutil.copy2(baseline/'reference-backup.zip',root/'reference-backup.zip')
    shutil.copy2(baseline/'pricing.json',root/'pricing.json')
    for doc in old['documents']:
        base=baseline/'documents'/doc['id']
        chunk=next(base.rglob('document.chunks.json'))
        canonical=next(base.rglob('document.docling.json'))
        execution=canonical.parents[2]
        target=root/'source-artifacts'/doc['id']
        shutil.copytree(execution/'converted',target/'converted')
        dest=target/'stage_b'/doc['source_sha256'];dest.mkdir(parents=True)
        shutil.copy2(chunk,dest/'document.chunks.json')
        assert digest(chunk)==digest(dest/'document.chunks.json')
    manifest={**old,'reuse_cache':True,'max_batch_concurrency':4,
        'minimum_request_start_gap_seconds':5,'rate_limit_cooldown_seconds':30,
        'baseline_root':str(baseline),'phase':'canonical_neighbor_table_handoff_recovery'}
    if classification_model is not None: manifest['classification_model']=classification_model
    if extraction_model is not None: manifest['extraction_model']=extraction_model
    if classification_model or extraction_model:
        manifest['phase']='explicit_responses_compatible_model_variant'
    write_json(root/'inputs.json',manifest)
    write_json(root/'code-hashes.json',{str(p.relative_to(PROJECT)):digest(p)
        for p in (PROJECT/'src/credit_agreement_extractor').glob('*.py')})
    write_json(root/'status.json',{'status':'prepared','document_count':len(old['documents']),
        'reference_is_provisional':True,'source_artifacts_copied_only':True,
        'model_checkpoints_copied':False})


def worker(root, document_id):
    protected = [(PROJECT/'evaluations/ground_truth').resolve(),
                 (root/'references').resolve(), (root/'offline-evaluation').resolve(),
                 (root/'reference-backup.zip').resolve()]
    sys.addaudithook(lambda event,args: check_reference_access(event,args,protected))
    # Imports occur AFTER the reference guard; no review module is imported.
    from credit_agreement_extractor.runner import run_pipeline
    from credit_agreement_extractor.llm import OpenCodeClient
    from credit_agreement_extractor.tracing import summarize_run
    manifest = json.loads((root/'inputs.json').read_text())
    if manifest.get('baseline_root'):
        baseline=Path(manifest['baseline_root'])
        protected.extend([(baseline/'references').resolve(),(baseline/'offline-evaluation').resolve(),
                          (baseline/'reference-backup.zip').resolve()])
    doc = next(d for d in manifest['documents'] if d['id']==document_id)
    directory = root/'documents'/document_id
    directory.mkdir(parents=True,exist_ok=False)
    assert digest(PROJECT/doc['path'])==doc['source_sha256'], 'Source fingerprint changed'
    snapshot = json.loads((root/'pricing.json').read_text())
    pricing = {m:{**{k:v for k,v in rates.items() if v is not None},
        'date':snapshot['observed_on'],'source':snapshot['source_url'],'currency':'USD'}
        for m,rates in snapshot['models'].items()}
    run_id = 'golden-e2e-'+document_id
    # Reserve request starts, including retries, without holding the pacing
    # lock during network I/O. Scheduling stays in the public classifier.
    from threading import Lock
    from credit_agreement_extractor.llm import LlmError
    class PacedClient(OpenCodeClient):
        def __init__(self,**kwargs):
            super().__init__(**kwargs);self.pacing_lock=Lock();self.next_start=0
        def complete(self,*args,**kwargs):
            with self.pacing_lock:
                time.sleep(max(0,self.next_start-time.monotonic()))
                self.next_start=time.monotonic()+manifest.get('minimum_request_start_gap_seconds',0)
            try: return super().complete(*args,**kwargs)
            except LlmError as error:
                if error.status==429:
                    with self.pacing_lock:
                        self.next_start=max(self.next_start,time.monotonic()+manifest.get('rate_limit_cooldown_seconds',30))
                raise
    started = time.monotonic()
    write_json(directory/'status.json',{'status':'running','pid':os.getpid(),'started_at':time.time()})
    try:
        result = run_pipeline(PROJECT/doc['path'],
            client=PacedClient(pricing=pricing,timeout_seconds=300,max_output_tokens=8192),
            model=manifest['extraction_model'],reasoning_effort=manifest['extraction_effort'],
            classification_model=manifest['classification_model'],
            classification_reasoning_effort=manifest['classification_effort'],
            classification_max_concurrency=manifest['max_batch_concurrency'],
            use_hierarchy=True,reuse_cache=manifest['reuse_cache'],debug=True,run_id=run_id,
            trace_root=root/'traces',generated_root=(root/'source-artifacts'/document_id
                if manifest.get('baseline_root') else directory/'artifacts'))
        write_json(directory/'result.json',result)
        status = {'status':'completed','result':str(directory/'result.json')}
    except Exception as error:
        # Provider diagnostics already reside in sanitized pipeline traces.
        # Do not dump arbitrary exception arguments, credentials or local env.
        status = {'status':'failed','error_type':type(error).__name__,
                  'diagnostics':'See sanitized stage/batch events and debug snapshots.'}
    status['elapsed_seconds'] = time.monotonic()-started
    status['source_unchanged'] = digest(PROJECT/doc['path'])==doc['source_sha256']
    try: status['telemetry']=summarize_run(run_id,trace_root=root/'traces')
    except FileNotFoundError: status['telemetry']=None
    write_json(directory/'status.json',status)
    print(json.dumps({'document':document_id,**status}),flush=True)


def run(root):
    import fcntl
    with (root/'runner.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        manifest=json.loads((root/'inputs.json').read_text())
        for doc in manifest['documents']:
            directory=root/'documents'/doc['id']
            if directory.exists():
                # Never restart a paid attempt implicitly, including crashes.
                continue
            write_json(root/'status.json',{'status':'running','document':doc['id'],'pid':os.getpid()})
            subprocess.run([sys.executable,str(Path(__file__).resolve()),'worker',str(root),
                            '--document',doc['id']],cwd=PROJECT,check=False)
        write_json(root/'status.json',{'status':'execution_finished','scoring':'pending'})


def build_report(root):
    """Offline completion audit and aggregation; this never invokes a model.

    Semantic judgments for successful extractions are supplied in a separate
    assessments.json after inspecting saved facts and source citations. This
    keeps legal comparisons explicit instead of guessing from JSON similarity.
    """
    manifest = json.loads((root/'inputs.json').read_text())
    statuses = {}
    for doc in manifest['documents']:
        path = root/'documents'/doc['id']/'status.json'
        if not path.exists():
            raise ValueError('Every document must be terminal before reporting.')
        status = json.loads(path.read_text())
        if status.get('status') not in ('completed','failed'):
            raise ValueError('Every document must be terminal before reporting.')
        statuses[doc['id']] = status
    refs = root/'references'
    draft = json.loads((refs/'reference.draft.json').read_text())
    decisions = json.loads((refs/'decisions.json').read_text())
    hashes = json.loads((refs/'hashes.json').read_text())
    if any(digest(refs/name)!=h for name,h in hashes.items()):
        raise ValueError('Frozen reference fingerprint changed.')
    with zipfile.ZipFile(root/'reference-backup.zip') as archive:
        if any(archive.read(name)!=(refs/name).read_bytes() for name in archive.namelist()):
            raise ValueError('Reference backup mismatch.')
    originals = PROJECT/'evaluations/ground_truth/extraction_drafts/2026-10-04/reference.draft.json'
    if digest(originals) != digest(refs/'reference.draft.json'):
        raise ValueError('Original AI draft changed during evaluation.')
    draft_docs = {d['document_id']:d for d in draft['documents']}
    if set(draft_docs) != set(statuses):
        raise ValueError('Reference and evaluated document populations differ.')
    # Check every frozen review revision survives, allowing newer human saves.
    if (refs/'reviews.sqlite3').exists():
        live_db = PROJECT/f'evaluations/ground_truth/extraction_reviews/{digest(originals)}.sqlite3'
        with sqlite3.connect(f'file:{refs/"reviews.sqlite3"}?mode=ro',uri=True) as frozen:
            with sqlite3.connect(f'file:{live_db}?mode=ro',uri=True) as live:
                for fact_id,revision,payload in frozen.execute('SELECT fact_id,revision,payload FROM decisions'):
                    row=live.execute('SELECT payload FROM decisions WHERE fact_id=? AND revision=?',(fact_id,revision)).fetchone()
                    if row is None or row[0]!=payload:
                        raise ValueError('Earlier human decision lost or changed.')
    judgments_path = root/'offline-evaluation/assessments.json'
    judgments = json.loads(judgments_path.read_text()) if judgments_path.exists() else []
    by_fact = {r['fact_id']:r for r in judgments}
    if len(by_fact)!=len(judgments):
        raise ValueError('Duplicate offline judgment.')
    assessments, documents = [], []
    for doc in manifest['documents']:
        doc_id = doc['id']; status = statuses[doc_id]
        if digest(PROJECT/doc['path']) != doc['source_sha256']:
            raise ValueError('Original golden source changed.')
        reference = draft_docs[doc_id]
        if reference['source_sha256'] != doc['source_sha256']:
            raise ValueError('Reference is bound to a different source.')
        events_path = root/'traces'/f'golden-e2e-{doc_id}'/'events.jsonl'
        events = [json.loads(line) for line in events_path.read_text().splitlines() if line]
        from credit_agreement_extractor.tracing import summarize_run
        telemetry = summarize_run(f'golden-e2e-{doc_id}',trace_root=root/'traces')
        failed = [e for e in events if e.get('event')=='stage_finished'
                  and e.get('status')=='failed' and e.get('stage')!='pipeline']
        diagnostics = {'error_type':status.get('error_type'),
            'failed_stage':failed[0]['stage'] if failed else None}
        calls=[e for e in events if e.get('event')=='llm_attempt']
        diagnostics['http_statuses']=sorted({e['http_status'] for e in calls if 'http_status' in e})
        if status['status']=='failed' and diagnostics['failed_stage'] in ('B2', 'S2.2') and not calls:
            # A pure local reproduction establishes the exact pre-call cause.
            from credit_agreement_extractor.topic_passages import build_passage_packets
            chunks = next((root/'documents'/doc_id).rglob('document.chunks.json'))
            chunk_bytes=chunks.read_bytes(); chunk_document=json.loads(chunk_bytes)
            try: build_passage_packets(chunk_document)
            except ValueError as error: diagnostics['local_reproduction']=str(error)
            # Diagnose the omitted canonical text using an in-memory copy only.
            # This is never persisted as a B1 artifact or sent to a model.
            from copy import deepcopy
            from credit_agreement_extractor.chunking import _render_table
            canonical_path=next((root/'documents'/doc_id).rglob('document.docling.json'))
            if digest(canonical_path)!=chunk_document['inputs']['docling_json_sha256']:
                raise ValueError('Diagnostic canonical input does not match B1 fingerprint.')
            canonical=json.loads(canonical_path.read_text())
            tables={t['self_ref']:t for t in canonical.get('tables',[])}
            cloned=deepcopy(chunk_document); restored=[]
            for chunk in cloned['chunks']:
                for item in chunk['items']:
                    if item['item_id'] in tables and not(item.get('original_text') or item.get('text')):
                        item['text']=_render_table(tables[item['item_id']],item_id=item['item_id'])
                        restored.append(item['item_id'])
            diagnostics['empty_table_item_ids']=restored
            try:
                diagnostics['diagnostic_hydrated_packet_count']=len(build_passage_packets(cloned))
                diagnostics['diagnostic_hydration_succeeds']=True
            except ValueError:
                diagnostics['diagnostic_hydration_succeeds']=False
            if chunks.read_bytes()!=chunk_bytes:
                raise ValueError('Baseline B1 artifact changed during offline diagnosis.')
        if status['status']=='completed':
            result=json.loads((root/'documents'/doc_id/'result.json').read_text())
            if result.get('document_id')!=doc['source_sha256']:
                raise ValueError('Prediction belongs to a different source.')
        facts = list(reference['facts'])
        facts += [{'fact_id':r['fact_id'],'field':r['field']} for r in decisions.values()
                  if r.get('document_id')==doc_id and r.get('is_added')]
        for fact in facts:
            decision = decisions.get(fact['fact_id'])
            tier = 'human_approved' if decision and decision['approved_for_reference'] else 'ai_draft'
            if decision and not decision['approved_for_reference']:
                assessment = dict(fact_id=fact['fact_id'],status='excluded',
                    reason='Frozen human reviewer rejected or skipped this proposal.')
            elif status['status']=='failed':
                assessment = dict(fact_id=fact['fact_id'],status='pipeline_failed',
                    reason='No completed extraction exists for this document.')
            else:
                if fact['fact_id'] not in by_fact:
                    raise ValueError('Successful extraction still needs offline fact judgments.')
                assessment = dict(by_fact[fact['fact_id']])
                pointers=assessment.get('candidate_paths',[])
                if not isinstance(pointers,list) or not all(isinstance(p,str) for p in pointers):
                    raise ValueError('Candidate paths must be a list of JSON pointers.')
                if assessment['status'] in ('match','partial','contradiction') and not pointers:
                    raise ValueError('A semantic comparison must identify actual candidate fields.')
                assessment['candidate_values']=[candidate_value(result,p) for p in pointers]
            assessment.update(document_id=doc_id,field=fact['field'],reference_tier=tier,
                expected_value=decision['value'] if decision else fact.get('proposed_value'),
                reference_evidence=decision['evidence'] if decision else fact.get('evidence',[]))
            assessments.append(assessment)
        documents.append({'document_id':doc_id,'path':doc['path'],'status':status['status'],
            'reference_facts':len(facts),'elapsed_seconds':status['elapsed_seconds'],
            'telemetry':telemetry,'diagnostics':diagnostics,
            'events_path':str(events_path),'result_path':status.get('result')})
    code_changes = [name for name,h in json.loads((root/'code-hashes.json').read_text()).items()
                    if digest(PROJECT/name)!=h]
    return {'schema_version':'golden-extraction-evaluation-v1',
        'configuration':{k:manifest.get(k) for k in ('phase','classification_model',
            'classification_effort','extraction_model','extraction_effort','reuse_cache',
            'max_batch_concurrency','minimum_request_start_gap_seconds','max_output_tokens')},
        'reference_is_provisional':True,'reference_sha256':digest(refs/'reference.draft.json'),
        'documents':documents,'assessments':assessments,'agreement':summarize_assessments(assessments),
        'completed_documents':sum(d['status']=='completed' for d in documents),
        'total_documents':len(documents),
        'known_estimated_usd':sum(d['telemetry']['known_cost_by_currency'].get('USD',0) for d in documents),
        'unknown_cost_requests':sum(d['telemetry']['unknown_cost_requests'] for d in documents),
        'request_count':sum(d['telemetry']['request_count'] for d in documents),
        'retry_requests':sum(d['telemetry']['retry_requests'] for d in documents),
        'audit':{'source_hashes_match':True,'frozen_reference_matches_backup':True,
                 'original_draft_preserved':True,'earlier_review_revisions_preserved':True,
                 'production_code_changes_during_run':code_changes},
        'limitations':['97 initial AI facts are partial, provisional references.',
            'Unlisted candidate facts remain unassessed, so exhaustive precision is unavailable.',
            'Failures are execution failures and receive no extraction agreement score.',
            'Model estimates use dated gateway prices, not invoices.',
            'Semantic judgments by Codex are AI-assisted and require human review.']}


def render_report(report):
    """Readable companion to the full machine-readable comparison."""
    lines = ['# Golden end-to-end extraction evaluation', '',
        'Configuration: `'+json.dumps(report['configuration'],sort_keys=True)+'`.', '',
        f"Completed extraction: **{report['completed_documents']}/{report['total_documents']} documents**.",
        f"LLM request attempts recorded: **{report['request_count']}**, retries: **{report['retry_requests']}**.",
        f"Known estimated cost: **${report['known_estimated_usd']:.6f} USD**; "
        f"unknown-cost requests: **{report['unknown_cost_requests']}**.", '',
        '| Document | Extraction | Reference facts | Seconds | Calls | Known USD | Failure stage |',
        '| --- | --- | ---: | ---: | ---: | ---: | --- |']
    for doc in report['documents']:
        t=doc['telemetry']
        lines.append(f"| {doc['document_id']} | {doc['status']} | {doc['reference_facts']} | "
            f"{doc['elapsed_seconds']:.1f} | {t['request_count']} | "
            f"{t['known_cost_by_currency'].get('USD',0):.6f} | {doc['diagnostics']['failed_stage'] or '-'} |")
    lines += ['', '## Reference agreement', '']
    for tier,data in report['agreement'].items():
        score=data['strict_agreement']
        label=f'{score:.1%}' if score is not None else 'Unavailable: no assessable completed facts'
        lines += [f'- {tier}: {label}; {data["assessed"]} assessed facts; counts {data["counts"]}.']
    lines += ['', '## Failure evidence', '']
    for doc in report['documents']:
        if doc['status']=='failed':
            diagnostics=doc['diagnostics']
            lines.append(f'- {doc["document_id"]}: {diagnostics.get("local_reproduction") or diagnostics.get("error_type")}; '
                f'HTTP statuses {diagnostics.get("http_statuses",[])}. '
                f'Saved events: `{doc["events_path"]}`.')
    lines += ['', '## Preservation and limitations', '',
        '- All evaluated sources and frozen references passed fingerprint checks.',
        '- Original draft and earlier human review revisions were preserved.',
        f'- Production files changed during execution: {report["audit"]["production_code_changes_during_run"]}.']
    lines += ['- '+note for note in report['limitations']]
    return '\n'.join(lines)+'\n'


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('action',choices=['prepare','prepare-recovery','run','worker','report'])
    parser.add_argument('root',type=Path)
    parser.add_argument('--document')
    parser.add_argument('--baseline',type=Path)
    parser.add_argument('--classification-model')
    parser.add_argument('--extraction-model')
    args=parser.parse_args(); root=args.root.resolve()
    if args.action=='prepare': prepare(root)
    elif args.action=='prepare-recovery': prepare_recovery(root,args.baseline,
        classification_model=args.classification_model,extraction_model=args.extraction_model)
    elif args.action=='worker': worker(root,args.document)
    elif args.action=='run': run(root)
    else:
        report=build_report(root)
        write_json(root/'offline-evaluation/comparison.json',report)
        (root/'offline-evaluation/report.md').write_text(render_report(report))
        print(json.dumps({k:report[k] for k in ('completed_documents','total_documents','request_count','known_estimated_usd')}))
