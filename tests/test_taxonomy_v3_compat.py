"""Regression tests for flat 9-topic credit-topics-v3 and full v1/v2 backward compatibility."""
from __future__ import annotations

import json

import pytest

from credit_agreement_extractor import retrieval
from credit_agreement_extractor.annotation import AnnotationStore
from credit_agreement_extractor.chunking import ChunkArtifact
from credit_agreement_extractor.evidence import retrieve_evidence
from credit_agreement_extractor.llm import LlmResponse
from credit_agreement_extractor.orchestrator import SPECIALIST_TOPICS, extract_credit_terms
from credit_agreement_extractor.topic_map import TopicMapArtifact, build_topic_map_document
from credit_agreement_extractor.topic_passages import (
    build_passage_packets,
    packet_hash,
    validate_passage_classifications,
)
from credit_agreement_extractor.topic_taxonomy import (
    LEGACY_SUBTOPIC_PARENTS,
    LEGACY_TAXONOMY_VERSIONS,
    PARENT_TOPICS,
    TAXONOMY_VERSION,
    TOPIC_DEFINITIONS,
    VOCABULARY,
    normalize_legacy_topic,
)
from test_annotation import review_document
from test_topic_passages import source


def test_flat_nine_topic_v3_vocabulary_and_definitions():
    assert TAXONOMY_VERSION == 'credit-topics-v3'
    assert len(VOCABULARY) == 9
    assert PARENT_TOPICS == {}
    assert 'interest_and_fees.pik_toggle' not in VOCABULARY
    assert 'repayment_and_prepayment.call_protection' not in VOCABULARY
    assert 'pik' in TOPIC_DEFINITIONS['interest_and_fees'].lower()
    assert 'call-protection' in TOPIC_DEFINITIONS['repayment_and_prepayment'].lower()
    assert 'prepayment premiums' in TOPIC_DEFINITIONS['repayment_and_prepayment'].lower()
    assert normalize_legacy_topic('interest_and_fees.pik_toggle') == 'interest_and_fees'
    assert normalize_legacy_topic('repayment_and_prepayment.call_protection') == 'repayment_and_prepayment'
    assert normalize_legacy_topic('covenants') == 'covenants'
    for topics in SPECIALIST_TOPICS.values():
        assert set(topics) <= set(VOCABULARY)


@pytest.mark.parametrize('deprecated', ['interest_and_fees.pik_toggle', 'repayment_and_prepayment.call_protection'])
def test_new_v3_classification_rejects_deprecated_subtopics(deprecated):
    doc = source()
    packets = build_passage_packets(doc)[1:]
    bad = {'classifications': [{'chunk_id': 'chunk-1', 'topics': [
        {'topic': deprecated, 'groups': [{'evidence_item_ids': ['#/texts/2'], 'context_item_ids': []}]}
    ]}]}
    with pytest.raises(ValueError, match='Unknown or duplicate topic'):
        validate_passage_classifications(bad, doc, packets)


