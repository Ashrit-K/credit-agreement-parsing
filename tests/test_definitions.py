"""Tests for Stage E (E1/E1.1 definitions index, E2 matching, E3 bounded lookup)."""
from __future__ import annotations

import json
import pytest

from credit_agreement_extractor.chunking import ChunkArtifact
from credit_agreement_extractor.definitions import (
    build_definitions_index,
    lookup_definitions,
    normalize_term,
    select_relevant_definitions,
    validate_definitions_index,
)
from credit_agreement_extractor.llm import LlmResponse
from credit_agreement_extractor.orchestrator import extract_credit_terms
from credit_agreement_extractor.retrieval import document_hash
from credit_agreement_extractor.topic_map import TopicMapArtifact
from credit_agreement_extractor.topic_passages import (
    build_passage_packets,
    validate_passage_classifications,
)
from credit_agreement_extractor.topic_taxonomy import TAXONOMY_VERSION, VOCABULARY


def _make_artifacts_with_definitions(tmp_path):
    """Build synthetic chunks + topic map with both substantive clauses and definitions."""
    items = [
        dict(item_id='#/texts/0', text='"Applicable Margin" means 4.00% per annum, subject to Consolidated Leverage Ratio.',
             original_text='"Applicable Margin" means 4.00% per annum, subject to Consolidated Leverage Ratio.',
             pages=[1], heading_path=[], container_path=[]),
        dict(item_id='#/texts/1', text='"Consolidated Leverage Ratio" means Total Debt divided by Consolidated EBITDA.',
             original_text='"Consolidated Leverage Ratio" means Total Debt divided by Consolidated EBITDA.',
             pages=[1], heading_path=[], container_path=[]),
        dict(item_id='#/texts/2', text='"Consolidated EBITDA" means net income plus interest, taxes, depreciation, and amortization.',
             original_text='"Consolidated EBITDA" means net income plus interest, taxes, depreciation, and amortization.',
             pages=[2], heading_path=[], container_path=[]),
        dict(item_id='#/texts/3', text='"Day" means any calendar day.',
             original_text='"Day" means any calendar day.',
             pages=[2], heading_path=[], container_path=[]),
        dict(item_id='#/texts/4', text='Borrower Ltd borrows USD 10,000,000 from Lender Ltd at SOFR plus the Applicable Margin per day.',
             original_text='Borrower Ltd borrows USD 10,000,000 from Lender Ltd at SOFR plus the Applicable Margin per day.',
             pages=[3], heading_path=[], container_path=[]),
    ]
    doc = dict(
        schema_version=1,
        status='completed',
        source_sha256='b' * 64,
        source_reading_order=[i['item_id'] for i in items],
        chunks=[
            dict(chunk_id='chunk-0', item_ids=['#/texts/0', '#/texts/1'], items=items[:2],
                 content='\n'.join(i['text'] for i in items[:2])),
            dict(chunk_id='chunk-1', item_ids=['#/texts/2', '#/texts/3'], items=items[2:4],
                 content='\n'.join(i['text'] for i in items[2:4])),
            dict(chunk_id='chunk-2', item_ids=['#/texts/4'], items=items[4:],
                 content=items[4]['text']),
        ],
    )
    packets = build_passage_packets(doc, boundary_context_groups=0)
    rows = validate_passage_classifications(
        {'classifications': [
            {'chunk_id': 'chunk-0', 'topics': [
                {'topic': 'contract_definitions', 'groups': [
                    {'evidence_item_ids': ['#/texts/0'], 'context_item_ids': []},
                    {'evidence_item_ids': ['#/texts/1'], 'context_item_ids': []},
                ]}
            ]},
            {'chunk_id': 'chunk-1', 'topics': [
                {'topic': 'contract_definitions', 'groups': [
                    {'evidence_item_ids': ['#/texts/2'], 'context_item_ids': []},
                    {'evidence_item_ids': ['#/texts/3'], 'context_item_ids': []},
                ]}
            ]},
            {'chunk_id': 'chunk-2', 'topics': [
                {'topic': 'parties_and_roles', 'groups': [
                    {'evidence_item_ids': ['#/texts/4'], 'context_item_ids': []},
                ]},
                {'topic': 'facility_and_commitment_terms', 'groups': [
                    {'evidence_item_ids': ['#/texts/4'], 'context_item_ids': []},
                ]},
                {'topic': 'interest_and_fees', 'groups': [
                    {'evidence_item_ids': ['#/texts/4'], 'context_item_ids': []},
                ]},
            ]},
        ]},
        doc,
        packets,
    )
    topics = {t: [] for t in VOCABULARY}
    for row in rows:
        for t in row['topics']:
            topics[t['topic']].extend(t['groups'])
    topic_map_doc = dict(
        schema_version=2,
        status='completed',
        pipeline_layout='stage-b-v2',
        source_sha256=doc['source_sha256'],
        taxonomy_version=TAXONOMY_VERSION,
        chunks_document_sha256=document_hash(doc),
        topics=topics,
    )
    cp = tmp_path / 'document.chunks.json'
    mp = tmp_path / 'document.topic-passage-map.json'
    cp.write_text(json.dumps(doc))
    mp.write_text(json.dumps(topic_map_doc))
    return (
        TopicMapArtifact(doc['source_sha256'], mp),
        ChunkArtifact(doc['source_sha256'], tmp_path, cp, 3, 'test', False),
    )


