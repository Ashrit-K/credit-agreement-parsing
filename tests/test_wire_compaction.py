"""Unit tests for lossless Stage D LLM wire-payload compaction."""
from __future__ import annotations

import json
import hashlib
from credit_agreement_extractor import ConversionArtifact, extract_credit_terms
from credit_agreement_extractor.chunking import ChunkArtifact
from credit_agreement_extractor.extraction_specialist import _compact_evidence_for_llm
from credit_agreement_extractor.llm import LlmResponse
from credit_agreement_extractor.retrieval import document_hash
from credit_agreement_extractor.topic_map import TopicMapArtifact
from credit_agreement_extractor.topic_passages import (
    build_passage_packets,
    validate_passage_classifications,
)
from credit_agreement_extractor.topic_taxonomy import TAXONOMY_VERSION, VOCABULARY


def _sample_packet_and_defs() -> tuple[dict, list[dict]]:
    table_item = {
        'item_id': '#/tables/0',
        'text': 'Tier | Margin\nI | 1.50%\nII | 1.75%',
        'pages': [12],
        'heading_path': [
            {'item_id': '#/texts/0', 'depth': 1, 'text': 'ARTICLE I'},
            {'item_id': '#/texts/1', 'depth': 2, 'text': 'Definitions'},
        ],
        'container_path': ['#/body', '#/groups/2'],
        'table_data': {
            'num_rows': 3,
            'num_cols': 2,
            'grid': [
                [{'text': 'Tier', 'bbox': [0, 0, 10, 10]}, {'text': 'Margin', 'bbox': [10, 0, 20, 10]}],
                [{'text': 'I', 'bbox': [0, 10, 10, 20]}, {'text': '1.50%', 'bbox': [10, 10, 20, 20]}],
                [{'text': 'II', 'bbox': [0, 20, 10, 30]}, {'text': '1.75%', 'bbox': [10, 20, 20, 30]}],
            ],
        },
    }
    shared_text = {
        'item_id': '#/texts/10',
        'text': 'Borrower means Example Corp.',
        'pages': [1],
        'heading_path': [{'item_id': '#/texts/0', 'depth': 1, 'text': 'ARTICLE I'}],
        'container_path': ['#/body'],
    }
    def_only_text = {
        'item_id': '#/texts/20',
        'text': '"Applicable Margin" means the rate set forth in the pricing grid.',
        'pages': [3],
        'heading_path': [{'item_id': '#/texts/0', 'depth': 1, 'text': 'ARTICLE I'}],
        'container_path': ['#/body'],
    }
    packet = {
        'schema_version': 1,
        'source_sha256': 'a' * 64,
        'requested_topics': ['parties_and_roles', 'interest_and_fees'],
        'topics': {
            'parties_and_roles': [
                {
                    'group_id': 'g-1',
                    'evidence_item_ids': ['#/texts/10', '#/tables/0'],
                    'context_item_ids': [],
                    'evidence': [shared_text, table_item],
                    'context': [],
                }
            ],
            'interest_and_fees': [
                {
                    'group_id': 'g-2',
                    'evidence_item_ids': ['#/tables/0'],
                    'context_item_ids': ['#/texts/10'],
                    'evidence': [table_item],
                    'context': [shared_text],
                }
            ],
        },
    }
    definitions = [
        {
            'term': 'Applicable Margin',
            'normalized_term': 'applicable margin',
            'aliases': ['Margin'],
            'normalized_aliases': ['margin'],
            'evidence_item_ids': ['#/texts/20', '#/tables/0'],
            'context_item_ids': ['#/texts/10'],
            'cross_references': ['Pricing Grid'],
            'evidence': [def_only_text, table_item],
            'context': [shared_text],
        }
    ]
    return packet, definitions


def test_compact_evidence_strips_table_data_dedups_items_and_compacts_headings():
    packet, defs = _sample_packet_and_defs()
    compact_ev, compact_defs = _compact_evidence_for_llm(packet, defs)

    serialized = json.dumps({'evidence': compact_ev, 'relevant_definitions': compact_defs})
    assert 'table_data' not in serialized
    assert 'container_path' not in serialized
    assert 'bbox' not in serialized
    assert 'source_sha256' not in compact_ev
    assert 'requested_topics' not in compact_ev

    # All unique item_ids appear once in canonical evidence.items
    assert list(compact_ev['items'].keys()) == ['#/texts/10', '#/tables/0', '#/texts/20']
    assert compact_ev['items']['#/tables/0']['text'] == 'Tier | Margin\nI | 1.50%\nII | 1.75%'
    assert compact_ev['items']['#/tables/0']['pages'] == [12]
    assert compact_ev['items']['#/tables/0']['headings'] == ['ARTICLE I', 'Definitions']

    # Groups reference item_ids without group_id hash noise or empty context_item_ids
    g1 = compact_ev['topics']['parties_and_roles'][0]
    assert g1 == {
        'evidence_item_ids': ['#/texts/10', '#/tables/0'],
    }
    g2 = compact_ev['topics']['interest_and_fees'][0]
    assert g2 == {
        'evidence_item_ids': ['#/tables/0'],
        'context_item_ids': ['#/texts/10'],
    }
    # Definitions share the items catalog and preserve term/aliases/ids/cross_references
    assert compact_defs == [{
        'term': 'Applicable Margin',
        'aliases': ['Margin'],
        'evidence_item_ids': ['#/texts/20', '#/tables/0'],
        'context_item_ids': ['#/texts/10'],
        'cross_references': ['Pricing Grid'],
    }]


