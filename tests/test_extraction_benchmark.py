"""Safety checks for source-only end-to-end evaluation workers."""
import importlib.util
from pathlib import Path
import pytest

def module():
    path = Path(__file__).parents[1] / 'evaluations/extraction_benchmark.py'
    spec = importlib.util.spec_from_file_location('extraction_benchmark', path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

def test_manifest_does_not_export_reference_answers(tmp_path):
    m = module()
    source = tmp_path / 'raw_documents/test.pdf'
    source.parent.mkdir(); source.write_bytes(b'public source')
    result = m.source_manifest(tmp_path, [{'id':'011','path':'raw_documents/test.pdf',
                                         'answers':['SECRET_REFERENCE']}])
    assert set(result[0]) == {'id','path','source_sha256'}
    assert 'SECRET_REFERENCE' not in str(result)

def test_guard_blocks_file_and_sqlite_reference_reads(tmp_path):
    m = module(); protected = tmp_path / 'references'
    for event, args in [('open',(str(protected/'draft.json'),'r',0)),
                        ('sqlite3.connect',(str(protected/'review.sqlite3'),))]:
        with pytest.raises(PermissionError): m.check_reference_access(event,args,[protected])
    m.check_reference_access('open',(str(tmp_path/'source.pdf'),'r',0),[protected])
    m.check_reference_access('open',(12,'r',0),[protected])

def test_guard_blocks_sqlite_file_uris(tmp_path):
    m = module(); protected = tmp_path / 'references with spaces'
    uri = (protected/'reviews.sqlite3').as_uri() + '?mode=ro'
    with pytest.raises(PermissionError):
        m.check_reference_access('sqlite3.connect',(uri,),[protected])
    with pytest.raises(PermissionError):
        m.check_reference_access('sqlite3.connect',('file:'+str(protected/'reviews.sqlite3')+'?mode=ro',),[protected])
    m.check_reference_access('sqlite3.connect',(':memory:',),[protected])

def test_summary_separates_reference_quality_and_does_not_score_failures():
    m = module()
    rows = [
        {'fact_id':'1','status':'match','reference_tier':'ai_draft'},
        {'fact_id':'2','status':'missing','reference_tier':'ai_draft'},
        {'fact_id':'3','status':'match','reference_tier':'human_approved'},
        {'fact_id':'4','status':'pipeline_failed','reference_tier':'ai_draft'},
        {'fact_id':'5','status':'unresolved','reference_tier':'ai_draft'},
    ]
    result = m.summarize_assessments(rows)
    assert result['ai_draft']['strict_agreement'] == 0.5
    assert result['ai_draft']['assessed'] == 2
    assert result['human_approved']['strict_agreement'] == 1.0
    assert result['ai_draft']['counts']['pipeline_failed'] == 1
    with pytest.raises(ValueError): m.summarize_assessments(rows+[rows[0]])

def test_report_refuses_incomplete_queue(tmp_path):
    import json
    m = module()
    (tmp_path/'inputs.json').write_text(json.dumps({'documents':[{'id':'011'}]}))
    with pytest.raises(ValueError, match='terminal'):
        m.build_report(tmp_path)

def test_terminal_failure_report_preserves_null_agreement(tmp_path):
    import json, zipfile
    m=module(); project=tmp_path/'project'; root=tmp_path/'run'
    m.PROJECT=project
    source=project/'raw_documents/test.pdf'; source.parent.mkdir(parents=True)
    source.write_bytes(b'public pdf')
    draft={'documents':[{'document_id':'011','source_sha256':m.digest(source),
                        'facts':[{'fact_id':'011-F001','field':'parties.borrower',
                                  'proposed_value':'Example Ltd','evidence':[]}]}]}
    original=project/'evaluations/ground_truth/extraction_drafts/2026-10-04/reference.draft.json'
    m.write_json(original,draft)
    m.write_json(root/'references/reference.draft.json',draft)
    m.write_json(root/'references/decisions.json',{})
    hashes={p.name:m.digest(p) for p in (root/'references').iterdir()}
    m.write_json(root/'references/hashes.json',hashes)
    with zipfile.ZipFile(root/'reference-backup.zip','w') as archive:
        for p in (root/'references').iterdir(): archive.write(p,p.name)
    m.write_json(root/'code-hashes.json',{})
    m.write_json(root/'inputs.json',{'documents':m.source_manifest(project,[{'id':'011','path':'raw_documents/test.pdf'}])})
    m.write_json(root/'documents/011/status.json',{'status':'failed','error_type':'ValueError','elapsed_seconds':2})
    events=root/'traces/golden-e2e-011/events.jsonl'; events.parent.mkdir(parents=True)
    events.write_text(json.dumps({'event':'stage_finished','stage':'A10','status':'failed'})+'\n')
    report=m.build_report(root)
    assert report['completed_documents']==0 and report['total_documents']==1
    assert report['request_count']==0 and report['known_estimated_usd']==0
    assert report['agreement']['ai_draft']['strict_agreement'] is None
    assert report['assessments'][0]['status']=='pipeline_failed'
    assert report['assessments'][0]['expected_value']=='Example Ltd'
    assert report['documents'][0]['diagnostics']['failed_stage']=='A10'
    original.write_text('{}')
    with pytest.raises(ValueError,match='draft changed'): m.build_report(root)

def test_candidate_pointer_resolves_actual_output_and_rejects_missing_values():
    m=module()
    result={'parties':[{'name':'Example Ltd'}]}
    assert m.candidate_value(result,'/parties/0/name')=='Example Ltd'
    with pytest.raises(ValueError): m.candidate_value(result,'/parties/9/name')
    with pytest.raises(ValueError): m.candidate_value(result,'parties.0.name')
