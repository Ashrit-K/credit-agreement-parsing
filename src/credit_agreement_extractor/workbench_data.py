"""Read-only, trace-backed workbench projections."""
import json
import re
from pathlib import Path

from .stages import (
    ALL_STAGES,
    LEGACY_TO_CANONICAL,
    SNAPSHOT_FILENAME_RE,
    STAGE_LABELS,
    is_canonical_stage,
    normalize_stage,
)
from .tracing import safe_data, summarize_run

STAGES = list(ALL_STAGES)
SNAPSHOT = SNAPSHOT_FILENAME_RE


def checked_path(root: Path, *parts: str) -> Path:
    path = root
    for part in parts:
        if not part or part in ('.', '..') or '/' in part or '\\' in part:
            raise ValueError('Invalid identifier')
        path = path / part
        if path.is_symlink():
            raise ValueError('Symbolic links are not permitted')
    if not path.resolve().is_relative_to(root.resolve()):
        raise ValueError('Path escapes registered root')
    return path


def read_events(directory: Path) -> list[dict]:
    path = checked_path(directory, 'events.jsonl')
    if not path.exists():
        return []
    raw = path.read_text(encoding='utf-8')
    lines = raw.splitlines(keepends=True)
    events = []
    for index, line in enumerate(lines):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
            if not isinstance(row, dict):
                raise ValueError('Trace event must be an object')
            events.append(safe_data(row))
        except json.JSONDecodeError:
            if index == len(lines)-1 and not line.endswith('\n'):
                break
            raise ValueError('Corrupt completed trace record') from None
    return events


def snapshot_metadata(directory: Path) -> list[dict]:
    debug = checked_path(directory, 'debug')
    if not debug.exists():
        return []
    result = []
    for path in sorted(debug.glob('*.json'), key=lambda p: (p.stat().st_mtime_ns, p.name)):
        match = SNAPSHOT.fullmatch(path.name)
        if match:
            checked_path(debug, path.name)
            result.append({'filename':path.name, 'stage':match.group(1)})
    return result


def _latest_execution_events(events):
    # Restarted executions may share a run folder. Old unfinished or failed
    # spans must not describe the current execution; raw history remains intact.
    latest = next((row['execution_id'] for row in reversed(events)
                   if row.get('execution_id')), None)
    if latest is not None:
        return [row for row in events if row.get('execution_id') == latest]
    return events


def _is_historical_unmarked(events, job) -> bool:
    if job is None or job.get('status') != 'historical':
        return False
    if job.get('pipeline_layout') == 'stage-b-v2':
        return False
    if any(row.get('pipeline_layout') == 'stage-b-v2' or is_canonical_stage(row.get('stage'))
           for row in events):
        return False
    return True


def _apply_stage_event(view: dict, row: dict) -> None:
    view['events'].append(row)
    span = row.get('span_id')
    event = row.get('event')
    if event == 'stage_started':
        if span and span not in view['active_spans']:
            view['active_spans'].append(span)
        view['status'] = 'running'
    elif event == 'stage_finished':
        if span in view['active_spans']:
            view['active_spans'].remove(span)
        status = row.get('status', 'completed')
        if status == 'failed' or view['status'] == 'failed':
            view['status'] = 'failed'
        else:
            view['status'] = 'running' if view['active_spans'] else status
    elif event in ('stage_skipped', 'cache_hit'):
        view['status'] = 'skipped' if event == 'stage_skipped' else 'cached'


def project_stages(events, job):
    historical = _is_historical_unmarked(events, job)
    events = _latest_execution_events(events)
    stages = {stage:{'status':'unrecorded' if job is None or job.get('status')=='historical' else 'waiting',
                     'active_spans':[], 'events':[]} for stage in STAGES}
    for row in events:
        stage = row.get('stage')
        if stage in stages:
            _apply_stage_event(stages[stage], row)
        if not historical and stage in LEGACY_TO_CANONICAL:
            canonical = LEGACY_TO_CANONICAL[stage]
            if canonical in stages:
                _apply_stage_event(stages[canonical], row)
    if job and job.get('status') in ('failed', 'interrupted'):
        for view in stages.values():
            if view['status'] == 'running':
                view['status'] = 'interrupted'
    if job and job.get('status') == 'historical':
        for view in stages.values():
            if view['status'] == 'running':
                view['status'] = 'unrecorded'
    return stages