def test_normalize_term_strips_quotes_and_whitespace():
    assert normalize_term(' "Applicable   Margin" ') == 'applicable margin'
    assert normalize_term('\u201cSOFR\u201d') == 'sofr'


def test_e1_empty_definitions_fast_path_makes_zero_llm_calls(tmp_path):
    from test_orchestrator import artifacts as empty_def_artifacts
    topic_map, chunks = empty_def_artifacts(tmp_path)

    class NeverCall:
        def complete(self, *args, **kwargs):
            pytest.fail('E1 must not call LLM when contract_definitions is empty')

    artifact = build_definitions_index(topic_map, chunks, client=NeverCall(), trace_root=tmp_path / 'runs')
    assert artifact.definition_count == 0
    saved = json.loads(artifact.definitions_json_path.read_text())
    assert saved['status'] == 'completed' and saved['definitions'] == []


def test_e1_indexing_validation_feedback_retry_and_cache_reuse(tmp_path):
    topic_map, chunks = _make_artifacts_with_definitions(tmp_path)
    calls = []

    class FakeE1Client:
        def complete(self, system, evidence, **kwargs):
            calls.append((evidence, kwargs))
            if len(calls) == 1:
                # Hallucinated out-of-scope item ID -> triggers attempt-2 validation_feedback
                bad = {'definitions': [{'term': 'Applicable Margin', 'aliases': [],
                                        'evidence_item_ids': ['#/texts/999'],
                                        'context_item_ids': [], 'cross_references': []}]}
                return LlmResponse(json.dumps(bad), kwargs['model'], kwargs['api_style'], {}, 0.1, {'kind': 'unknown'})
            good = {'definitions': [
                {'term': 'Applicable Margin', 'aliases': ['Margin'],
                 'evidence_item_ids': ['#/texts/0'], 'context_item_ids': [],
                 'cross_references': ['Consolidated Leverage Ratio']},
                {'term': 'Consolidated Leverage Ratio', 'aliases': [],
                 'evidence_item_ids': ['#/texts/1'], 'context_item_ids': [],
                 'cross_references': ['Consolidated EBITDA']},
                {'term': 'Consolidated EBITDA', 'aliases': [],
                 'evidence_item_ids': ['#/texts/2'], 'context_item_ids': [],
                 'cross_references': []},
                {'term': 'Day', 'aliases': [],
                 'evidence_item_ids': ['#/texts/3'], 'context_item_ids': [],
                 'cross_references': []},
            ]}
            return LlmResponse(json.dumps(good), kwargs['model'], kwargs['api_style'], {}, 0.1, {'kind': 'unknown'})

    artifact = build_definitions_index(
        topic_map, chunks, client=FakeE1Client(), debug=True, run_id='e1-test', trace_root=tmp_path / 'runs'
    )
    assert len(calls) == 2
    assert 'validation_feedback' not in calls[0][0]
    assert 'validation_feedback' in calls[1][0]
    assert '#/texts/999' in calls[1][0]['validation_feedback'][0]['message']
    assert calls[0][1]['json_schema'] is not None
    assert artifact.definition_count == 4 and not artifact.cached

    # Second call reuses validated disk cache with zero LLM calls
    reused = build_definitions_index(
        topic_map, chunks, client=FakeE1Client(), trace_root=tmp_path / 'runs'
    )
    assert reused.cached and reused.definition_count == 4 and len(calls) == 2

    # Verify original source wording attached by E1.1 (never rewritten)
    saved = json.loads(artifact.definitions_json_path.read_text())
    assert saved['definitions'][0]['term'] == 'Applicable Margin'
    assert '4.00% per annum' in saved['definitions'][0]['evidence'][0]['text']