def test_saved_credit_topics_v2_map_works_through_map_retrieval_and_stage_4(tmp_path):
    doc = source()
    packets = build_passage_packets(doc)
    v2_vocab = LEGACY_TAXONOMY_VERSIONS['credit-topics-v2']

    # Simulate a saved credit-topics-v2 classification that tagged both old subtopics.
    v2_answer = {'classifications': [
        {'chunk_id': 'chunk-0', 'topics': [
            {'topic': 'parties_and_roles', 'groups': [{'evidence_item_ids': ['#/texts/0'], 'context_item_ids': []}]},
            {'topic': 'interest_and_fees.pik_toggle', 'groups': [{'evidence_item_ids': ['#/texts/1'], 'context_item_ids': []}]},
        ]},
        {'chunk_id': 'chunk-1', 'topics': [
            {'topic': 'repayment_and_prepayment.call_protection', 'groups': [{'evidence_item_ids': ['#/texts/2'], 'context_item_ids': ['#/texts/1']}]},
        ]},
    ]}
    v2_rows = validate_passage_classifications(v2_answer, doc, packets, taxonomy_version='credit-topics-v2')
    v2_classified = {
        'schema_version': 2,
        'status': 'completed',
        'classification_status': 'final',
        'pipeline_layout': 'stage-b-v2',
        'source_sha256': doc['source_sha256'],
        'taxonomy_version': 'credit-topics-v2',
        'taxonomy': list(v2_vocab),
        'classifications': v2_rows,
        'profile': {'schema_version': 2, 'boundary_context_groups': 1, 'packets_sha256': packet_hash(packets)},
    }

    # S2.3 rebuilds/validates saved v2 classifications cleanly.
    v2_map = build_topic_map_document(doc, v2_classified)
    assert v2_map['taxonomy_version'] == 'credit-topics-v2'
    # Both old subtopic passages were propagated onto their parent topics in v2.
    assert len(v2_map['topics']['interest_and_fees']) == 1
    assert len(v2_map['topics']['repayment_and_prepayment']) == 1

    # S2.4/S2.5 retrieval accepts saved v2 map using flat v3 topic names with zero lost passages.
    selected = retrieval.select_topic_groups(doc, v2_map, topics=['interest_and_fees', 'repayment_and_prepayment'])
    assert selected['taxonomy_version'] == 'credit-topics-v2'
    assert len(selected['topics']['interest_and_fees']) == 1
    assert len(selected['topics']['repayment_and_prepayment']) == 1

    chunks_path = tmp_path / 'document.chunks.json'
    map_path = tmp_path / 'document.topic-passage-map.json'
    chunks_path.write_text(json.dumps(doc))
    map_path.write_text(json.dumps(v2_map))
    chunks_art = ChunkArtifact(doc['source_sha256'], tmp_path, chunks_path, 2, 'test', False)
    map_art = TopicMapArtifact(doc['source_sha256'], map_path)

    evidence = retrieve_evidence(map_art, chunks_art, topics=['interest_and_fees', 'repayment_and_prepayment'], trace_root=tmp_path / 'runs')
    assert evidence.evidence_json_path.is_file()

    # Stage 4 orchestrator consumes saved v2 map directly with flat v3 specialist topics.
    class MinimalClient:
        def complete(self, system, request, **kwargs):
            sname = kwargs.get('schema_name', '')
            if 'credit_terms' in sname:
                payload = {'parties': [], 'relationships': [], 'facilities': [], 'interest': [], 'issues': []}
            elif 'maturity_repayment' in sname:
                payload = {'maturity_terms': [], 'repayment_terms': [], 'call_protection': [], 'issues': []}
            elif 'covenants' in sname:
                payload = {'covenants': [], 'issues': []}
            else:
                payload = {'guarantees_and_security': [], 'defaults_and_remedies': [], 'issues': []}
            return LlmResponse(json.dumps(payload), kwargs['model'], 'chat_completions', {}, 0.0, {'kind': 'unknown'})

    result = extract_credit_terms(
        map_art, chunks_art, client=MinimalClient(), use_definitions=False,
        output_root=tmp_path / 'stage_d', trace_root=tmp_path / 'runs',
    )
    assert result['status'] == 'completed'


def test_annotation_store_loads_v2_subtopics_readonly_without_mutating_disk(tmp_path):
    doc = review_document()
    store = AnnotationStore(tmp_path)
    path = store._path(doc)
    v2_vocab = list(LEGACY_TAXONOMY_VERSIONS['credit-topics-v2'])
    legacy_v2 = {
        'schema_version': 1,
        'purpose': 'human_evaluation_only',
        'taxonomy_version': 'credit-topics-v2',
        'document_id': doc['document_id'],
        'source_sha256': doc['source_sha256'],
        'catalog_sha256': doc['catalog_sha256'],
        'annotations': {
            '#/texts/0': {
                'reviewed': True,
                'topics': ['interest_and_fees.pik_toggle', 'repayment_and_prepayment.call_protection'],
                'reviewed_topics': v2_vocab,
                'notes': 'Keep this note',
                'revision': 3,
                'updated_at': '2026-10-05T00:00:00Z',
            },
            '#/texts/1': {
                'reviewed': True,
                'topics': ['interest_and_fees', 'interest_and_fees.pik_toggle'],
                'reviewed_topics': v2_vocab,
                'notes': '',
                'revision': 2,
                'updated_at': '2026-10-05T00:00:00Z',
            },
        },
    }
    path.write_text(json.dumps(legacy_v2))
    before = path.read_bytes()

    loaded = store.load(doc)
    assert path.read_bytes() == before  # strictly read-only on disk
    assert loaded['taxonomy_version'] == 'credit-topics-v3'
    assert loaded['annotations']['#/texts/0']['topics'] == ['interest_and_fees', 'repayment_and_prepayment']
    assert loaded['annotations']['#/texts/0']['notes'] == 'Keep this note'
    assert loaded['annotations']['#/texts/0']['revision'] == 3
    assert loaded['annotations']['#/texts/0']['reviewed_topics'] == list(VOCABULARY)
    assert loaded['annotations']['#/texts/1']['topics'] == ['interest_and_fees']