def test_compact_evidence_renders_table_fallback_when_text_missing():
    packet = {
        'source_sha256': 'b' * 64,
        'topics': {
            'interest_and_fees': [{
                'group_id': 'g-1',
                'evidence_item_ids': ['#/tables/0'],
                'context_item_ids': [],
                'evidence': [{
                    'item_id': '#/tables/0',
                    'text': '',
                    'pages': [5],
                    'heading_path': [],
                    'container_path': ['#/body'],
                    'table_data': {'grid': [[{'text': 'Rate'}, {'text': '2.50%'}]]},
                }],
                'context': [],
            }],
        },
    }
    compact_ev, compact_defs = _compact_evidence_for_llm(packet, None)
    assert compact_defs is None
    assert compact_ev['items']['#/tables/0']['text'] == 'Rate | 2.50%'
    assert 'headings' not in compact_ev['items']['#/tables/0']


def test_end_to_end_stage_d_compacts_wire_but_preserves_b5_and_source_evidence(tmp_path):
    table_id = '#/tables/0'
    heading_id = '#/texts/0'
    items = [
        dict(
            item_id=heading_id,
            item_type='section_header',
            text='Schedules',
            original_text='Schedules',
            pages=[1],
            heading_path=[{'item_id': heading_id, 'depth': 1, 'text': 'Schedules'}],
            container_path=['#/body'],
        ),
        dict(
            item_id=table_id,
            item_type='table',
            text=None,
            original_text=None,
            pages=[1],
            heading_path=[{'item_id': heading_id, 'depth': 1, 'text': 'Schedules'}],
            container_path=['#/body'],
        ),
    ]
    doc = dict(
        schema_version=1,
        status='completed',
        source_sha256='d' * 64,
        source_reading_order=[heading_id, table_id],
        chunks=[dict(chunk_id='chunk-0', item_ids=[heading_id, table_id], items=items, content='Schedules')],
    )
    canonical = {'tables': [{'self_ref': table_id, 'data': {'grid': [[{'text': 'Lender'}, {'text': 'Alpha Bank'}]]}}]}
    canon = tmp_path / 'canonical.json'
    canon.write_text(json.dumps(canonical))
    doc['inputs'] = {'docling_json_sha256': hashlib.sha256(canon.read_bytes()).hexdigest()}

    packets = build_passage_packets(doc, table_texts={table_id: 'Lender | Alpha Bank'}, boundary_context_groups=0)
    rows = validate_passage_classifications(
        {'classifications': [{'chunk_id': 'chunk-0', 'topics': [
            {'topic': 'parties_and_roles', 'groups': [{'evidence_item_ids': [table_id], 'context_item_ids': []}]},
            {'topic': 'facility_and_commitment_terms', 'groups': [{'evidence_item_ids': [table_id], 'context_item_ids': []}]},
        ]}]},
        doc,
        packets,
    )
    topics = {t: [] for t in VOCABULARY}
    for row in rows:
        for t in row['topics']:
            topics[t['topic']].extend(t['groups'])
    mapped = dict(
        schema_version=2,
        status='completed',
        pipeline_layout='stage-b-v2',
        source_sha256=doc['source_sha256'],
        taxonomy_version=TAXONOMY_VERSION,
        chunks_document_sha256=document_hash(doc),
        topics=topics,
    )
    cp, mp = tmp_path / 'chunks.json', tmp_path / 'map.json'
    cp.write_text(json.dumps(doc))
    mp.write_text(json.dumps(mapped))
    chunks = ChunkArtifact(doc['source_sha256'], tmp_path, cp, 1, 'test', False)
    topic_map = TopicMapArtifact(doc['source_sha256'], mp)
    conversion = ConversionArtifact(
        tmp_path / 'source.pdf', doc['source_sha256'], 'pdf', tmp_path,
        tmp_path / 'document.md', canon, None, tmp_path / 'manifest.json', True,
    )

    seen_requests = []

    class CaptureClient:
        def complete(self, system, request, **kwargs):
            seen_requests.append((system, request, kwargs))
            payload = {
                'parties': [{'party_id': 'p1', 'name': 'Alpha Bank', 'roles': ['lender'],
                             'status': 'supported', 'evidence_item_ids': [table_id]}],
                'relationships': [], 'facilities': [], 'interest': [], 'issues': [],
            }
            return LlmResponse(json.dumps(payload), kwargs['model'], 'chat_completions', {}, 0.01, {'kind': 'unknown'})

    result = extract_credit_terms(
        topic_map, chunks, conversion=conversion, client=CaptureClient(),
        specialists=('core_terms',), output_root=tmp_path / 'out', trace_root=tmp_path / 'runs',
    )
    assert len(seen_requests) == 1
    system_prompt, wire_req, wire_kwargs = seen_requests[0]
    assert 'evidence.items' in system_prompt
    assert 'output_schema' not in wire_req
    assert wire_kwargs['json_schema'] is not None
    wire_ev = wire_req['evidence']
    assert 'table_data' not in json.dumps(wire_ev)
    assert 'container_path' not in json.dumps(wire_ev)
    assert 'group_id' not in json.dumps(wire_ev)
    assert 'source_sha256' not in wire_ev
    assert 'requested_topics' not in wire_ev
    assert list(wire_ev['items'].keys()) == [table_id]
    assert 'Alpha Bank' in wire_ev['items'][table_id]['text']
    assert wire_ev['items'][table_id]['headings'] == ['Schedules']

    # D4 source_evidence and persisted B5 document.evidence.json remain uncompacted with table_data
    assert result['source_evidence'][table_id]['table_data']['grid'][0][1]['text'] == 'Alpha Bank'
    b5_files = list(tmp_path.rglob('document.evidence.json'))
    assert b5_files and any('table_data' in p.read_text() for p in b5_files)