def test_e2_matching_and_1hop_cross_ref_and_e3_lookup(tmp_path):
    topic_map, chunks = _make_artifacts_with_definitions(tmp_path)

    class SingleBatchE1:
        def complete(self, system, evidence, **kwargs):
            good = {'definitions': [
                {'term': 'Applicable Margin', 'aliases': ['Margin'],
                 'evidence_item_ids': ['#/texts/0'], 'context_item_ids': [],
                 'cross_references': ['Consolidated Leverage Ratio']},
                {'term': 'Consolidated Leverage Ratio', 'aliases': [],
                 'evidence_item_ids': ['#/texts/1'], 'context_item_ids': [],
                 'cross_references': ['Consolidated EBITDA']},
                {'term': 'Consolidated EBITDA', 'aliases': [],
                 'evidence_item_ids': ['#/texts/2'], 'context_item_ids': [],
                 'cross_references': []},
                {'term': 'Day', 'aliases': [],
                 'evidence_item_ids': ['#/texts/3'], 'context_item_ids': [],
                 'cross_references': []},
            ]}
            return LlmResponse(json.dumps(good), kwargs['model'], kwargs['api_style'], {}, 0.1, {'kind': 'unknown'})

    artifact = build_definitions_index(topic_map, chunks, client=SingleBatchE1(), trace_root=tmp_path / 'runs')
    index = json.loads(artifact.definitions_json_path.read_text())

    # Clause mentions "Applicable Margin" and lowercase "day" (should NOT match capitalized "Day"!)
    clause_packet = {
        'topics': {
            'interest_and_fees': [{
                'evidence': [{'item_id': '#/texts/4', 'text': 'Interest is SOFR plus Applicable Margin per day.'}],
                'context': [],
            }]
        }
    }
    e2 = select_relevant_definitions(index, clause_packet, max_hops=1, trace_root=tmp_path / 'runs')
    # Direct match: Applicable Margin; 1-hop cross-ref: Consolidated Leverage Ratio;
    # 2-hop Consolidated EBITDA is NOT in E2; lowercase "day" does NOT match "Day".
    assert e2['matched_terms']['direct'] == ['Applicable Margin']
    assert e2['matched_terms']['cross_referenced'] == ['Consolidated Leverage Ratio']
    assert 'Consolidated EBITDA' in e2['available_defined_terms']

    # E3 lookup for 2-hop Consolidated EBITDA, already-provided Margin, and nonexistent term
    e3 = lookup_definitions(
        index,
        ['Consolidated EBITDA', 'Margin', 'Nonexistent Term'],
        already_provided={'applicable margin', 'consolidated leverage ratio'},
        trace_root=tmp_path / 'runs',
    )
    assert [d['term'] for d in e3['found']] == ['Consolidated EBITDA']
    assert e3['not_found'] == ['Nonexistent Term']
    assert e3['already_provided_terms'] == ['Margin']


