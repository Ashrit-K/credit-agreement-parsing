"""Tests for paired workbench LLM trace exchanges, natural ordering, and snapshot labels."""
from __future__ import annotations

import json
import os

from credit_agreement_extractor.workbench import Workbench
from credit_agreement_extractor.workbench_data import (
    build_workbench_snapshot_index,
    snapshot_metadata,
)


def _write(path, payload, mtime=None):
    path.write_text(json.dumps(payload), encoding='utf-8')
    if mtime is not None:
        os.utime(path, (mtime, mtime))


def test_paired_exchanges_sort_naturally_across_concurrent_batches_and_specialists(tmp_path):
    run = tmp_path / 'run-1'
    debug = run / 'debug'
    debug.mkdir(parents=True)

    # Write batch-000002 BEFORE batch-000001 (simulating 5-way concurrency)
    _write(debug / 'B2-request-b2.json', {
        'batch_id': 'batch-000002', 'attempt': 1, 'attempt_id': 'att-2',
        'evidence': {'chunks': [{'chunk_id': 'chunk-000006', 'items': [{'pages': [6]}]}]},
    }, mtime=100)
    _write(debug / 'B2-request-b1.json', {
        'batch_id': 'batch-000001', 'attempt': 1, 'attempt_id': 'att-1',
        'evidence': {'chunks': [
            {'chunk_id': 'chunk-000001', 'items': [{'pages': [1, 2]}]},
            {'chunk_id': 'chunk-000002', 'items': [{'pages': [3, 5]}]},
        ]},
    }, mtime=101)
    _write(debug / 'B2-response-b2.json', {
        'batch_id': 'batch-000002', 'attempt': 1, 'attempt_id': 'att-2',
        'response': {'text': '{"classifications":[]}'},
    }, mtime=102)
    _write(debug / 'B2-response-b1.json', {
        'batch_id': 'batch-000001', 'attempt': 1, 'attempt_id': 'att-1',
        'response': {'text': '{"classifications":[]}'},
    }, mtime=103)

    # S3.1 / E1 batches with a validation error on e1-batch-000001 attempt 1
    _write(debug / 'E1-request-e2.json', {
        'batch_id': 'e1-batch-000002', 'attempt': 1, 'attempt_id': 'e-att-2',
        'evidence': {'definition_passages': [{'evidence': [{'pages': [8]}]}]},
    }, mtime=104)
    _write(debug / 'E1-request-e1.json', {
        'batch_id': 'e1-batch-000001', 'attempt': 1, 'attempt_id': 'e-att-1',
        'evidence': {'definition_passages': [{'evidence': [{'pages': [4, 5]}]}]},
    }, mtime=105)
    _write(debug / 'E1-validation-error-e1.json', {
        'batch_id': 'e1-batch-000001', 'attempt': 1, 'attempt_id': 'e-att-1',
        'error_type': 'ValueError',
    }, mtime=106)

    # Stage 4 specialists written out of canonical order + D3 validation paired onto D2
    _write(debug / 'D2-request-cov.json', {
        'specialist': 'covenants',
        '_trace': {'attempt': 1, 'attempt_id': 'd-cov', 'batch_id': 'd-covenants-1'},
    }, mtime=107)
    _write(debug / 'D2-response-cov.json', {
        'specialist': 'covenants', 'text': '{"covenants":[]}',
        '_trace': {'attempt': 1, 'attempt_id': 'd-cov', 'batch_id': 'd-covenants-1'},
    }, mtime=108)
    _write(debug / 'D3-validation-cov.json', {
        'specialist': 'covenants', 'diagnostics': ['bad citation'],
        '_trace': {'attempt': 1, 'attempt_id': 'd-cov', 'batch_id': 'd-covenants-1'},
    }, mtime=109)
    _write(debug / 'D2-request-core.json', {
        'specialist': 'core_terms',
        '_trace': {'attempt': 1, 'attempt_id': 'd-core', 'batch_id': 'd-core_terms-1'},
    }, mtime=110)
    _write(debug / 'D2-response-core.json', {
        'specialist': 'core_terms', 'text': '{"parties":[]}',
        '_trace': {'attempt': 1, 'attempt_id': 'd-core', 'batch_id': 'd-core_terms-1'},
    }, mtime=111)

    # Shared LLM gateway paired by span_id
    _write(debug / 'C-request-1.json', {
        'api_style': 'chat_completions', 'payload': {'model': 'deepseek-v4-pro'},
        '_trace': {'span_id': 'sp-1', 'batch_id': 'd-covenants-1', 'attempt': 1},
    }, mtime=112)
    _write(debug / 'C-response-1.json', {
        'model': 'deepseek-v4-pro', 'choices': [],
        '_trace': {'span_id': 'sp-1', 'batch_id': 'd-covenants-1', 'attempt': 1},
    }, mtime=113)

    # Additional labeled artifacts (including heavy artifact that should not be parsed)
    (debug / 'A3.1-output-artifacts-heavy.json').write_text('{invalid json skipped}')
    _write(debug / 'E1.1-index-1.json', {'term_count': 119, 'definitions': []}, mtime=114)
    _write(debug / 'E2-output-1.json', {
        'matched_terms': {'direct': ['Affiliate', 'Indebtedness'], 'cross_referenced': ['Control']},
        'matched_count': 3, 'available_count': 119,
    }, mtime=115)
    _write(debug / 'B5-evidence-packet-1.json', {
        'topics': {'covenants': [{'group_id': 'g1'}, {'group_id': 'g2'}]},
    }, mtime=116)

    snaps = snapshot_metadata(run)
    labels, exchanges = build_workbench_snapshot_index(run, snaps, historical=False)

    # S2.2 exchanges sorted batch-000001 first despite later mtime
    s22 = [ex for ex in exchanges if ex['canonical_stage'] == 'S2.2']
    assert [ex['batch_id'] for ex in s22] == ['batch-000001', 'batch-000002']
    assert s22[0]['request'] == 'B2-request-b1.json'
    assert s22[0]['response'] == 'B2-response-b1.json'
    assert s22[0]['pages'] == [1, 2, 3, 5]
    assert 'pp. 1–5' in s22[0]['label'] and '2 chunks' in s22[0]['label']

    # S3.1 exchanges sorted e1-batch-000001 first with validation error paired
    s31 = [ex for ex in exchanges if ex['canonical_stage'] == 'S3.1']
    assert [ex['batch_id'] for ex in s31] == ['e1-batch-000001', 'e1-batch-000002']
    assert s31[0]['error'] == 'E1-validation-error-e1.json'
    assert s31[0]['status'] == 'error'
    assert 'validation error' in s31[0]['label']

    # S4.2 exchanges sorted core_terms before covenants, with D3 validation attached
    s42 = [ex for ex in exchanges if ex['canonical_stage'] == 'S4.2']
    assert [ex['specialist'] for ex in s42] == ['core_terms', 'covenants']
    assert s42[1]['error'] == 'D3-validation-cov.json'
    assert s42[1]['status'] == 'error'

    # Shared LLM gateway paired by span_id with inferred specialist + model label
    llm = [ex for ex in exchanges if ex['canonical_stage'] == 'LLM']
    assert len(llm) == 1
    assert llm[0]['request'] == 'C-request-1.json'
    assert llm[0]['response'] == 'C-response-1.json'
    assert 'S4.2 · covenants' in llm[0]['label'] and 'deepseek-v4-pro' in llm[0]['label']

    # Readable snapshot labels (and heavy artifact skipped safely)
    assert labels['A3.1-output-artifacts-heavy.json'] == 'S1.3a · output artifacts'
    assert '119 terms' in labels['E1.1-index-1.json']
    assert '2 direct / 1 xref' in labels['E2-output-1.json']
    assert 'covenants (2 groups)' in labels['B5-evidence-packet-1.json']