def project_batches(events):
    batches = {}
    for row in _latest_execution_events(events):
        name, batch = row.get('event'), row.get('batch_id')
        if row.get('stage') not in ('S2.2', 'B2') or not batch or name not in ('batch_attempt','batch_validated','batch_reused','batch_failed'):
            continue
        batches[batch] = {**batches.get(batch,{}), **row, 'status':{'batch_attempt':'active', 'batch_validated':'completed',
                                           'batch_reused':'reused', 'batch_failed':'failed'}[name]}
    return {**{state:sum(r['status']==state for r in batches.values())
               for state in ('active','completed','reused','failed')}, 'records':list(batches.values())}


_SPECIALIST_ORDER = {
    'core_terms': 0,
    'maturity_repayment': 1,
    'covenants': 2,
    'security_defaults': 3,
}
_HEAVY_ARTIFACT_STAGES = {'S1', 'S1.3a', 'S1.11', 'A', 'A3.1', 'A11', 'S2.1', 'B1'}


def _format_pages(pages: list[int]) -> str:
    if not pages:
        return ''
    lo, hi = pages[0], pages[-1]
    return f'p. {lo}' if lo == hi else f'pp. {lo}–{hi}'


def _batch_number(batch_id: str | None) -> tuple[int, tuple[int, ...]]:
    if not isinstance(batch_id, str):
        return (10**9, ())
    match = re.search(r'(\d+)((?:-s\d+)*)$', batch_id)
    if not match:
        return (10**9, ())
    primary = int(match.group(1))
    suffix = match.group(2)
    splits = tuple(int(part) for part in re.findall(r'-s(\d+)', suffix)) if suffix else ()
    return (primary, splits)


def _infer_specialist(data: dict | None, batch_id: str | None) -> str | None:
    if isinstance(data, dict) and isinstance(data.get('specialist'), str) and data['specialist']:
        return data['specialist']
    if isinstance(batch_id, str):
        match = re.match(r'^d-([a-z_]+)-', batch_id)
        if match:
            return match.group(1)
    return None


def _extract_pages_and_chunks(data: dict) -> tuple[list[int], list[str]]:
    pages: set[int] = set()
    chunk_ids: list[str] = []
    evidence = data.get('evidence')
    if not isinstance(evidence, dict):
        return [], []
    chunks = evidence.get('chunks')
    if isinstance(chunks, list):
        for chunk in chunks:
            if not isinstance(chunk, dict):
                continue
            cid = chunk.get('chunk_id')
            if isinstance(cid, str):
                chunk_ids.append(cid)
            for p in chunk.get('pages') or ():
                if isinstance(p, int):
                    pages.add(p)
            for item in chunk.get('items') or ():
                if isinstance(item, dict):
                    for p in item.get('pages') or ():
                        if isinstance(p, int):
                            pages.add(p)
    passages = evidence.get('definition_passages')
    if isinstance(passages, list):
        for group in passages:
            if not isinstance(group, dict):
                continue
            for item in group.get('evidence') or ():
                if isinstance(item, dict):
                    for p in item.get('pages') or ():
                        if isinstance(p, int):
                            pages.add(p)
    items_map = evidence.get('items')
    if isinstance(items_map, dict):
        for item in items_map.values():
            if isinstance(item, dict):
                for p in item.get('pages') or ():
                    if isinstance(p, int):
                        pages.add(p)
    return sorted(pages), chunk_ids


def _display_stage(stage: str, *, historical: bool) -> str:
    if historical:
        return stage
    return normalize_stage(stage) or stage