def test_stage_d_uses_e2_and_bounded_e3_lookup_and_cites_definitions(tmp_path):
    topic_map, chunks = _make_artifacts_with_definitions(tmp_path)
    calls = []

    class EndToEndClient:
        def complete(self, system, payload, **kwargs):
            calls.append((kwargs.get('schema_name'), payload))
            sname = kwargs.get('schema_name')
            if sname == 'e1_defined_terms':
                return LlmResponse(json.dumps({'definitions': [
                    {'term': 'Applicable Margin', 'aliases': [],
                     'evidence_item_ids': ['#/texts/0'], 'context_item_ids': [],
                     'cross_references': ['Consolidated Leverage Ratio']},
                    {'term': 'Consolidated Leverage Ratio', 'aliases': [],
                     'evidence_item_ids': ['#/texts/1'], 'context_item_ids': [],
                     'cross_references': ['Consolidated EBITDA']},
                    {'term': 'Consolidated EBITDA', 'aliases': [],
                     'evidence_item_ids': ['#/texts/2'], 'context_item_ids': [],
                     'cross_references': []},
                ]}), kwargs['model'], kwargs['api_style'], {}, 0.1, {'kind': 'unknown'})

            if sname == 'stage_d_credit_terms_lookup' and len([c for c in calls if c[0] == sname]) == 1:
                # Request Consolidated EBITDA + a missing term via E3
                return LlmResponse(json.dumps({
                    'parties': [], 'relationships': [], 'facilities': [], 'interest': [], 'issues': [],
                    'need_definitions': ['Consolidated EBITDA', 'Missing Term'],
                }), kwargs['model'], 'chat_completions', {}, 0.1, {'kind': 'unknown'})

            # Final extraction citing both substantive clause (#/texts/4) and E2/E3 definitions (#/texts/0, #/texts/2)
            assert any(d['term'] == 'Consolidated EBITDA' for d in payload.get('relevant_definitions', []))
            assert 'Missing Term' in payload.get('definitions_not_found', [])
            final = {
                'parties': [
                    {'party_id': 'p1', 'name': 'Borrower Ltd', 'roles': ['borrower'],
                     'status': 'supported', 'evidence_item_ids': ['#/texts/4']},
                    {'party_id': 'p2', 'name': 'Lender Ltd', 'roles': ['lender'],
                     'status': 'supported', 'evidence_item_ids': ['#/texts/4']},
                ],
                'relationships': [],
                'facilities': [{
                    'facility_id': 'f1', 'type': 'term_loan', 'currency': 'USD',
                    'amount': {'value': 10_000_000, 'kind': 'commitment', 'status': 'supported',
                               'evidence_item_ids': ['#/texts/4']},
                    'lender_commitments': [{'lender_party_id': 'p2', 'amount': 10_000_000,
                                            'status': 'supported', 'evidence_item_ids': ['#/texts/4']}],
                    'evidence_item_ids': ['#/texts/4'],
                }],
                'interest': [{
                    'facility_id': 'f1', 'term_kind': 'interest', 'rate_period': 'per_annum',
                    'rate_type': 'floating', 'benchmark': 'SOFR', 'margin_rate': 0.04,
                    'benchmark_floor_rate': None, 'formula': 'SOFR + Applicable Margin',
                    'total_rate': {'value': None, 'status': 'missing_inputs',
                                   'missing_inputs': ['SOFR']},
                    'payment_frequency': None, 'day_count': None,
                    'conditions': 'Subject to Consolidated Leverage Ratio / Consolidated EBITDA',
                    'evidence_item_ids': ['#/texts/4', '#/texts/0', '#/texts/2'],
                }],
                'issues': ['Missing Term is not defined in this agreement.'],
            }
            if sname == 'stage_d_credit_terms_lookup':
                final['need_definitions'] = []
            return LlmResponse(json.dumps(final), kwargs['model'], 'chat_completions', {}, 0.1, {'kind': 'unknown'})

    result = extract_credit_terms(
        topic_map, chunks, client=EndToEndClient(),
        output_root=tmp_path / 'stage_d', debug=True, run_id='e-d-e2e', trace_root=tmp_path / 'runs',
    )
    assert result['status'] == 'completed'
    # Both E2 definition (#/texts/0) and E3 looked-up definition (#/texts/2) resolved in source_evidence!
    assert '#/texts/0' in result['source_evidence']
    assert '#/texts/2' in result['source_evidence']
    assert '4.00% per annum' in result['source_evidence']['#/texts/0']['text']
    assert 'net income' in result['source_evidence']['#/texts/2']['text']
    manifest = json.loads(next((tmp_path / 'stage_d').rglob('manifest.json')).read_text())
    assert manifest['definitions_used']['looked_up_terms'] == ['Consolidated EBITDA']
    assert manifest['definitions_used']['not_found_terms'] == ['Missing Term']
    events = [json.loads(line) for line in (tmp_path / 'runs/e-d-e2e/events.jsonl').read_text().splitlines()]
    assert {'S3.1', 'S3.2', 'S3.3', 'S3.4', 'S4.1', 'S4.2', 'S4.3', 'S4.4'} <= {e.get('stage') for e in events}


