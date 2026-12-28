"""Regression tests for sequential stage reindexing (S1–S4 + LLM) and backward compatibility."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess

import pytest

import credit_agreement_extractor.review as review_module
from credit_agreement_extractor.review import (
    build_model_exchanges,
    build_stage_review,
    build_topic_review,
    load_run_review,
    render_run_review,
    review_layout,
)
from credit_agreement_extractor.stages import (
    CANONICAL_STAGES,
    CANONICAL_TO_LEGACY,
    LEGACY_TO_CANONICAL,
    SNAPSHOT_FILENAME_RE,
    normalize_stage,
    stage_aliases,
)
from credit_agreement_extractor.tracing import summarize_run
from credit_agreement_extractor.workbench import Workbench
from credit_agreement_extractor.workbench_data import project_batches, project_stages


def test_stage_registry_bijection_and_allowlist():
    assert set(CANONICAL_STAGES) == set(CANONICAL_TO_LEGACY.keys())
    assert set(CANONICAL_TO_LEGACY.values()) == set(LEGACY_TO_CANONICAL.keys())
    for legacy, canonical in LEGACY_TO_CANONICAL.items():
        assert CANONICAL_TO_LEGACY[canonical] == legacy
        assert normalize_stage(legacy) == canonical
        assert normalize_stage(canonical) == canonical
        assert stage_aliases(canonical) == (canonical, legacy)
    assert 'B6' not in LEGACY_TO_CANONICAL
    assert normalize_stage('B6') == 'B6'
    assert normalize_stage(None) is None

    valid_names = [
        'S1-input-abc.json', 'S1.3a-output-abc.json', 'S1.11-output-artifacts-abc.json',
        'S2.1-output-abc.json', 'S2.2-request-abc.json', 'S2.4-selection-abc.json',
        'S2.5-evidence-packet-abc.json', 'S3.1-request-abc.json', 'S3.2-index-abc.json',
        'S3.3-output-abc.json', 'S3.4-lookup-abc.json', 'S4.2-evidence-abc.json',
        'S4.3-validation-abc.json', 'S4.4-manifest-abc.json', 'LLM-request-abc.json',
        'A-input-abc.json', 'A3.1-output-abc.json', 'B2-request-abc.json',
        'E1.1-index-abc.json', 'D4-output-abc.json', 'C-response-abc.json',
    ]
    for name in valid_names:
        match = SNAPSHOT_FILENAME_RE.fullmatch(name)
        assert match is not None, f'Expected allowlist match for {name}'
        assert name.startswith(match.group(1) + '-')

    invalid_names = [
        'S9-output-a.json', 'S2.6-output-a.json', 'S3.5-output-a.json',
        'S4.5-output-a.json', 'A99-output-a.json', 'unrelated.json',
        'arbitrary.json', 'S1.0-output-a.json',
    ]
    for name in invalid_names:
        assert SNAPSHOT_FILENAME_RE.fullmatch(name) is None, f'Unexpected match for {name}'


@pytest.mark.parametrize('transport_stage', ['LLM', 'C'])
def test_summarize_run_correlates_failed_transport_spans_for_new_and_legacy(tmp_path, transport_stage):
    folder = tmp_path / f'run-{transport_stage}'
    folder.mkdir()
    events = [
        {'event': 'llm_attempt', 'span_id': 'sp-1', 'stage': transport_stage,
         'status': 'received', 'model': 'deepseek-v4-pro',
         'usage': {'input_tokens': 100, 'output_tokens': 20},
         'cost': {'kind': 'estimated', 'amount': 0.001, 'currency': 'USD'}},
        {'event': 'stage_finished', 'span_id': 'sp-1', 'stage': transport_stage, 'status': 'failed'},
    ]
    (folder / 'events.jsonl').write_text('\n'.join(json.dumps(e) for e in events) + '\n')
    result = summarize_run(folder.name, trace_root=tmp_path)
    assert result['request_count'] == 1
    assert result['failed_requests'] == 1


def test_project_stages_and_batches_support_canonical_legacy_v2_and_historical():
    # 1. Brand-new canonical run
    new_events = [
        {'event': 'stage_started', 'stage': 'S1.1', 'span_id': 'a'},
        {'event': 'stage_finished', 'stage': 'S1.1', 'span_id': 'a', 'status': 'completed'},
        {'event': 'stage_started', 'stage': 'S3.1', 'span_id': 'e'},
        {'event': 'stage_finished', 'stage': 'S3.1', 'span_id': 'e', 'status': 'completed'},
        {'event': 'stage_started', 'stage': 'S3.2', 'span_id': 'e2'},
        {'event': 'stage_finished', 'stage': 'S3.2', 'span_id': 'e2', 'status': 'completed'},
        {'event': 'stage_started', 'stage': 'LLM', 'span_id': 'c'},
        {'event': 'stage_finished', 'stage': 'LLM', 'span_id': 'c', 'status': 'completed'},
        {'event': 'batch_validated', 'stage': 'S2.2', 'batch_id': 'batch-1'},
    ]
    projected_new = project_stages(new_events, {'status': 'completed'})
    assert projected_new['S1.1']['status'] == 'completed'
    assert projected_new['S3.1']['status'] == 'completed'
    assert projected_new['S3.2']['status'] == 'completed'
    assert projected_new['LLM']['status'] == 'completed'
    assert project_batches(new_events)['completed'] == 1

    # 2. Saved legacy stage-b-v2 run (A/B1-B5/E1-E3/D1-D4/C)
    legacy_v2_events = [
        {'event': 'pipeline_layout', 'stage': 'B2', 'pipeline_layout': 'stage-b-v2'},
        {'event': 'cache_hit', 'stage': 'A3.1'},
        {'event': 'stage_finished', 'stage': 'B2', 'span_id': 'b2', 'status': 'completed'},
        {'event': 'stage_finished', 'stage': 'E1', 'span_id': 'e1', 'status': 'completed'},
        {'event': 'stage_finished', 'stage': 'E1.1', 'span_id': 'e11', 'status': 'completed'},
        {'event': 'stage_finished', 'stage': 'E2', 'span_id': 'e2', 'status': 'completed'},
        {'event': 'stage_finished', 'stage': 'E3', 'span_id': 'e3', 'status': 'completed'},
        {'event': 'stage_finished', 'stage': 'D4', 'span_id': 'd4', 'status': 'completed'},
        {'event': 'stage_finished', 'stage': 'C', 'span_id': 'c', 'status': 'completed'},
        {'event': 'batch_validated', 'stage': 'B2', 'batch_id': 'batch-1'},
    ]
    legacy_job = {'status': 'historical', 'pipeline_layout': 'stage-b-v2'}
    projected_v2 = project_stages(legacy_v2_events, legacy_job)
    assert projected_v2['S1.3a']['status'] == 'cached'
    assert projected_v2['S2.2']['status'] == 'completed'
    assert projected_v2['S3.1']['status'] == 'completed'
    assert projected_v2['S3.2']['status'] == 'completed'
    assert projected_v2['S3.3']['status'] == 'completed'
    assert projected_v2['S3.4']['status'] == 'completed'
    assert projected_v2['S4.4']['status'] == 'completed'
    assert projected_v2['LLM']['status'] == 'completed'
    assert projected_v2['D4']['status'] == 'completed'
    assert project_batches(legacy_v2_events)['completed'] == 1

    # 3. Historical unmarked run (B2 was heuristics, B3 was LLM, B4 was map, B6 was evidence)
    historical_events = [
        {'event': 'stage_finished', 'stage': 'B2', 'span_id': 'h2', 'status': 'completed'},
        {'event': 'stage_finished', 'stage': 'B3', 'span_id': 'h3', 'status': 'completed'},
        {'event': 'stage_finished', 'stage': 'B6', 'span_id': 'h6', 'status': 'completed'},
    ]
    historical_job = {'status': 'historical', 'pipeline_layout': None}
    projected_hist = project_stages(historical_events, historical_job)
    assert projected_hist['B2']['status'] == 'completed'
    assert projected_hist['B3']['status'] == 'completed'
    assert projected_hist['B6']['status'] == 'completed'
    assert projected_hist['S2.2']['status'] == 'unrecorded'
    assert projected_hist['S2.3']['status'] == 'unrecorded'


def test_workbench_history_and_result_fallback_work_for_canonical_and_legacy(tmp_path):
    corpus = tmp_path / 'raw_documents/pdf'
    corpus.mkdir(parents=True)
    pdf = corpus / 'sample.pdf'
    pdf.write_bytes(b'%PDF-1.4 sample')
    digest = hashlib.sha256(b'%PDF-1.4 sample').hexdigest()

    for run_id, files in [
        ('new-s1', {'S1-input-1.json': {'args': [str(pdf)]}, 'S4.4-output-1.json': {'parties': [], 'ok': 'new'}}),
        ('new-s4-hash', {'S4.1-input-1.json': {'args': [{'source_sha256': digest}]}, 'S4.1-output-1.json': {'parties': [], 'ok': 's41'}}),
        ('legacy-a', {'A-input-1.json': {'args': [str(pdf)]}, 'D4-output-1.json': {'parties': [], 'ok': 'old'}}),
    ]:
        debug = tmp_path / 'tmp/runs' / run_id / 'debug'
        debug.mkdir(parents=True)
        for name, payload in files.items():
            (debug / name).write_text(json.dumps(payload))

    wb = Workbench(tmp_path)
    try:
        assert wb.run_data('new-s1')['job']['document_id'] == 'sample.pdf'
        assert wb.run_data('new-s1')['result'] == {'parties': [], 'ok': 'new'}
        assert wb.run_data('new-s4-hash')['job']['document_id'] == 'sample.pdf'
        assert wb.run_data('new-s4-hash')['result'] == {'parties': [], 'ok': 's41'}
        assert wb.run_data('legacy-a')['job']['document_id'] == 'sample.pdf'
        assert wb.run_data('legacy-a')['result'] == {'parties': [], 'ok': 'old'}
    finally:
        wb.close()


def test_review_loads_canonical_s1_to_s4_llm_and_rejects_untrusted_s1_layout(tmp_path):
    assert review_layout({'events': [{'stage': 'S1', 'event': 'pipeline_layout', 'pipeline_layout': 'stage-b-v2'}],
                          'snapshots': []}) == 'historical'
    assert review_layout({'events': [{'stage': 'S2.3', 'event': 'source_artifact', 'pipeline_layout': 'stage-b-v2'}],
                          'snapshots': []}) == 'historical'

    run = tmp_path / 'canonical-run'
    debug = run / 'debug'
    debug.mkdir(parents=True)
    events = [
        {'stage': 'S1', 'event': 'stage_finished', 'status': 'completed'},
        {'stage': 'S2.2', 'event': 'pipeline_layout', 'pipeline_layout': 'stage-b-v2'},
        {'stage': 'S3.1', 'event': 'stage_finished', 'status': 'completed'},
        {'stage': 'S4.4', 'event': 'stage_finished', 'status': 'completed'},
    ]
    (run / 'events.jsonl').write_text('\n'.join(json.dumps(e) for e in events) + '\n')

    chunk = {
        'chunk_id': 'chunk-1', 'pages': [1], 'content': 'Interest rate is 5%.',
        'items': [{'item_id': '#/texts/1', 'original_text': 'Interest rate is 5%.', 'pages': [1], 'heading_path': []}],
    }
    group = {
        'group_id': 'g1', 'evidence_item_ids': ['#/texts/1'], 'context_item_ids': [],
        'evidence_pages': [1], 'context_pages': [], 'source_chunk_ids': ['chunk-1'],
    }
    snapshots = {
        'S1-output-artifacts-1.json': {
            'manifest_path': {'source': {'name': 'deal.pdf'}},
            'docling_json_path': {'texts': [{'self_ref': '#/texts/1', 'text': 'Interest rate is 5%.'}]},
        },
        'S2.1-output-artifacts-1.json': {'chunks_json_path': {'chunks': [chunk]}},
        'S2.2-request-1.json': {'attempt_id': 'cls-1', 'batch_id': 'batch-1', 'attempt': 1},
        'S2.2-response-1.json': {'attempt_id': 'cls-1', 'batch_id': 'batch-1', 'attempt': 1},
        'S2.2-final-1.json': {
            'schema_version': 2, 'profile': {'pipeline_layout': 'stage-b-v2'},
            'classifications': [{'chunk_id': 'chunk-1', 'topics': [{'topic': 'interest_and_fees', 'groups': [group]}]}],
        },
        'S2.3-final-1.json': {
            'schema_version': 2, 'topics': {'interest_and_fees': [group]}, 'unclassified_chunk_ids': [],
        },
        'S3.1-request-1.json': {'attempt_id': 'def-1', 'batch_id': 'e1-batch-1', 'attempt': 1},
        'S3.1-response-1.json': {'attempt_id': 'def-1', 'batch_id': 'e1-batch-1', 'attempt': 1},
        'S3.2-output-1.json': {'term_count': 1, 'definitions': [{'term': 'EBITDA'}]},
        'S4.2-request-1.json': {'_trace': {'attempt_id': 'ext-1'}},
        'S4.2-response-1.json': {'_trace': {'attempt_id': 'ext-1'}},
        'S4.3-validation-1.json': {'_trace': {'attempt_id': 'ext-1'}, 'errors': ['minor']},
        'S4.4-output-1.json': {'parties': [], 'source_evidence': {'#/texts/1': {'item_id': '#/texts/1', 'text': 'Interest rate is 5%.', 'pages': [1]}}},
        'LLM-input-1.json': {'args': ['req'], '_trace': {'span_id': 'sp-llm'}},
        'LLM-output-1.json': {'text': 'resp', '_trace': {'span_id': 'sp-llm'}},
        'LLM-request-1.json': {'payload': {'model': 'deepseek-v4-pro'}},
        'LLM-response-1.json': {'text': '{}'},
    }
    for name, payload in snapshots.items():
        (debug / name).write_text(json.dumps(payload))

    loaded = load_run_review('canonical-run', trace_root=tmp_path)
    assert review_layout(loaded) == 'stage-b-v2'
    topic_view = build_topic_review(loaded)
    assert topic_view['classification_stage'] == 'S2.2'
    assert topic_view['map_stage'] == 'S2.3'
    assert topic_view['passage_topics']['interest_and_fees'][0]['evidence_items'][0]['text'] == 'Interest rate is 5%.'

    exchanges = build_model_exchanges(loaded)
    assert len(exchanges) == 3
    ext_exchange = next(e for e in exchanges if e['request'] == 'S4.2-request-1.json')
    assert ext_exchange['response'] == 'S4.2-response-1.json'
    assert ext_exchange['error'] == 'S4.3-validation-1.json'

    stages = build_stage_review(loaded)
    assert stages['S3.2']['return_value']['term_count'] == 1
    assert stages['S4.4']['return_value']['source_evidence']['#/texts/1']['text'] == 'Interest rate is 5%.'
    assert stages['LLM']['input']['args'] == ['req']
    assert stages['LLM']['return_value']['text'] == 'resp'

    html = render_run_review(loaded)
    assert 'deal.pdf' in html
    assert 'S2.2-request-1.json' in html
    assert 'S3.1-request-1.json' in html
    assert 'S4.2-request-1.json' in html
    assert 'LLM-request-1.json' in html

    # Execute review.html JS in Node to verify S3 Definitions & LLM Gateway views render cleanly.
    node = shutil.which('node')
    if node is None:
        return
    embedded = re.search(r'id="run-data">(.*?)</script>', html, re.S).group(1)
    script = re.findall(r'<script>(.*?)</script>', Path(review_module.__file__).with_name('review.html').read_text(), re.S)[0]
    harness = r'''
class Element {
 constructor(){this.children=[];this.dataset={};this.style={};this.classList={toggle(){},remove(){},add(){}};this.value='';this.textContent=''}
 append(...items){this.children.push(...items)}
 replaceChildren(...items){this.children=items}
 setAttribute(){}
 addEventListener(){}
 get options(){return this.children}
 querySelector(){return this.children[0]}
 querySelectorAll(){return []}
}
const elements=new Map();
const document={body:new Element(),getElementById(id){if(!elements.has(id))elements.set(id,new Element());return elements.get(id)},createElement(){return new Element()},createTextNode(text){return {textContent:text}},querySelector(id){return this.getElementById(id)},querySelectorAll(){return []}};
document.getElementById('run-data').textContent=RAW;
'''
    checks = r'''
function visible(element){return [element.textContent,...(element.children||[]).map(visible)].join(' ')}
stage='S3';render();const s3=visible(document.getElementById('source'))+' || '+visible(document.getElementById('classification'));
stage='LLM';render();const llm=visible(document.getElementById('source'))+' || '+visible(document.getElementById('classification'));
stage='S4';render();const s4=visible(document.getElementById('source'))+' || '+visible(document.getElementById('classification'));
console.log(JSON.stringify({s3,llm,s4}));
'''
    proc = subprocess.run(
        [node, '-'],
        input='const RAW=' + json.dumps(embedded) + ';\n' + harness + script + checks,
        text=True, capture_output=True, check=True,
    )
    rendered = json.loads(proc.stdout)
    assert 'EBITDA' in rendered['s3']
    assert 'LLM-request-1.json' in rendered['llm']
    assert 'Interest rate is 5%.' in rendered['s4']