def _describe_snapshot(filename: str, raw_stage: str, data: dict | list | None, *, historical: bool) -> str:
    stage = _display_stage(raw_stage, historical=historical)
    if '-input-artifacts-' in filename:
        return f'{stage} · input artifacts'
    if '-output-artifacts-' in filename:
        return f'{stage} · output artifacts'
    if not isinstance(data, dict):
        return filename
    trace = data.get('_trace') if isinstance(data.get('_trace'), dict) else {}
    batch_id = data.get('batch_id') or trace.get('batch_id')
    attempt = data.get('attempt') or trace.get('attempt')
    specialist = _infer_specialist(data, batch_id)
    if '-request-' in filename or '-response-' in filename or '-validation' in filename:
        kind = ('validation error' if '-validation-error-' in filename
                else 'validation' if '-validation-' in filename
                else 'request' if '-request-' in filename else 'response')
        if raw_stage in ('C', 'LLM'):
            model = (data.get('payload', {}).get('model') if isinstance(data.get('payload'), dict) else None) or data.get('model')
            owner = specialist or batch_id or 'call'
            parts = [stage, owner]
            if attempt:
                parts.append(f'attempt {attempt}')
            if model:
                parts.append(str(model))
            parts.append(kind)
            return ' · '.join(parts)
        parts = [specialist or batch_id or stage]
        if attempt:
            parts.append(f'attempt {attempt}')
        pages, chunk_ids = _extract_pages_and_chunks(data)
        if pages:
            parts.append(_format_pages(pages))
        if chunk_ids:
            parts.append(f'{len(chunk_ids)} chunk{"s" if len(chunk_ids) != 1 else ""}')
        parts.append(kind)
        return ' · '.join(parts)
    if '-index-' in filename:
        count = data.get('term_count')
        if isinstance(count, int):
            return f'{stage} · definitions index ({count} terms)'
    if raw_stage in ('E2', 'S3.3') and '-output-' in filename and isinstance(data.get('matched_terms'), dict):
        direct = len(data['matched_terms'].get('direct') or ())
        xref = len(data['matched_terms'].get('cross_referenced') or ())
        kind = 'full matches' if 'matched_definitions' in data else 'match summary'
        return f'{stage} · {kind} ({direct} direct / {xref} xref)'
    if raw_stage in ('E3', 'S3.4') and '-lookup-' in filename:
        found = len(data.get('found_terms') or data.get('found') or ())
        missing = len(data.get('not_found') or ())
        return f'{stage} · lookup ({found} found / {missing} not_found)'
    if ('-selection-' in filename or '-evidence-packet-' in filename or '-evidence-' in filename) and isinstance(data.get('topics'), dict):
        topics = list(data['topics'].keys())
        groups = sum(len(v) for v in data['topics'].values() if isinstance(v, list))
        topic_text = topics[0] if len(topics) == 1 else f'{len(topics)} topics'
        return f'{stage} · {topic_text} ({groups} groups)'
    if '-manifest-' in filename:
        return f'{stage} · provenance manifest'
    if '-final-' in filename:
        return f'{stage} · final output'
    if raw_stage in ('D4', 'S4.4') and '-output-' in filename:
        return f'{stage} · final extraction JSON'
    if raw_stage in ('D3', 'S4.3') and '-output-' in filename and specialist:
        return f'{stage} · {specialist} validated output'
    if specialist:
        return f'{stage} · {specialist} ({"input" if "-input-" in filename else "output"})'
    stage_name = STAGE_LABELS.get(stage)
    if '-input-' in filename:
        return f'{stage} · {stage_name or "stage"} input'
    if '-output-' in filename:
        return f'{stage} · {stage_name or "stage"} output'
    return filename