def test_s3_wire_compaction_prompt_hygiene_and_batch_packing():
    from credit_agreement_extractor.definitions import (
        PROMPT_VERSION,
        SYSTEM_PROMPT,
        WIRE_FORMAT,
        compact_and_batch_definition_groups,
    )

    assert PROMPT_VERSION == 'e1-definitions-index-v2'
    assert WIRE_FORMAT == 's3.1-compact-v1'
    assert 'allowed_item_ids' not in SYSTEM_PROMPT
    assert 'passages' in SYSTEM_PROMPT and 'items' in SYSTEM_PROMPT
    for line in SYSTEM_PROMPT.splitlines():
        if not line:
            continue
        assert line.startswith('- ') or line.startswith('Identify ') or line.endswith(':'), line

    shared_leadin = {
        'item_id': '#/texts/1',
        'text': 'Section 1.01 Defined Terms.',
        'pages': [10],
        'heading_path': [{'item_id': '#/texts/0', 'depth': 1, 'text': 'ARTICLE I DEFINITIONS'}],
        'container_path': ['#/body'],
    }
    table_item = {
        'item_id': '#/tables/0',
        'text': '',
        'pages': [11],
        'heading_path': [{'item_id': '#/texts/0', 'depth': 1, 'text': 'ARTICLE I DEFINITIONS'}],
        'container_path': ['#/body'],
        'table_data': {
            'grid': [
                [{'text': 'Level', 'bbox': [0, 0, 10, 10]}, {'text': 'Margin', 'bbox': [10, 0, 20, 10]}],
                [{'text': 'I', 'bbox': [0, 10, 10, 20]}, {'text': '2.00%', 'bbox': [10, 10, 20, 20]}],
            ],
        },
    }
    groups = [
        {
            'group_id': 'passage-' + 'a' * 64,
            'source_chunk_ids': ['chunk-000010'],
            'evidence_pages': [11],
            'context_pages': [10],
            'evidence_item_ids': ['#/tables/0'],
            'context_item_ids': ['#/texts/1'],
            'evidence': [table_item],
            'context': [shared_leadin],
        },
        {
            'group_id': 'passage-' + 'b' * 64,
            'source_chunk_ids': ['chunk-000010'],
            'evidence_pages': [11],
            'context_pages': [10],
            'evidence_item_ids': ['#/texts/2'],
            'context_item_ids': ['#/texts/1'],
            'evidence': [{
                'item_id': '#/texts/2',
                'text': '"Borrower" means Acme Corp.',
                'pages': [11],
                'heading_path': [{'item_id': '#/texts/0', 'depth': 1, 'text': 'ARTICLE I DEFINITIONS'}],
                'container_path': ['#/body'],
            }],
            'context': [shared_leadin],
        },
    ]
    # Packs both groups into one compact batch despite raw table_data bloat
    batches = compact_and_batch_definition_groups(groups, max_characters=1200)
    assert len(batches) == 1
    b0 = batches[0]
    serialized = json.dumps(b0)
    for banned in ('table_data', 'bbox', 'container_path', 'group_id', 'source_chunk_ids', 'evidence_pages'):
        assert banned not in serialized
    # Shared lead-in appears once in items map; table text rendered cleanly
    assert list(b0['items'].keys()) == ['#/tables/0', '#/texts/1', '#/texts/2']
    assert b0['items']['#/tables/0']['text'] == 'Level | Margin\nI | 2.00%'
    assert b0['items']['#/tables/0']['headings'] == ['ARTICLE I DEFINITIONS']
    assert b0['passages'] == [
        {'evidence_item_ids': ['#/tables/0'], 'context_item_ids': ['#/texts/1']},
        {'evidence_item_ids': ['#/texts/2'], 'context_item_ids': ['#/texts/1']},
    ]
    # Oversized single group is never truncated
    oversized = compact_and_batch_definition_groups(groups[:1], max_characters=10)
    assert len(oversized) == 1 and '#/tables/0' in oversized[0]['items']