def test_workbench_run_data_exposes_exchanges_without_changing_snapshots_contract(tmp_path):
    corpus = tmp_path / 'raw_documents/pdf'
    corpus.mkdir(parents=True)
    (corpus / '015.pdf').write_bytes(b'%PDF-1.4')
    debug = tmp_path / 'tmp/runs/demo/debug'
    debug.mkdir(parents=True)
    _write(debug / 'S2.2-request-1.json', {
        'batch_id': 'batch-000001', 'attempt': 1, 'attempt_id': 'x1',
        'evidence': {'chunks': [{'chunk_id': 'chunk-000001', 'items': [{'pages': [1]}]}]},
    })
    _write(debug / 'S2.2-response-1.json', {
        'batch_id': 'batch-000001', 'attempt': 1, 'attempt_id': 'x1',
        'response': {'text': '{"classifications":[]}'},
    })
    wb = Workbench(tmp_path)
    try:
        data = wb.run_data('demo')
        assert data['snapshots'] == [
            {'filename': 'S2.2-request-1.json', 'stage': 'S2.2'},
            {'filename': 'S2.2-response-1.json', 'stage': 'S2.2'},
        ]
        assert len(data['exchanges']) == 1
        assert data['exchanges'][0]['request'] == 'S2.2-request-1.json'
        assert data['exchanges'][0]['response'] == 'S2.2-response-1.json'
        assert 'batch-000001' in data['snapshot_labels']['S2.2-request-1.json']
    finally:
        wb.close()


