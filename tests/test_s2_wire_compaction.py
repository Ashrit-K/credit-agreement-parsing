"""Unit tests for S2.2 lossless wire compaction, prompt cleanup, and batch packing."""
from __future__ import annotations

import copy
import json

from chunk_fixtures import document
from credit_agreement_extractor.chunking import ChunkArtifact
from credit_agreement_extractor.topic_map import build_topic_map, build_topic_map_document
from credit_agreement_extractor.topic_passages import (
    build_passage_packets,
    compact_passage_packet,
    packet_hash,
)
from credit_agreement_extractor.topic_reflection import (
    PROMPT_VERSION,
    SYSTEM_PROMPT,
    WIRE_FORMAT,
    batch_chunks,
    build_classification_system_prompt,
    reflect_topics,
)
from credit_agreement_extractor.topic_taxonomy import TOPIC_DEFINITIONS
from test_topic_reflection import FakeClient


def _rich_document(num_chunks: int = 12, items_per_chunk: int = 8) -> dict:
    h1 = {'item_id': '#/texts/0', 'depth': 1, 'text': 'ARTICLE VI NEGATIVE COVENANTS'}
    h2a = {'item_id': '#/texts/1', 'depth': 2, 'text': 'SECTION 6.01. Indebtedness'}
    h2b = {'item_id': '#/texts/2', 'depth': 2, 'text': 'SECTION 6.02. Liens'}
    heading_chunk_items = [
        {
            'item_id': h['item_id'],
            'item_type': 'section_header',
            'text': h['text'],
            'original_text': h['text'],
            'pages': [1],
            'parent_id': '#/body',
            'container_path': ['#/body'],
            'heading_path': [],
        }
        for h in (h1, h2a, h2b)
    ]
    chunks = [{
        'chunk_id': 'chunk-000000',
        'pages': [1],
        'item_ids': ['#/texts/0', '#/texts/1', '#/texts/2'],
        'items': heading_chunk_items,
        'content': '\n'.join(h['text'] for h in (h1, h2a, h2b)),
    }]
    reading_order = ['#/texts/0', '#/texts/1', '#/texts/2']
    next_id = 3
    for c_idx in range(num_chunks):
        chunk_items = []
        chunk_item_ids = []
        for i_idx in range(items_per_chunk):
            item_id = f'#/texts/{next_id}'
            next_id += 1
            text = (
                f'Paragraph {c_idx}-{i_idx}: The Borrower will not permit any Material Subsidiary '
                f'to create, incur, assume, or permit to exist any Lien on any property or asset '
                f'now owned or hereafter acquired by it, except Permitted Encumbrances.'
            )
            heading_path = [h1, h2a] if i_idx < items_per_chunk // 2 else [h1, h2b]
            item_type = 'list_item' if i_idx == 2 else 'text'
            chunk_items.append({
                'item_id': item_id,
                'item_type': item_type,
                'text': text,
                'original_text': text,
                'pages': [c_idx + 1],
                'parent_id': '#/body',
                'container_path': ['#/body', '#/groups/1'],
                'heading_path': copy.deepcopy(heading_path),
            })
            chunk_item_ids.append(item_id)
            reading_order.append(item_id)
        chunks.append({
            'chunk_id': f'chunk-{c_idx + 1:06d}',
            'pages': [c_idx + 1],
            'item_ids': chunk_item_ids,
            'items': chunk_items,
            'content': '\n'.join(i['text'] for i in chunk_items),
        })
    return {
        'schema_version': 1,
        'status': 'completed',
        'source_sha256': 'b' * 64,
        'source_reading_order': reading_order,
        'chunks': chunks,
    }


def test_compact_passage_packet_drops_bloat_and_preserves_scope_and_heading_transitions():
    doc = _rich_document(num_chunks=2, items_per_chunk=4)
    packets = build_passage_packets(doc, boundary_context_groups=1)
    before = copy.deepcopy(packets)

    compact = compact_passage_packet(packets[1])
    assert packets == before  # pure / no mutation

    assert compact['chunk_id'] == 'chunk-000001'
    assert compact['core_item_ids'] == packets[1]['core_item_ids']
    assert compact['allowed_item_ids'] == packets[1]['allowed_item_ids']
    assert [h['item_id'] for h in compact['heading_path']] == ['#/texts/0', '#/texts/1', '#/texts/2']

    for item in compact['items'] + compact['neighbor_items']:
        assert 'original_text' not in item
        assert 'parent_id' not in item
        assert 'container_path' not in item
        assert 'pages' not in item
        assert 'heading_path' not in item
        assert item['text']

    # Default item_type='text' omitted; non-text item_type='list_item' preserved.
    assert 'item_type' not in compact['items'][0]
    assert compact['items'][2]['item_type'] == 'list_item'

    # Heading IDs emitted ONLY on first item and when section changes (items[2]).
    assert compact['items'][0]['heading_ids'] == ['#/texts/0', '#/texts/1']
    assert 'heading_ids' not in compact['items'][1]
    assert compact['items'][2]['heading_ids'] == ['#/texts/0', '#/texts/2']
    assert 'heading_ids' not in compact['items'][3]