def test_s3_end_to_end_sends_compact_wire_and_preserves_full_b5_items(tmp_path):
    topic_map, chunks = _make_artifacts_with_definitions(tmp_path)
    seen = []

    class CaptureE1:
        def complete(self, system, evidence, **kwargs):
            seen.append((system, evidence, kwargs))
            return LlmResponse(
                json.dumps({'definitions': [
                    {'term': 'Applicable Margin', 'aliases': [],
                     'evidence_item_ids': ['#/texts/0'], 'context_item_ids': [],
                     'cross_references': []},
                ]}),
                kwargs['model'], kwargs['api_style'], {}, 0.01, {'kind': 'unknown'},
            )

    artifact = build_definitions_index(
        topic_map, chunks, client=CaptureE1(), trace_root=tmp_path / 'runs',
    )
    assert len(seen) == 1
    _, wire_ev, wire_kw = seen[0]
    assert set(wire_ev) == {'passages', 'items'}
    assert 'allowed_item_ids' not in wire_ev
    assert 'definition_passages' not in wire_ev
    assert 'output_schema' not in wire_ev
    assert wire_kw['json_schema'] is not None
    saved = json.loads(artifact.definitions_json_path.read_text())
    assert saved['profile']['wire_format'] == 's3.1-compact-v1'
    assert saved['definitions'][0]['evidence'][0]['container_path'] == []


def test_s3_adaptive_timeout_splits_multi_group_batch_and_resumes_partial_split(tmp_path):
    from credit_agreement_extractor.llm import LlmError

    topic_map, chunks = _make_artifacts_with_definitions(tmp_path)
    calls = []

    class SplitOnParentClient:
        def __init__(self, fail_s2: bool = False):
            self.fail_s2 = fail_s2

        def complete(self, system, evidence, **kwargs):
            n_passages = len(evidence['passages'])
            item_ids = sorted(evidence['items'])
            calls.append((n_passages, item_ids, kwargs['reasoning_effort']))
            if n_passages == 4:
                raise LlmError('OpenRouter connection failure', retryable=True)
            if self.fail_s2 and '#/texts/2' in item_ids:
                raise LlmError('OpenRouter HTTP 402', retryable=False, status=402)
            defs = [
                {'term': f'Term-{iid.split("/")[-1]}', 'aliases': [],
                 'evidence_item_ids': [iid], 'context_item_ids': [], 'cross_references': []}
                for iid in item_ids
            ]
            return LlmResponse(
                json.dumps({'definitions': defs}),
                kwargs['model'], kwargs['api_style'], {}, 0.05, {'kind': 'unknown'},
            )

    # First run: parent 4-passage batch times out -> splits into 2+2; -s1 succeeds and checkpoints,
    # -s2 fails with non-retryable HTTP 402 (stops cleanly without losing -s1 checkpoint).
    with pytest.raises(LlmError, match='402'):
        build_definitions_index(
            topic_map, chunks, client=SplitOnParentClient(fail_s2=True),
            run_id='split-partial', trace_root=tmp_path / 'runs',
        )
    assert [c[0] for c in calls] == [4, 2, 2]
    events = [json.loads(line) for line in (tmp_path / 'runs/split-partial/events.jsonl').read_text().splitlines()]
    split_events = [e for e in events if e.get('event') == 'batch_split']
    assert len(split_events) == 1
    assert split_events[0]['child_batch_ids'] == ['e1-batch-000001-s1', 'e1-batch-000001-s2']

    # Second run: detects existing -s1 checkpoint, reuses -s1 with 0 LLM calls, runs ONLY -s2!
    calls.clear()
    artifact = build_definitions_index(
        topic_map, chunks, client=SplitOnParentClient(fail_s2=False),
        run_id='split-resume', trace_root=tmp_path / 'runs',
    )
    assert len(calls) == 1
    assert calls[0][0] == 2 and calls[0][1] == ['#/texts/2', '#/texts/3']
    assert artifact.definition_count == 4

    # Third run: parent merged checkpoint now exists -> 0 LLM calls!
    calls.clear()
    reused = build_definitions_index(
        topic_map, chunks, client=SplitOnParentClient(fail_s2=False),
        trace_root=tmp_path / 'runs',
    )
    assert reused.cached is True and len(calls) == 0