def _exchange_sort_key(exchange: dict, *, historical: bool) -> tuple:
    canonical = exchange['canonical_stage']
    batch_id = exchange.get('batch_id')
    specialist = exchange.get('specialist')
    attempt = exchange.get('attempt') or 0
    order_idx = exchange.get('_order', 0)
    if canonical in ('S2.2', 'B2', 'B3'):
        return (0, _batch_number(batch_id), attempt, order_idx)
    if canonical in ('S3.1', 'E1'):
        return (1, _batch_number(batch_id), attempt, order_idx)
    if canonical in ('S4.2', 'D2'):
        return (2, _SPECIALIST_ORDER.get(specialist or '', 99), attempt, order_idx)
    if canonical in ('LLM', 'C'):
        if isinstance(batch_id, str) and batch_id.startswith('batch-'):
            return (3, 0, _batch_number(batch_id), attempt, order_idx)
        if isinstance(batch_id, str) and batch_id.startswith('e1-batch-'):
            return (3, 1, _batch_number(batch_id), attempt, order_idx)
        if specialist:
            return (3, 2, _SPECIALIST_ORDER.get(specialist, 99), attempt, order_idx)
        return (3, 9, (10**9, ()), attempt, order_idx)
    return (9, 0, attempt, order_idx)


def _index_llm_attempt_events(events: list[dict] | None) -> tuple[dict[str, dict], dict[str, dict], dict[tuple[str | None, int | None], dict]]:
    by_span: dict[str, dict] = {}
    by_attempt_id: dict[str, dict] = {}
    by_batch_attempt: dict[tuple[str | None, int | None], dict] = {}
    for row in events or ():
        if not isinstance(row, dict) or row.get('event') != 'llm_attempt':
            continue
        meta = {
            'gateway': row.get('gateway'),
            'upstream_provider': row.get('upstream_provider'),
            'provider_model': row.get('provider_model'),
            'cost': row.get('cost'),
        }
        span_id = row.get('span_id')
        if isinstance(span_id, str) and span_id:
            by_span[span_id] = meta
        attempt_id = row.get('attempt_id')
        if isinstance(attempt_id, str) and attempt_id:
            by_attempt_id[attempt_id] = meta
        batch_id = row.get('batch_id')
        attempt = row.get('attempt')
        if batch_id is not None:
            by_batch_attempt[(batch_id, attempt)] = meta
    return by_span, by_attempt_id, by_batch_attempt


def _apply_provider_meta(ex: dict, meta: dict | None) -> None:
    if not isinstance(meta, dict):
        return
    for key in ('gateway', 'upstream_provider', 'provider_model', 'cost'):
        val = meta.get(key)
        if val is not None and ex.get(key) is None:
            ex[key] = val