def test_compact_passage_packet_omits_empty_heading_path_and_preserves_table_content():
    doc = document('')
    doc['chunks'][0]['items'][0]['item_id'] = '#/tables/0'
    doc['chunks'][0]['items'][0]['item_type'] = 'table'
    doc['chunks'][0]['item_ids'] = ['#/tables/0']
    doc['source_reading_order'] = ['#/tables/0']
    doc['chunks'][0]['content'] = 'Level | Margin\nI | 1.50%'
    packets = build_passage_packets(doc, boundary_context_groups=0)
    compact = compact_passage_packet(packets[0])
    assert 'heading_path' not in compact
    assert compact['content'] == 'Level | Margin\nI | 1.50%'
    assert compact['items'][0]['item_type'] == 'table'
    assert compact['neighbor_items'] == []


def test_system_prompt_is_clean_deduplicated_and_embeds_topic_definitions():
    # No hard 80-col mid-sentence wraps: every non-empty line starts cleanly.
    for line in SYSTEM_PROMPT.splitlines():
        if not line:
            continue
        assert line.startswith(('- ', 'Identify ', 'Classification rules:',
                                'Passage selection and citation rules:', 'Output format:'))

    # Specific topic boundary rules live once in TOPIC_DEFINITIONS, not duplicated in SYSTEM_PROMPT.
    assert 'prepayment premium' not in SYSTEM_PROMPT.lower()
    assert 'missed-interest-payment' not in SYSTEM_PROMPT.lower()

    full_system = build_classification_system_prompt(TOPIC_DEFINITIONS)
    assert full_system.startswith(SYSTEM_PROMPT)
    assert 'Approved topics and definitions:' in full_system
    for topic_id, meaning in TOPIC_DEFINITIONS.items():
        assert f'- {topic_id}: {meaning}' in full_system
    assert 'prepayment premiums' in full_system.lower()
    assert 'missed-interest-payment' in full_system.lower()


def test_compacted_wire_packing_reduces_batches_and_total_wire_size():
    doc = _rich_document(num_chunks=12, items_per_chunk=8)
    canonical_packets = build_passage_packets(doc, boundary_context_groups=1)
    wire_packets = [compact_passage_packet(p) for p in canonical_packets]

    old_batches = batch_chunks(canonical_packets, max_chunks=5, max_characters=24000)
    new_batches = batch_chunks(wire_packets, max_chunks=5, max_characters=24000)

    old_chars = sum(
        len(json.dumps({'taxonomy': list(TOPIC_DEFINITIONS), 'topic_definitions': TOPIC_DEFINITIONS, 'chunks': b},
                       ensure_ascii=False))
        for b in old_batches
    )
    new_chars = sum(
        len(json.dumps({'chunks': b}, ensure_ascii=False))
        for b in new_batches
    )
    assert len(new_batches) < len(old_batches)
    assert new_chars < old_chars * 0.55


def test_compact_reflect_topics_and_legacy_classifications_both_pass_topic_map(tmp_path):
    doc = _rich_document(num_chunks=3, items_per_chunk=4)
    chunks_path = tmp_path / 'document.chunks.json'
    chunks_path.write_text(json.dumps(doc))
    chunks = ChunkArtifact(doc['source_sha256'], tmp_path, chunks_path, 3, 'test', False)

    client = FakeClient()
    classified = reflect_topics(chunks, client=client, debug=True, run_id='compact-s2', trace_root=tmp_path / 'runs')
    saved = json.loads(classified.classifications_json_path.read_text())
    assert saved['profile']['prompt_version'] == PROMPT_VERSION
    assert saved['profile']['wire_format'] == WIRE_FORMAT
    assert saved['profile']['wire_packets_sha256']
    assert saved['profile']['packets_sha256'] == packet_hash(build_passage_packets(doc))

    # Evidence sent to LLM has pure document chunks only (no taxonomy/topic_definitions/original_text).
    sent_evidence = client.calls[0][0]
    assert set(sent_evidence) == {'chunks'}
    assert 'original_text' not in sent_evidence['chunks'][0]['items'][0]

    # S2.3 build_topic_map accepts new compact classification output seamlessly.
    topic_map = build_topic_map(chunks, classified, debug=True, run_id='compact-s2', trace_root=tmp_path / 'runs')
    assert topic_map.topic_map_json_path.is_file()

    # Legacy non-compact saved classification (without wire_format/wire_packets_sha256) also stays valid.
    legacy = copy.deepcopy(saved)
    legacy['profile'].pop('wire_format')
    legacy['profile'].pop('wire_packets_sha256')
    mapped_legacy = build_topic_map_document(doc, legacy)
    assert mapped_legacy['status'] == 'completed'
