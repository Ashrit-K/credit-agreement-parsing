"""Pure B2 passage selection contracts; source content is never rewritten.

The model judges relevance. This module only enforces citation scope, coherent
reference contracts and deterministic provenance. Validation is not an accuracy
score, and cannot prove that the model selected every relevant provision.
"""
from __future__ import annotations

from copy import deepcopy
import hashlib
import json
from pydantic import BaseModel, ConfigDict, Field
from .chunk_validation import _validate_document
from .topic_taxonomy import (
    LEGACY_SUBTOPIC_PARENTS,
    PARENT_TOPICS,
    SUPPORTED_TAXONOMY_VERSIONS,
    TAXONOMY_VERSION,
    VOCABULARY,
)


class PassageGroup(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    evidence_item_ids: list[str] = Field(min_length=1)
    context_item_ids: list[str]


class PassageTopic(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    topic: str
    groups: list[PassageGroup] = Field(min_length=1)


class PassageClassification(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    chunk_id: str
    topics: list[PassageTopic]


class PassageResponse(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    classifications: list[PassageClassification]


def packet_hash(packets: list[dict]) -> str:
    """Fingerprint complete supplied evidence, including text and local scope."""
    return hashlib.sha256(json.dumps(packets, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


class MissingNeighborTableText(ValueError):
    """Canonical context is required before scheduling any provider request."""


def canonical_table_context(document, conversion):
    """Reuse B1's native renderer only after source and canonical hash checks.

    This supplies text for neighboring tables; it does not alter B1 packaging,
    core joined content, the canonical document, or paragraph interpretation.
    """
    if conversion.source_sha256 != document['source_sha256']:
        raise ValueError('Neighbor table conversion belongs to a different source.')
    raw=conversion.docling_json_path.read_bytes()
    fingerprint=hashlib.sha256(raw).hexdigest()
    if fingerprint!=document.get('inputs',{}).get('docling_json_sha256'):
        raise ValueError('Neighbor table canonical hash does not match B1.')
    from .chunking import _render_table
    canonical=json.loads(raw)
    tables={t['self_ref']:t for t in canonical.get('tables',[])}
    missing={i['item_id'] for c in document['chunks'] for i in c['items']
             if i['item_id'].startswith('#/tables/') and not(i.get('original_text') or i.get('text'))}
    return {item_id:_render_table(tables[item_id],item_id=item_id)
            for item_id in missing if item_id in tables},fingerprint


def build_passage_packets(document: dict, *,
                          boundary_context_groups: int = 1,
                          table_texts: dict | None = None) -> list[dict]:
    """Package unchanged B1 leaves plus bounded atomic neighboring groups.

    B1 keeps explicit list ancestors on items and lists its atomic group IDs on
    the owning chunk. Use those identifiers rather than guessing lists from
    bullets or legal numbering. A table remains one canonical leaf.
    """
    _validate_document(document)
    if (isinstance(boundary_context_groups, bool)
        or not isinstance(boundary_context_groups, int) or boundary_context_groups < 0):
        raise ValueError('boundary_context_groups must be a nonnegative integer.')
    units, positions = [], {}
    for chunk in document['chunks']:
        first = len(units)
        for item in chunk['items']:
            groups = set(chunk.get('atomic_group_ids', []))
            ancestry = [g for g in item.get('container_path', []) if g in groups]
            key = ancestry[0] if ancestry else item['item_id']
            if units and units[-1]['key'] == key:
                units[-1]['items'].append(item)
            else:
                units.append({'key':key, 'items':[item]})
        positions[chunk['chunk_id']] = (first, len(units))
    packets = []
    for chunk in document['chunks']:
        start, end = positions[chunk['chunk_id']]
        count = boundary_context_groups
        neighbors = [i for unit in units[max(0,start-count):start]+units[end:end+count]
                     for i in unit['items']]
        # Heading citations use the canonical global order as well. They are
        # contextual scope, never a substitute for direct evidence in the core.
        headings = {h['item_id']:h for i in chunk['items']+neighbors for h in i.get('heading_path', [])}
        allowed = set(chunk['item_ids']) | {i['item_id'] for i in neighbors} | set(headings)
        def record(item):
            result = deepcopy(item)
            result['text'] = item.get('original_text') or item.get('text') or ''
            return result
        packet = {'chunk_id':chunk['chunk_id'], 'core_item_ids':list(chunk['item_ids']),
                  'items':[record(i) for i in chunk['items']],
                  'neighbor_items':[record(i) for i in neighbors],
                  'heading_path':list(headings.values()),
                  'allowed_item_ids':[i for i in document['source_reading_order'] if i in allowed]}
        for item in packet['neighbor_items']:
            if item['item_id'].startswith('#/tables/') and not item['text']:
                item['text']=(table_texts or {}).get(item['item_id'],'')
        # Core joined content preserves table rendering from the existing B1
        # artifact. Neighboring tables need canonical rendering supplied by A.
        if any(not i['text'] for i in packet['items']): packet['content'] = chunk['content']
        if any(i['item_id'].startswith('#/tables/') and not i['text'] for i in packet['neighbor_items']):
            raise MissingNeighborTableText('Neighbor table requires canonical Stage A table content; refusing to omit it.')
        packets.append(packet)
    return packets


def _compact_wire_item(item: dict, prev_heading_ids: tuple[str, ...] | None) -> tuple[dict, tuple[str, ...]]:
    """Build a lossless S2.2 wire item without duplicate text or Docling plumbing."""
    compact: dict = {'item_id': item['item_id']}
    item_type = item.get('item_type')
    if item_type and item_type != 'text':
        compact['item_type'] = item_type
    compact['text'] = item.get('text') or ''
    heading_ids = tuple(
        h['item_id'] for h in item.get('heading_path', [])
        if isinstance(h, dict) and 'item_id' in h
    )
    if heading_ids and heading_ids != prev_heading_ids:
        compact['heading_ids'] = list(heading_ids)
    return compact, heading_ids


def compact_passage_packet(packet: dict) -> dict:
    """Compact one canonical passage packet for S2.2 LLM wire transport.

    Drops duplicate original_text, internal Docling plumbing (parent_id,
    container_path), per-item pages, and per-item heading_path repetition while
    preserving all item IDs, core/allowed citation scope, verbatim text,
    chunk-level heading_path, transition-only heading_ids, and table content.
    """
    wire_items = []
    prev_heading: tuple[str, ...] | None = None
    for item in packet.get('items', []):
        compact_item, prev_heading = _compact_wire_item(item, prev_heading)
        wire_items.append(compact_item)

    wire_neighbors = []
    prev_neighbor_heading: tuple[str, ...] | None = None
    for item in packet.get('neighbor_items', []):
        compact_item, prev_neighbor_heading = _compact_wire_item(item, prev_neighbor_heading)
        wire_neighbors.append(compact_item)

    compact_headings = [
        {k: h[k] for k in ('item_id', 'depth', 'text') if k in h}
        for h in packet.get('heading_path', [])
        if isinstance(h, dict) and 'item_id' in h
    ]

    result: dict = {
        'chunk_id': packet['chunk_id'],
        'core_item_ids': list(packet['core_item_ids']),
        'allowed_item_ids': list(packet['allowed_item_ids']),
    }
    if compact_headings:
        result['heading_path'] = compact_headings
    result['items'] = wire_items
    result['neighbor_items'] = wire_neighbors
    if 'content' in packet:
        result['content'] = packet['content']
    return result


def validate_passage_classifications(data: dict, document: dict, packets: list[dict], *,
                                     taxonomy_version: str = TAXONOMY_VERSION) -> list[dict]:
    """Strict model-facing validation followed by ordered provenance enrichment.

    `packets` may be one batch. A source item in another target's packet is not
    automatically citable: every group is checked against its target's scope.
    """
    _validate_document(document)
    vocab = SUPPORTED_TAXONOMY_VERSIONS.get(taxonomy_version)
    if vocab is None:
        raise ValueError(f'Unsupported taxonomy version: {taxonomy_version!r}.')
    parent_map = LEGACY_SUBTOPIC_PARENTS if taxonomy_version in ('credit-topics-v1', 'credit-topics-v2') else PARENT_TOPICS
    parsed = PassageResponse.model_validate(data)
    targets = {p['chunk_id']:p for p in packets}
    if len(targets) != len(packets): raise ValueError('Duplicate target packet.')
    order = {i:n for n,i in enumerate(document['source_reading_order'])}
    items = {i['item_id']:i for c in document['chunks'] for i in c['items']}
    owners = {i:c['chunk_id'] for c in document['chunks'] for i in c['item_ids']}
    chunk_order = [c['chunk_id'] for c in document['chunks']]
    rows = {}
    for row in parsed.classifications:
        if row.chunk_id not in targets or row.chunk_id in rows:
            raise ValueError('Unknown or duplicate target chunk.')
        packet = targets[row.chunk_id]
        allowed, core = set(packet['allowed_item_ids']), {i['item_id'] for i in packet['items']}
        if not allowed <= set(order): raise ValueError('Packet contains noncanonical references.')
        labels = {}
        for label in row.topics:
            if label.topic not in vocab or label.topic in labels:
                raise ValueError('Unknown or duplicate topic.')
            groups = []
            for group in label.groups:
                evidence, context = group.evidence_item_ids, group.context_item_ids
                if (len(set(evidence)) != len(evidence) or len(set(context)) != len(context)
                    or set(evidence) & set(context) or not set(evidence+context) <= allowed):
                    out_of_scope = sorted(set(evidence + context) - allowed)
                    overlap = sorted(set(evidence) & set(context))
                    raise ValueError(
                        f'Duplicate, overlapping or out-of-scope passage citations '
                        f'(chunk={row.chunk_id}, topic={label.topic}, '
                        f'out_of_scope={out_of_scope}, overlap={overlap}).'
                    )
                if not set(evidence) & core:
                    raise ValueError(
                        f'Passage requires core direct evidence, not only neighbors/headings '
                        f'(chunk={row.chunk_id}, topic={label.topic}, evidence={evidence}).'
                    )
                groups.append((tuple(sorted(evidence,key=order.__getitem__)),
                               tuple(sorted(context,key=order.__getitem__))))
            labels[label.topic] = groups
        for child, parent in parent_map.items():
            if child in labels: labels.setdefault(parent, []).extend(labels[child])
        output = []
        for topic in vocab:
            if topic not in labels: continue
            enriched = []
            for evidence, context in sorted(set(labels[topic]), key=lambda g: (
                tuple(order[i] for i in g[0]), tuple(order[i] for i in g[1]))):
                identity = [document['source_sha256'],taxonomy_version,topic,evidence,context]
                group_id = 'passage-'+hashlib.sha256(json.dumps(identity).encode()).hexdigest()
                selected_owners = {owners[i] for i in evidence+context}
                enriched.append({'group_id':group_id,'evidence_item_ids':list(evidence),
                    'context_item_ids':list(context),
                    'source_chunk_ids':[c for c in chunk_order if c in selected_owners],
                    'evidence_pages':sorted({p for i in evidence for p in items[i].get('pages', [])}),
                    'context_pages':sorted({p for i in context for p in items[i].get('pages', [])})})
            output.append({'topic':topic,'groups':enriched})
        rows[row.chunk_id] = {'chunk_id':row.chunk_id,'topics':output}
    if set(rows) != set(targets): raise ValueError('Classification must cover every supplied target.')
    return [rows[p['chunk_id']] for p in packets]


def revalidate_passage_rows(rows: list[dict], document: dict, packets: list[dict], *,
                            taxonomy_version: str = TAXONOMY_VERSION) -> list[dict]:
    """Never trust enriched checkpoint/map metadata; recompute and compare it.

    Model answers have a deliberately smaller schema than saved groups. Strip
    only the known derived fields, validate the original contract, then require
    exact equality to catch changed roles, provenance and unknown saved fields.
    """
    raw = [{'chunk_id':r['chunk_id'],'topics':[
        {'topic':t['topic'],'groups':[
            {k:g[k] for k in ('evidence_item_ids','context_item_ids')} for g in t['groups']]}
        for t in r['topics']]} for r in rows]
    verified = validate_passage_classifications(
        {'classifications':raw},document,packets,taxonomy_version=taxonomy_version)
    if verified != rows: raise ValueError('Passage metadata or ordering differs from canonical provenance.')
    return verified