def test_compact_s3_request_extracts_page_range_alongside_legacy(tmp_path):
    run = tmp_path / 'run-s3'
    debug = run / 'debug'
    debug.mkdir(parents=True)
    _write(debug / 'S3.1-request-1.json', {
        'batch_id': 'e1-batch-000001', 'attempt': 1, 'attempt_id': 's3-compact',
        'evidence': {
            'passages': [{'evidence_item_ids': ['#/texts/1']}],
            'items': {'#/texts/1': {'text': '"Lien" means...', 'pages': [18, 19]}},
        },
    })
    _write(debug / 'S3.1-response-1.json', {
        'batch_id': 'e1-batch-000001', 'attempt': 1, 'attempt_id': 's3-compact',
        'response': {'text': '{"definitions":[]}'},
    })
    snaps = snapshot_metadata(run)
    labels, exchanges = build_workbench_snapshot_index(run, snaps, historical=False)
    assert len(exchanges) == 1
    assert exchanges[0]['pages'] == [18, 19]
    assert 'pp. 18–19' in exchanges[0]['label']
    assert 'pp. 18–19' in labels['S3.1-request-1.json']


def test_openrouter_exchange_metadata_summary_and_split_batch_order(tmp_path):
    from credit_agreement_extractor.review import build_model_exchanges
    from credit_agreement_extractor.tracing import summarize_run

    run = tmp_path / 'or-run'
    debug = run / 'debug'
    debug.mkdir(parents=True)

    events = [
        {
            'event': 'llm_attempt', 'stage': 'LLM', 'span_id': 'sp-or-1',
            'batch_id': 'e1-batch-000007-s1', 'attempt': 1, 'attempt_id': 'att-s1',
            'model': 'deepseek-v4.1-flash',
            'provider_model': 'deepseek/deepseek-v4.1-flash-1214',
            'upstream_provider': 'Morph', 'gateway': 'openrouter',
            'status': 'received',
            'usage': {'input_tokens': 500, 'output_tokens': 120},
            'cost': {'kind': 'reported', 'amount': 0.00042, 'currency': 'USD'},
            'latency_seconds': 2.1,
        },
        {
            'event': 'llm_attempt', 'stage': 'LLM', 'span_id': 'sp-or-2',
            'batch_id': 'e1-batch-000007-s2', 'attempt': 1, 'attempt_id': 'att-s2',
            'model': 'deepseek-v4.1-flash',
            'provider_model': 'deepseek/deepseek-v4.1-flash-1214',
            'upstream_provider': 'DeepInfra', 'gateway': 'openrouter',
            'status': 'received',
            'usage': {'input_tokens': 600, 'output_tokens': 130},
            'cost': {'kind': 'reported', 'amount': 0.00058, 'currency': 'USD'},
            'latency_seconds': 2.5,
        },
    ]
    (run / 'events.jsonl').write_text('\n'.join(json.dumps(e) for e in events) + '\n')

    # Write s2 BEFORE s1 to confirm natural split ordering
    _write(debug / 'S3.1-request-s2.json', {
        'batch_id': 'e1-batch-000007-s2', 'attempt': 1, 'attempt_id': 'att-s2',
        'evidence': {'passages': [], 'items': {'#/texts/2': {'text': 'B', 'pages': [20]}}},
    }, mtime=100)
    _write(debug / 'S3.1-response-s2.json', {
        'batch_id': 'e1-batch-000007-s2', 'attempt': 1, 'attempt_id': 'att-s2',
        'response': {'text': '{"definitions":[]}', 'cost': {'kind': 'reported', 'amount': 0.00058, 'currency': 'USD'}},
    }, mtime=101)
    _write(debug / 'S3.1-request-s1.json', {
        'batch_id': 'e1-batch-000007-s1', 'attempt': 1, 'attempt_id': 'att-s1',
        'evidence': {'passages': [], 'items': {'#/texts/1': {'text': 'A', 'pages': [19]}}},
    }, mtime=102)
    _write(debug / 'S3.1-response-s1.json', {
        'batch_id': 'e1-batch-000007-s1', 'attempt': 1, 'attempt_id': 'att-s1',
        'response': {'text': '{"definitions":[]}', 'cost': {'kind': 'reported', 'amount': 0.00042, 'currency': 'USD'}},
    }, mtime=103)
    _write(debug / 'LLM-request-1.json', {
        'gateway': 'openrouter', 'canonical_model': 'deepseek-v4.1-flash',
        'payload': {'model': 'deepseek/deepseek-v4.1-flash-1214'},
        '_trace': {'span_id': 'sp-or-1', 'batch_id': 'e1-batch-000007-s1', 'attempt': 1},
    }, mtime=104)
    _write(debug / 'LLM-response-1.json', {
        'model': 'deepseek/deepseek-v4.1-flash-1214', 'provider': 'Morph',
        'usage': {'cost': 0.00042},
        '_trace': {'span_id': 'sp-or-1', 'batch_id': 'e1-batch-000007-s1', 'attempt': 1},
    }, mtime=105)

    snaps = snapshot_metadata(run)
    _, exchanges = build_workbench_snapshot_index(run, snaps, historical=False, events=events)
    s31 = [ex for ex in exchanges if ex['canonical_stage'] == 'S3.1']
    assert [ex['batch_id'] for ex in s31] == ['e1-batch-000007-s1', 'e1-batch-000007-s2']
    assert s31[0]['gateway'] == 'openrouter'
    assert s31[0]['upstream_provider'] == 'Morph'
    assert s31[0]['provider_model'] == 'deepseek/deepseek-v4.1-flash-1214'
    assert s31[0]['cost']['kind'] == 'reported'

    llm = [ex for ex in exchanges if ex['canonical_stage'] == 'LLM']
    assert llm[0]['gateway'] == 'openrouter'
    assert llm[0]['upstream_provider'] == 'Morph'
    assert llm[0]['provider_model'] == 'deepseek/deepseek-v4.1-flash-1214'
    assert llm[0]['cost'] == {'kind': 'reported', 'amount': 0.00042, 'currency': 'USD'}

    summary = summarize_run('or-run', trace_root=tmp_path)
    assert summary['reported_cost_requests'] == 2
    assert summary['estimated_cost_requests'] == 0
    assert summary['reported_cost_by_currency']['USD'] == 0.001
    assert summary['gateways'] == ['openrouter']
    assert summary['upstream_providers'] == ['DeepInfra', 'Morph']

    review_ex = build_model_exchanges({
        'pipeline_layout': 'stage-b-v2',
        'events': events,
        'snapshots': [
            {'filename': 'S3.1-request-s1.json', 'data': json.loads((debug / 'S3.1-request-s1.json').read_text())},
            {'filename': 'S3.1-response-s1.json', 'data': json.loads((debug / 'S3.1-response-s1.json').read_text())},
        ],
    })
    assert review_ex[0]['gateway'] == 'openrouter'
    assert review_ex[0]['upstream_provider'] == 'Morph'
    assert review_ex[0]['cost']['kind'] == 'reported'