def build_workbench_snapshot_index(
    directory: Path,
    snapshots: list[dict],
    *,
    historical: bool = False,
    events: list[dict] | None = None,
) -> tuple[dict[str, str], list[dict]]:
    """Build human-readable snapshot labels and paired, naturally-ordered LLM exchanges.

    Read-only: skips parsing multi-MB conversion/chunk artifact dumps and
    gracefully tolerates mid-write partial JSON during live polling.
    """
    debug = checked_path(directory, 'debug')
    labels: dict[str, str] = {}
    stage_exchanges: dict[tuple[str, str], dict] = {}
    stage_fallback_keys: dict[tuple[str, str | None, int | None], str] = {}
    gateway_exchanges: dict[str, dict] = {}
    valid_trace_stages = {'B3', 'D2'} if historical else {'S2.2', 'B2', 'S3.1', 'E1', 'S4.2', 'D2'}
    by_span, by_attempt_id, by_batch_attempt = _index_llm_attempt_events(events)

    for idx, meta in enumerate(snapshots):
        name = meta['filename']
        raw_stage = meta['stage']
        is_heavy_artifact = (
            raw_stage in _HEAVY_ARTIFACT_STAGES
            and ('-input-artifacts-' in name or '-output-artifacts-' in name)
        )
        data = None
        if not is_heavy_artifact:
            try:
                path = checked_path(debug, name)
                if path.is_file():
                    data = safe_data(json.loads(path.read_text(encoding='utf-8')))
            except (OSError, ValueError, json.JSONDecodeError):
                data = None
        labels[name] = _describe_snapshot(name, raw_stage, data, historical=historical)

        if not isinstance(data, dict):
            continue
        trace = data.get('_trace') if isinstance(data.get('_trace'), dict) else {}

        # 1. Shared LLM Gateway (C / LLM) exchanges paired by span_id
        if raw_stage in ('C', 'LLM') and ('-request-' in name or '-response-' in name):
            span_id = trace.get('span_id') or f'idx-{idx}'
            ex = gateway_exchanges.get(span_id)
            if ex is None:
                ex = {
                    'id': f'LLM:{span_id}',
                    'stage': raw_stage,
                    'canonical_stage': 'C' if historical else 'LLM',
                    'batch_id': trace.get('batch_id'),
                    'specialist': _infer_specialist(data, trace.get('batch_id')),
                    'attempt': trace.get('attempt'),
                    'model': None,
                    'gateway': None,
                    'upstream_provider': None,
                    'provider_model': None,
                    'cost': None,
                    'pages': [],
                    'chunk_ids': [],
                    'request': None,
                    'response': None,
                    'error': None,
                    '_order': idx,
                }
                gateway_exchanges[span_id] = ex
            _apply_provider_meta(ex, by_span.get(span_id))
            if '-request-' in name and ex['request'] is None:
                ex['request'] = name
                payload = data.get('payload')
                if data.get('gateway') and not ex['gateway']:
                    ex['gateway'] = data['gateway']
                if data.get('canonical_model') and not ex['model']:
                    ex['model'] = data['canonical_model']
                if isinstance(payload, dict) and payload.get('model'):
                    if not ex['provider_model']:
                        ex['provider_model'] = payload['model']
                    if not ex['model']:
                        ex['model'] = payload['model']
            elif '-response-' in name and ex['response'] is None:
                ex['response'] = name
                if data.get('model'):
                    if not ex['provider_model']:
                        ex['provider_model'] = data['model']
                    if not ex['model']:
                        ex['model'] = data['model']
                if data.get('provider') and not ex['upstream_provider']:
                    ex['upstream_provider'] = data['provider']
                raw_usage = data.get('usage') if isinstance(data.get('usage'), dict) else {}
                or_cost = raw_usage.get('cost')
                if (ex['cost'] is None and isinstance(or_cost, (int, float))
                        and not isinstance(or_cost, bool) and or_cost >= 0):
                    ex['cost'] = {'kind': 'reported', 'amount': float(or_cost), 'currency': 'USD'}
            continue

        # 2. Stage LLM exchanges (S2.2/B2, S3.1/E1, S4.2/D2, or historical B3)
        is_req = '-request-' in name
        is_resp = '-response-' in name
        is_err = '-validation-error-' in name or (raw_stage in ('D3', 'S4.3') and '-validation-' in name)
        if not (is_req or is_resp or is_err):
            continue
        owner_raw = ('S4.2' if raw_stage == 'S4.3' else 'D2' if raw_stage == 'D3' else raw_stage)
        if owner_raw not in valid_trace_stages:
            continue
        canonical_owner = owner_raw if historical else (normalize_stage(owner_raw) or owner_raw)
        attempt_id = data.get('attempt_id') or trace.get('attempt_id')
        batch_id = data.get('batch_id') or trace.get('batch_id')
        attempt = data.get('attempt') or trace.get('attempt')

        if attempt_id:
            ex_key = str(attempt_id)
        else:
            fb_sig = (canonical_owner, batch_id, attempt)
            if is_req or fb_sig not in stage_fallback_keys:
                stage_fallback_keys[fb_sig] = f'fb-{idx}'
            ex_key = stage_fallback_keys[fb_sig]

        pair_key = (canonical_owner, ex_key)
        ex = stage_exchanges.get(pair_key)
        if ex is None:
            ex = {
                'id': f'{canonical_owner}:{ex_key}',
                'stage': owner_raw,
                'canonical_stage': canonical_owner,
                'batch_id': batch_id,
                'specialist': _infer_specialist(data, batch_id),
                'attempt': attempt,
                'gateway': None,
                'upstream_provider': None,
                'provider_model': None,
                'cost': None,
                'pages': [],
                'chunk_ids': [],
                'request': None,
                'response': None,
                'error': None,
                '_order': idx,
            }
            stage_exchanges[pair_key] = ex
        else:
            if not ex['batch_id'] and batch_id:
                ex['batch_id'] = batch_id
            if not ex['specialist']:
                ex['specialist'] = _infer_specialist(data, batch_id)
            if not ex['attempt'] and attempt:
                ex['attempt'] = attempt
        if attempt_id:
            _apply_provider_meta(ex, by_attempt_id.get(str(attempt_id)))
        if batch_id is not None:
            _apply_provider_meta(ex, by_batch_attempt.get((batch_id, attempt)))

        if is_req and ex['request'] is None:
            ex['request'] = name
            pages, chunk_ids = _extract_pages_and_chunks(data)
            if pages:
                ex['pages'] = pages
            if chunk_ids:
                ex['chunk_ids'] = chunk_ids
        elif is_resp and ex['response'] is None:
            ex['response'] = name
            resp_cost = (data.get('response') or {}).get('cost') if isinstance(data.get('response'), dict) else data.get('cost')
            if ex['cost'] is None and isinstance(resp_cost, dict) and resp_cost.get('amount') is not None:
                ex['cost'] = resp_cost
        elif is_err and ex['error'] is None:
            ex['error'] = name

    all_exchanges: list[dict] = []
    for ex in (*stage_exchanges.values(), *gateway_exchanges.values()):
        status = 'error' if ex['error'] else ('ok' if ex['response'] else 'pending')
        ex['status'] = status
        if ex['canonical_stage'] in ('LLM', 'C'):
            batch_id = ex.get('batch_id')
            specialist = ex.get('specialist')
            if isinstance(batch_id, str) and batch_id.startswith('batch-'):
                owner_tag = f'{"B3" if historical else "S2.2"} · {batch_id}'
            elif isinstance(batch_id, str) and batch_id.startswith('e1-batch-'):
                owner_tag = f'S3.1 · {batch_id}'
            elif specialist:
                owner_tag = f'{"D2" if historical else "S4.2"} · {specialist}'
            else:
                owner_tag = batch_id or ex['canonical_stage']
            parts = [owner_tag]
            if ex.get('attempt'):
                parts.append(f'attempt {ex["attempt"]}')
            if ex.get('model'):
                parts.append(str(ex['model']))
            ex['label'] = ' · '.join(parts)
        else:
            parts = [ex['specialist'] or ex['batch_id'] or ex['canonical_stage']]
            if ex.get('attempt'):
                parts.append(f'attempt {ex["attempt"]}')
            if ex['pages']:
                parts.append(_format_pages(ex['pages']))
            if ex['chunk_ids']:
                n = len(ex['chunk_ids'])
                parts.append(f'{n} chunk{"s" if n != 1 else ""}')
            if status == 'error':
                parts.append('validation error')
            elif status == 'pending':
                parts.append('pending')
            ex['label'] = ' · '.join(parts)
        all_exchanges.append(ex)

    all_exchanges.sort(key=lambda item: _exchange_sort_key(item, historical=historical))
    for ex in all_exchanges:
        ex.pop('_order', None)
    return labels, all_exchanges


def summary(directory, run_id):
    # The canonical analytics reader rejects partial tails. Keep live polling
    # truthful and defer analytics until that append is complete.
    path = checked_path(directory, 'events.jsonl')
    if not path.exists():
        return None
    try:
        return safe_data(summarize_run(run_id, trace_root=directory.parent))
    except json.JSONDecodeError:
        return None