def test_s3_single_group_timeout_steps_down_reasoning_effort_and_respects_messages(tmp_path):
    from credit_agreement_extractor.llm import LlmError

    topic_map, chunks = _make_artifacts_with_definitions(tmp_path)
    # Trim map to 1 single contract_definitions group so it cannot split further
    tmap_data = json.loads(topic_map.topic_map_json_path.read_text())
    tmap_data['topics']['contract_definitions'] = tmap_data['topics']['contract_definitions'][:1]
    topic_map.topic_map_json_path.write_text(json.dumps(tmap_data))

    efforts = []

    class StepDownClient:
        def complete(self, system, evidence, **kwargs):
            efforts.append(kwargs['reasoning_effort'])
            if len(efforts) == 1:
                raise LlmError('OpenRouter chat response incomplete', retryable=True)
            return LlmResponse(
                json.dumps({'definitions': [
                    {'term': 'Applicable Margin', 'aliases': [],
                     'evidence_item_ids': ['#/texts/0'], 'context_item_ids': [], 'cross_references': []},
                ]}),
                kwargs['model'], kwargs['api_style'], {}, 0.05, {'kind': 'unknown'},
            )

    art = build_definitions_index(
        topic_map, chunks, client=StepDownClient(),
        reasoning_effort='medium', run_id='stepdown-chat', trace_root=tmp_path / 'runs',
    )
    assert efforts == ['medium', 'low']
    assert art.definition_count == 1
    events = [json.loads(line) for line in (tmp_path / 'runs/stepdown-chat/events.jsonl').read_text().splitlines()]
    assert any(e.get('event') == 'batch_effort_stepdown' and e['to_effort'] == 'low' for e in events)

    # Messages style steps down directly from high -> none (never unsupported medium/low)
    efforts.clear()
    art_msg = build_definitions_index(
        topic_map, chunks, client=StepDownClient(),
        model='qwen3.8-flash', reasoning_effort='high', api_style='messages',
        force=True, trace_root=tmp_path / 'runs',
    )
    assert efforts == ['high', 'none']
    assert art_msg.definition_count == 1

    # Non-retryable error (401) stops immediately without step-down or split
    non_retry_calls = 0

    class AuthFailClient:
        def complete(self, *a, **k):
            nonlocal non_retry_calls
            non_retry_calls += 1
            raise LlmError('OpenRouter HTTP 401', retryable=False, status=401)

    with pytest.raises(LlmError, match='401'):
        build_definitions_index(
            topic_map, chunks, client=AuthFailClient(), force=True, trace_root=tmp_path / 'runs',
        )
    assert non_retry_calls == 1