def test_available_defined_terms_omitted_on_non_lookup_finalization_turn(tmp_path):
    from credit_agreement_extractor.extraction_specialist import CovenantSpecialist
    from types import SimpleNamespace

    seen = []

    class StubClient:
        def complete(self, system, request, **kwargs):
            seen.append((kwargs.get('schema_name'), request))
            if kwargs.get('schema_name', '').endswith('_lookup'):
                # Return invalid JSON on lookup turn to fall through to finalization loop (allow_lookup=False)
                return SimpleNamespace(
                    text='not json', model=kwargs['model'], api_style='chat_completions',
                    usage={}, cost={}, latency_seconds=0.01,
                )
            return SimpleNamespace(
                text=json.dumps({'covenants': [], 'issues': []}),
                model=kwargs['model'], api_style='chat_completions',
                usage={}, cost={}, latency_seconds=0.01,
            )

    packet = {
        'source_sha256': 'e' * 64,
        'requested_topics': ['covenants'],
        'topics': {
            'covenants': [{
                'group_id': 'g1',
                'evidence_item_ids': ['#/texts/1'],
                'context_item_ids': [],
                'evidence': [{'item_id': '#/texts/1', 'text': 'Borrower shall comply with Leverage Ratio.', 'pages': [1]}],
                'context': [],
            }]
        },
    }
    definitions_index = {
        'definitions': [
            {
                'term': 'Leverage Ratio',
                'normalized_term': 'leverage ratio',
                'aliases': [],
                'normalized_aliases': [],
                'evidence_item_ids': ['#/texts/10'],
                'context_item_ids': [],
                'cross_references': [],
                'evidence': [{'item_id': '#/texts/10', 'text': '"Leverage Ratio" means Debt/EBITDA.', 'pages': [1]}],
                'context': [],
            },
            {
                'term': 'Unmatched Term',
                'normalized_term': 'unmatched term',
                'aliases': [],
                'normalized_aliases': [],
                'evidence_item_ids': ['#/texts/11'],
                'context_item_ids': [],
                'cross_references': [],
                'evidence': [{'item_id': '#/texts/11', 'text': '"Unmatched Term" means X.', 'pages': [1]}],
                'context': [],
            },
        ]
    }
    CovenantSpecialist().run(
        lambda: packet,
        client=StubClient(),
        model='deepseek-v4-pro',
        definitions_index=definitions_index,
        trace_root=tmp_path,
    )
    assert len(seen) == 2
    assert 'available_defined_terms' in seen[0][1]
    assert 'available_defined_terms' not in seen[1][1]
    assert 'output_schema' not in seen[0][1] and 'output_schema' not in seen[1][1]
