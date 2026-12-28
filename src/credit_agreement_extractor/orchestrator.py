"""Stage D's single job/output boundary and durable completion contract."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
import hashlib
import json
from pathlib import Path
from uuid import uuid4

from .chunking import ChunkArtifact
from .conversion import ConversionArtifact
from .definitions import DefinitionsIndexArtifact, build_definitions_index
from .evidence import retrieve_evidence
from .extraction_specialist import (
    CovenantSpecialist,
    CreditTermSpecialist,
    MaturityRepaymentSpecialist,
    PROMPT_VERSION,
    SecurityDefaultSpecialist,
    WIRE_FORMAT,
)
from .retrieval import document_hash
from .topic_map import TopicMapArtifact
from .topic_taxonomy import VOCABULARY
from .tracing import atomic_json, current_trace, traced

EXTRACTION_TOPICS = tuple(topic for topic in VOCABULARY if topic in (
    'parties_and_roles', 'facility_and_commitment_terms', 'interest_and_fees',
    'contract_definitions'))
SUBSTANTIVE_EXTRACTION_TOPICS = tuple(topic for topic in VOCABULARY if topic in (
    'parties_and_roles', 'facility_and_commitment_terms', 'interest_and_fees'))

SPECIALIST_NAMES = ('core_terms', 'maturity_repayment', 'covenants', 'security_defaults')
SPECIALIST_TOPICS = {
    'core_terms': SUBSTANTIVE_EXTRACTION_TOPICS,
    'maturity_repayment': tuple(topic for topic in VOCABULARY if topic in (
        'maturity_termination_extension', 'repayment_and_prepayment')),
    'covenants': tuple(topic for topic in VOCABULARY if topic in ('covenants',)),
    'security_defaults': tuple(topic for topic in VOCABULARY if topic in (
        'guarantees_and_security', 'default_and_remedies')),
}
SPECIALIST_CLASSES = {
    'core_terms': CreditTermSpecialist,
    'maturity_repayment': MaturityRepaymentSpecialist,
    'covenants': CovenantSpecialist,
    'security_defaults': SecurityDefaultSpecialist,
}


@traced('S4.4')
def _persist(result, primary_packet, *, output_root, model, reasoning_effort, api_style,
             destination: Path | None = None,
             definitions_path=None, definitions_used=None, specialist_meta=None,
             all_requested_topics=None, resumed_from: str | None = None):
    """Manifest-last completion in a fresh folder, never replace a saved run."""
    destination = destination or (Path(output_root) / result['document_id'] / uuid4().hex)
    result_path, manifest_path = destination / 'document.extraction.json', destination / 'manifest.json'
    atomic_json(result_path, result)
    manifest = dict(
        schema_version=1,
        status='completed',
        source_sha256=result['document_id'],
        run_id=current_trace().run_id,
        prompt_version=PROMPT_VERSION,
        model=model,
        reasoning_effort=reasoning_effort,
        api_style=api_style,
        evidence_sha256=document_hash(primary_packet) if primary_packet else None,
        inputs=primary_packet['inputs'] if primary_packet else {},
        requested_topics=all_requested_topics or (primary_packet['requested_topics'] if primary_packet else []),
        result_sha256=hashlib.sha256(result_path.read_bytes()).hexdigest(),
        artifacts={'result_json': result_path.name},
    )
    if definitions_path is not None:
        manifest['definitions_json_path'] = str(definitions_path)
    if definitions_used is not None:
        manifest['definitions_used'] = definitions_used
    if specialist_meta is not None:
        manifest['specialists'] = specialist_meta
    if resumed_from is not None:
        manifest['resumed_from'] = resumed_from
    atomic_json(manifest_path, manifest)
    current_trace().event('extraction_artifact', {'result_path': str(result_path),
                                                  'manifest_path': str(manifest_path)})
    current_trace().snapshot('S4.4-manifest', manifest)
    return result


def _specialist_checkpoint_path(base_dir: Path, name: str) -> Path:
    return base_dir / 'specialists' / f'{name}.json'


@traced('S4.1')
def extract_credit_terms(topic_map: TopicMapArtifact, chunks: ChunkArtifact, *,
                         conversion: ConversionArtifact | None = None,
                         definitions: DefinitionsIndexArtifact | None = None,
                         use_definitions: bool = True,
                         definitions_model: str = 'deepseek-v4.1-flash',
                         definitions_reasoning_effort: str = 'medium',
                         specialists: tuple[str, ...] | list[str] | None = None,
                         client=None,
                         model='deepseek-v4-pro', reasoning_effort='high', api_style=None,
                         output_root: str | Path = 'tmp/stage_d',
                         resume_execution_dir: str | Path | None = None,
                         debug=False,
                         run_id=None, trace_root='tmp/runs') -> dict:
    """Extract all agreed credit-term families from a completed, bound topic map.

    Only this orchestrator accepts Stage D jobs. Each specialist retrieves only
    its approved topics via shared B4/B5, receives relevant Stage E definitions
    (E2) plus bounded lookup (E3), and validates through D3. Specialist 1
    (core_terms) runs first so secondary specialists can cross-reference canonical
    party and facility IDs in parallel.

    Validated per-specialist outputs are persisted under the execution directory
    as they complete so explicit opt-in ``resume_execution_dir`` can finish a
    partially failed run without repaying for already-validated specialists.
    Normal calls (``resume_execution_dir=None``) always execute fresh Stage 4
    extraction and never silently replay a completed Stage 4 result.
    """
    if specialists is None:
        selected_names = list(SPECIALIST_NAMES)
    else:
        if not specialists or any(not isinstance(s, str) or s not in SPECIALIST_CLASSES for s in specialists):
            raise ValueError(f'Unknown or empty specialists selection; allowed: {SPECIALIST_NAMES}.')
        selected_names = list(dict.fromkeys(specialists))

    resume_dir: Path | None = None
    if resume_execution_dir is not None:
        resume_dir = Path(resume_execution_dir).resolve()
        if not resume_dir.is_dir():
            raise ValueError('resume_execution_dir must be an existing directory.')

    trace = current_trace()
    options = dict(debug=debug, run_id=trace.run_id, trace_root=trace_root)
    execution_dir = Path(output_root) / chunks.source_sha256 / uuid4().hex
    trace.event('extraction_execution_dir', {
        'execution_dir': str(execution_dir),
        'resume_execution_dir': str(resume_dir) if resume_dir is not None else None,
    })

    definitions_artifact = None
    definitions_index = None
    if use_definitions:
        definitions_artifact = definitions or build_definitions_index(
            topic_map, chunks, conversion=conversion, client=client,
            model=definitions_model, reasoning_effort=definitions_reasoning_effort,
            **options,
        )
        definitions_index = json.loads(definitions_artifact.definitions_json_path.read_bytes())

    definitions_sha256 = (
        document_hash(definitions_index) if definitions_index is not None else None
    )

    def make_retriever(name: str):
        topics = list(SPECIALIST_TOPICS[name])
        if name == 'core_terms' and not use_definitions:
            topics = list(EXTRACTION_TOPICS)

        def retrieve():
            artifact = retrieve_evidence(topic_map, chunks, topics=topics,
                                         conversion=conversion, **options)
            packet = json.loads(artifact.evidence_json_path.read_bytes())
            trace.event('extraction_evidence_ready', {
                'source_sha256': artifact.source_sha256,
                'specialist': name,
                'topics': list(artifact.requested_topics),
            })
            return packet

        return retrieve

    def build_specialist_fingerprint(name: str, spec, pkt: dict,
                                     reference_context: dict | None) -> dict:
        return {
            'schema_version': 1,
            'source_sha256': chunks.source_sha256,
            'specialist': name,
            'prompt_version': spec.prompt_version,
            'wire_format': WIRE_FORMAT,
            'model': model or 'deepseek-v4-pro',
            'reasoning_effort': reasoning_effort,
            'api_style': api_style,
            'evidence_sha256': document_hash(pkt),
            'definitions_sha256': definitions_sha256,
            'reference_context_sha256': (
                document_hash(reference_context) if reference_context else None
            ),
        }

    def persist_specialist_checkpoint(name: str, spec, fp: dict, res: dict,
                                      used_model: str | None, used_style: str | None) -> None:
        atomic_json(_specialist_checkpoint_path(execution_dir, name), {
            'schema_version': 1,
            'fingerprint': fp,
            'specialist': name,
            'prompt_version': spec.prompt_version,
            'had_evidence': spec.had_evidence,
            'model': used_model,
            'api_style': used_style,
            'definitions_metadata': spec.last_definitions_metadata,
            'result': res,
        })

    def run_one(name: str, reference_context: dict | None = None):
        spec = SPECIALIST_CLASSES[name]()
        retriever = make_retriever(name)
        prefetched_pkt: dict | None = None

        if resume_dir is not None:
            prefetched_pkt = retriever()
            expected_fp = build_specialist_fingerprint(name, spec, prefetched_pkt, reference_context)
            ckpt_path = _specialist_checkpoint_path(resume_dir, name)
            if ckpt_path.is_file():
                try:
                    saved = json.loads(ckpt_path.read_text(encoding='utf-8'))
                    if (isinstance(saved, dict)
                            and saved.get('specialist') == name
                            and saved.get('fingerprint') == expected_fp):
                        items = {
                            item['item_id']: item
                            for groups in prefetched_pkt['topics'].values()
                            for group in groups
                            for role in ('evidence', 'context')
                            for item in group[role]
                        }
                        if definitions_index and definitions_index.get('definitions'):
                            for defn in definitions_index['definitions']:
                                for role in ('evidence', 'context'):
                                    for item in defn.get(role, []):
                                        items.setdefault(item['item_id'], item)
                        validated_res = spec.validate_output(
                            saved['result'], set(items), reference_context,
                        )
                        spec.had_evidence = bool(saved.get('had_evidence'))
                        spec.last_definitions_metadata = saved.get('definitions_metadata')
                        used_model = saved.get('model')
                        used_style = saved.get('api_style')
                        persist_specialist_checkpoint(
                            name, spec, expected_fp, validated_res, used_model, used_style,
                        )
                        trace.event('specialist_reused', {
                            'stage': 'S4.2',
                            'specialist': name,
                            'resume_execution_dir': str(resume_dir),
                        })
                        return name, spec, validated_res, prefetched_pkt, items, used_model, used_style
                except (OSError, ValueError, TypeError, KeyError):
                    pass

        effective_retriever = (lambda: prefetched_pkt) if prefetched_pkt is not None else retriever
        res, pkt, items, used_model, used_style = spec.run(
            effective_retriever,
            client=client, model=model, reasoning_effort=reasoning_effort,
            api_style=api_style, definitions_index=definitions_index,
            reference_context=reference_context, **options,
        )
        fp = build_specialist_fingerprint(name, spec, pkt, reference_context)
        persist_specialist_checkpoint(name, spec, fp, res, used_model, used_style)
        return name, spec, res, pkt, items, used_model, used_style

    with trace.bind(source_sha256=chunks.source_sha256):
        outcomes: dict[str, tuple] = {}
        ref_context: dict = {}

        if 'core_terms' in selected_names:
            outcome = run_one('core_terms')
            outcomes['core_terms'] = outcome
            core_res = outcome[2]
            if core_res.get('parties'):
                ref_context['known_parties'] = [
                    {'party_id': p['party_id'], 'name': p['name'], 'roles': p['roles']}
                    for p in core_res['parties']
                ]
            if core_res.get('facilities'):
                ref_context['known_facilities'] = [
                    {'facility_id': f['facility_id'], 'type': f['type'], 'currency': f['currency']}
                    for f in core_res['facilities']
                ]

        secondary = [name for name in selected_names if name != 'core_terms']
        if len(secondary) == 1:
            outcomes[secondary[0]] = run_one(secondary[0], ref_context or None)
        elif len(secondary) > 1:
            with ThreadPoolExecutor(max_workers=len(secondary)) as executor:
                futures = [
                    executor.submit(copy_context().run, run_one, name, ref_context or None)
                    for name in secondary
                ]
                for future in futures:
                    outcome = future.result()
                    outcomes[outcome[0]] = outcome

        merged: dict = {
            'parties': [],
            'relationships': [],
            'facilities': [],
            'interest': [],
            'maturity_terms': [],
            'repayment_terms': [],
            'call_protection': [],
            'covenants': [],
            'guarantees_and_security': [],
            'defaults_and_remedies': [],
        }
        all_items: dict[str, dict] = {}
        issues: list[str] = []
        any_evidence = False
        used_model = None
        used_style = None
        primary_packet = None
        all_requested_topics: list[str] = []
        specialist_meta: dict[str, dict] = {}
        definitions_used_by_spec: dict[str, dict] = {}

        for name in selected_names:
            _, spec, res, pkt, items, spec_model, spec_style = outcomes[name]
            if primary_packet is None:
                primary_packet = pkt
            for t in pkt.get('requested_topics', []):
                if t not in all_requested_topics:
                    all_requested_topics.append(t)
            all_items.update(items)
            if spec.had_evidence:
                any_evidence = True
            if used_model is None and spec_model is not None:
                used_model = spec_model
            if used_style is None and spec_style is not None:
                used_style = spec_style
            for key, value in res.items():
                if key == 'issues':
                    for issue in value:
                        if issue not in issues:
                            issues.append(issue)
                elif key in merged:
                    merged[key] = value
            specialist_meta[name] = {
                'prompt_version': spec.prompt_version,
                'had_evidence': spec.had_evidence,
                'model': spec_model,
                'api_style': spec_style,
            }
            if spec.last_definitions_metadata is not None:
                definitions_used_by_spec[name] = spec.last_definitions_metadata

        if any_evidence:
            # Drop boilerplate empty-evidence note if at least one specialist had evidence.
            issues = [i for i in issues if i != 'No mapped evidence found for requested extraction topics.']
        elif not issues:
            issues = ['No mapped evidence found for requested extraction topics.']

        merged['issues'] = issues

        # Resolve readable provenance from supplied source records, never from
        # model-created page numbers or excerpts. Keep only cited items.
        cited: set[str] = set()

        def collect(value):
            if isinstance(value, dict):
                cited.update(value.get('evidence_item_ids', []))
                for child in value.values():
                    collect(child)
            elif isinstance(value, list):
                for child in value:
                    collect(child)

        collect(merged)
        completed = dict(
            schema_version=1,
            status='completed',
            document_id=chunks.source_sha256,
            **merged,
            source_evidence={key: all_items[key] for key in sorted(cited)},
        )
        # Preserve backward-compatible manifest['definitions_used'] shape when core_terms used definitions.
        defs_used = (
            definitions_used_by_spec['core_terms']
            if list(definitions_used_by_spec.keys()) == ['core_terms']
            else (definitions_used_by_spec or None)
        )
        return _persist(
            completed, primary_packet, output_root=output_root,
            destination=execution_dir,
            model=used_model, reasoning_effort=reasoning_effort, api_style=used_style,
            definitions_path=definitions_artifact.definitions_json_path if definitions_artifact else None,
            definitions_used=defs_used,
            specialist_meta=specialist_meta,
            all_requested_topics=all_requested_topics,
            resumed_from=str(resume_dir) if resume_dir is not None else None,
        )
