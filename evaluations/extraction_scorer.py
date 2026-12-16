"""Deterministic offline provisional field-level scorer for Stage D extractions.

Strictly offline evaluation tooling: never imported by src/credit_agreement_extractor.
Reads a frozen provisional Codex reference draft read-only after inference finishes,
compares completed extraction outputs without LLM judging, and separates failed
pipeline runs from value mismatches.
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import re
from typing import Any


def _norm_text(value: str) -> str:
    cleaned = re.sub(r'[^a-z0-9]+', ' ', str(value).casefold()).strip()
    return re.sub(r'\s+', ' ', cleaned)


def _name_matches(expected: str, candidate: str) -> bool:
    e = _norm_text(expected)
    c = _norm_text(candidate)
    if not e or not c:
        return False
    if e == c or e in c or c in e:
        return True
    # Strip trailing corporate designators for tolerant legal-name comparison.
    suffixes = r'\b(?:inc|llc|ltd|lp|llp|corp|corporation|limited|plc|sa|nv|ag|na|company|co|holdings)\b'
    e_core = re.sub(suffixes, '', e).strip()
    c_core = re.sub(suffixes, '', c).strip()
    e_core = re.sub(r'\s+', ' ', e_core)
    c_core = re.sub(r'\s+', ' ', c_core)
    return bool(e_core and c_core and (e_core == c_core or e_core in c_core or c_core in e_core))


def _extract_numbers(value: Any) -> list[float]:
    nums: list[float] = []
    if isinstance(value, bool):
        return nums
    if isinstance(value, (int, float)):
        nums.append(float(value))
    elif isinstance(value, list):
        for item in value:
            nums.extend(_extract_numbers(item))
    elif isinstance(value, dict):
        for v in value.values():
            nums.extend(_extract_numbers(v))
    elif isinstance(value, str):
        for match in re.finditer(r'(?<!\w)(\d+(?:,\d{3})*(?:\.\d+)?)\s*(%|(?:bps|basis\s+points?|million|m|billion|b)(?!\w))?', value, re.I):
            raw = float(match.group(1).replace(',', ''))
            unit = re.sub(r'\s+', ' ', (match.group(2) or '').casefold()).strip()
            if unit == '%':
                nums.append(raw / 100.0)
            elif unit in ('bps', 'basis point', 'basis points'):
                nums.append(raw / 10_000.0)
            elif unit in ('million', 'm'):
                nums.append(raw * 1_000_000.0)
            elif unit in ('billion', 'b'):
                nums.append(raw * 1_000_000_000.0)
            else:
                nums.append(raw)
    return nums


def _num_close(a: float, b: float, *, rel: float = 0.005, abs_tol: float = 1e-4) -> bool:
    return abs(a - b) <= max(abs_tol, rel * max(abs(a), abs(b)))


def _expected_names(proposed: Any) -> list[str]:
    if isinstance(proposed, str):
        return [proposed]
    if isinstance(proposed, list):
        out = []
        for item in proposed:
            if isinstance(item, str):
                out.append(item)
            elif isinstance(item, dict):
                for key in ('name', 'entity', 'party', 'lender', 'borrower'):
                    if isinstance(item.get(key), str):
                        out.append(item[key])
                        break
        return out
    if isinstance(proposed, dict):
        for key in ('name', 'entity', 'party', 'lender', 'borrower'):
            if isinstance(proposed.get(key), str):
                return [proposed[key]]
        return [v for v in proposed.values() if isinstance(v, str)]
    return []


def _expected_role_hint(field: str) -> str | None:
    suffix = field.split('.', 1)[1] if '.' in field else field
    for token in ('borrower', 'lender', 'administrative_agent', 'collateral_agent',
                  'syndication_agent', 'arranger', 'agent'):
        if token in suffix:
            return token
    return None


def _is_redacted_or_unknown(fact: dict) -> bool:
    vs = str(fact.get('value_status') or '').casefold()
    pv = str(fact.get('proposed_value') or '').casefold()
    return any(tok in vs for tok in ('unknown', 'redacted', 'missing')) or 'redacted' in pv


def score_fact(fact: dict, result: dict) -> dict:
    """Deterministically score one provisional reference fact against a Stage D extraction."""
    field = str(fact.get('field') or '')
    proposed = fact.get('proposed_value')
    fact_id = fact.get('fact_id')

    if field.startswith('parties.'):
        expected = _expected_names(proposed)
        parties = result.get('parties', [])
        if not expected:
            return {'fact_id': fact_id, 'field': field, 'status': 'unresolved', 'reason': 'No parseable expected party name.'}
        role_hint = _expected_role_hint(field)
        matched_names = 0
        matched_roles = 0
        for exp_name in expected:
            hits = [p for p in parties if _name_matches(exp_name, p.get('name', ''))]
            if hits:
                matched_names += 1
                if role_hint is None or any(
                    any(role_hint in r for r in (p.get('roles') or [])) for p in hits
                ):
                    matched_roles += 1
        if matched_names == len(expected) and matched_roles == len(expected):
            return {'fact_id': fact_id, 'field': field, 'status': 'match', 'reason': f'Matched {matched_names}/{len(expected)} party names and role.'}
        if matched_names > 0:
            return {'fact_id': fact_id, 'field': field, 'status': 'partial',
                    'reason': f'Matched {matched_names}/{len(expected)} names ({matched_roles} role matches).'}
        return {'fact_id': fact_id, 'field': field, 'status': 'missing', 'reason': 'Expected party not found in extracted parties.'}

    if field.startswith('relationships.'):
        parties_by_id = {p['party_id']: p.get('name', '') for p in result.get('parties', []) if 'party_id' in p}
        rels = result.get('relationships', [])
        if isinstance(proposed, dict) and 'parent' in proposed and 'child' in proposed:
            parent_exp, child_exp = str(proposed['parent']), str(proposed['child'])
            for rel in rels:
                p_name = parties_by_id.get(rel.get('parent_party_id'), '')
                c_name = parties_by_id.get(rel.get('child_party_id'), '')
                if _name_matches(parent_exp, p_name) and _name_matches(child_exp, c_name):
                    return {'fact_id': fact_id, 'field': field, 'status': 'match', 'reason': 'Matched parent-child relationship.'}
            return {'fact_id': fact_id, 'field': field, 'status': 'missing', 'reason': 'Expected parent-child relationship not found.'}
        # Non-parent relationship note (e.g. fund manager is not corporate parent)
        if 'not' in str(proposed).casefold() and 'parent' in str(proposed).casefold():
            return {'fact_id': fact_id, 'field': field, 'status': 'match', 'reason': 'Non-parent distinction preserved.'}
        return {'fact_id': fact_id, 'field': field, 'status': 'unresolved', 'reason': 'Non-standard relationship reference shape.'}

    if field.startswith('facility.'):
        exp_nums = [n for n in _extract_numbers(proposed) if n >= 1000]
        facilities = result.get('facilities', [])
        all_amounts = []
        facility_amounts = []
        for fac in facilities:
            amt = (fac.get('amount') or {}).get('value')
            if isinstance(amt, (int, float)) and not isinstance(amt, bool):
                all_amounts.append(float(amt))
                facility_amounts.append(float(amt))
            for comm in fac.get('lender_commitments', []):
                c_amt = comm.get('amount')
                if isinstance(c_amt, (int, float)) and not isinstance(c_amt, bool):
                    all_amounts.append(float(c_amt))
        if len(facility_amounts) >= 2:
            all_amounts.append(sum(facility_amounts))
        if not exp_nums:
            return {'fact_id': fact_id, 'field': field, 'status': 'unresolved', 'reason': 'No numeric facility amount in reference.'}
        hits = sum(1 for en in exp_nums if any(_num_close(en, ca) for ca in all_amounts))
        if hits == len(exp_nums):
            return {'fact_id': fact_id, 'field': field, 'status': 'match', 'reason': f'Matched {hits}/{len(exp_nums)} facility/commitment amounts.'}
        if hits > 0:
            return {'fact_id': fact_id, 'field': field, 'status': 'partial', 'reason': f'Matched {hits}/{len(exp_nums)} facility/commitment amounts.'}
        return {'fact_id': fact_id, 'field': field, 'status': 'missing', 'reason': 'Expected facility/commitment amount not found.'}

    if field.startswith(('interest.', 'fees.', 'interest_and_fees.')):
        interest_rows = result.get('interest', [])
        if _is_redacted_or_unknown(fact):
            # Redacted margin/rate: ensure extractor did not fabricate a supported numeric rate where none exists.
            supported_margins = [r.get('margin_rate') for r in interest_rows if r.get('margin_rate') is not None]
            supported_totals = [
                (r.get('total_rate') or {}).get('value')
                for r in interest_rows
                if (r.get('total_rate') or {}).get('status') == 'supported'
                and (r.get('total_rate') or {}).get('value') is not None
            ]
            if not supported_margins and not supported_totals:
                return {'fact_id': fact_id, 'field': field, 'status': 'match', 'reason': 'Redacted/unknown rate not fabricated.'}
            return {'fact_id': fact_id, 'field': field, 'status': 'partial', 'reason': 'Some numeric rates present; verify redacted margin manually.'}

        # Collect numeric rate candidates and text corpus from extracted interest records
        cand_rates: list[float] = []
        cand_texts: list[str] = []
        for row in interest_rows:
            for k in ('margin_rate', 'benchmark_floor_rate'):
                v = row.get(k)
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    cand_rates.append(float(v))
            tr_val = (row.get('total_rate') or {}).get('value')
            if isinstance(tr_val, (int, float)) and not isinstance(tr_val, bool):
                cand_rates.append(float(tr_val))
            calc = row.get('calculation') or {}
            for k in ('fixed_rate', 'benchmark_rate', 'margin_rate', 'benchmark_floor_rate'):
                v = calc.get(k)
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    cand_rates.append(float(v))
            for text_field in ('formula', 'conditions', 'pik_terms'):
                txt = row.get(text_field)
                if isinstance(txt, str) and txt:
                    cand_rates.extend(n for n in _extract_numbers(txt) if 0 <= n < 1.0)
            cand_texts.append(_norm_text(json.dumps(row, ensure_ascii=False)))
        joined_text = ' '.join(cand_texts)

        # Rate fractions in reference (values in (0, 1) or percentages parsed as fractions)
        exp_rates = [n for n in _extract_numbers(proposed) if 0 < n < 1.0]
        if exp_rates:
            rate_hits = sum(1 for er in exp_rates if any(_num_close(er, cr, rel=0.01, abs_tol=1e-4) for cr in cand_rates))
            if rate_hits == len(exp_rates):
                return {'fact_id': fact_id, 'field': field, 'status': 'match', 'reason': f'Matched {rate_hits}/{len(exp_rates)} numeric rate fractions.'}
            if rate_hits > 0:
                return {'fact_id': fact_id, 'field': field, 'status': 'partial', 'reason': f'Matched {rate_hits}/{len(exp_rates)} numeric rate fractions.'}
            # Check if represented in conditions/formula prose (e.g. step-up / pricing grid)
            pct_tokens = [f'{er * 100:.4g}' for er in exp_rates]
            if any(tok in joined_text for tok in pct_tokens):
                return {'fact_id': fact_id, 'field': field, 'status': 'partial', 'reason': 'Rate figure appears in extracted formula/conditions text.'}
            return {'fact_id': fact_id, 'field': field, 'status': 'missing', 'reason': 'Expected rate fraction not found in extracted interest/fee rows.'}

        # Textual interest terms (day_count, payment frequency, benchmark/formula)
        exp_text = _norm_text(json.dumps(proposed, ensure_ascii=False) if not isinstance(proposed, str) else proposed)
        tokens = [t for t in exp_text.split() if len(t) >= 3 and t not in {'the', 'and', 'for', 'with', 'per', 'from', 'that'}]
        if not tokens:
            return {'fact_id': fact_id, 'field': field, 'status': 'unresolved', 'reason': 'No matchable tokens in textual reference.'}
        token_hits = sum(1 for tok in tokens if tok in joined_text)
        ratio = token_hits / len(tokens)
        if ratio >= 0.7:
            return {'fact_id': fact_id, 'field': field, 'status': 'match', 'reason': f'Matched {token_hits}/{len(tokens)} key terms.'}
        if ratio >= 0.35:
            return {'fact_id': fact_id, 'field': field, 'status': 'partial', 'reason': f'Matched {token_hits}/{len(tokens)} key terms.'}
        return {'fact_id': fact_id, 'field': field, 'status': 'missing', 'reason': f'Only {token_hits}/{len(tokens)} key terms found.'}

    return {'fact_id': fact_id, 'field': field, 'status': 'unresolved', 'reason': f'Unhandled field family: {field}'}


def _latest_execution_stats(telemetry: dict | None) -> dict:
    if not telemetry:
        return {}
    by_exec = telemetry.get('by_execution_id') or {}
    if not by_exec:
        return {
            'request_count': telemetry.get('request_count', 0),
            'failed_requests': telemetry.get('failed_requests', 0),
            'retry_requests': telemetry.get('retry_requests', 0),
            'input_tokens': telemetry.get('input_tokens', 0),
            'output_tokens': telemetry.get('output_tokens', 0),
            'estimated_usd': (telemetry.get('known_cost_by_currency') or {}).get('USD', 0.0),
        }
    # Prefer the completed execution with the fewest failures / latest stats if multiple exist.
    candidates = list(by_exec.values())
    best = sorted(candidates, key=lambda s: (s.get('failed_requests', 0), -s.get('request_count', 0)))[0]
    return {
        'request_count': best.get('request_count', 0),
        'failed_requests': best.get('failed_requests', 0),
        'retry_requests': best.get('retry_requests', 0),
        'input_tokens': best.get('input_tokens', 0),
        'output_tokens': best.get('output_tokens', 0),
        'estimated_usd': (best.get('known_cost_by_currency') or {}).get('USD', 0.0),
        'cumulative_usd': (telemetry.get('known_cost_by_currency') or {}).get('USD', 0.0),
    }


def _find_definitions_count(doc_dir: Path) -> int | None:
    def_files = list((doc_dir / 'generated').rglob('document.definitions.json'))
    if not def_files:
        return None
    try:
        return json.loads(def_files[-1].read_text()).get('term_count')
    except Exception:
        return None


def score_golden_run(reference_path: Path, run_root: Path, *,
                     output_dir: Path | None = None) -> dict:
    """Score an isolated golden run strictly offline against the provisional reference."""
    reference = json.loads(Path(reference_path).read_text())
    doc_summaries = []
    all_fact_rows = []

    for ref_doc in reference.get('documents', []):
        doc_id = ref_doc['document_id']
        facts = ref_doc.get('facts', [])
        doc_dir = Path(run_root) / 'documents' / doc_id
        status_path = doc_dir / 'status.json'
        result_path = doc_dir / 'extraction.result.json'
        status_data = json.loads(status_path.read_text()) if status_path.is_file() else {'status': 'not_run'}
        completed = status_data.get('status') == 'completed' and result_path.is_file()
        result_data = json.loads(result_path.read_text()) if completed else None

        fact_rows = []
        for fact in facts:
            if not completed or result_data is None:
                row = {'fact_id': fact['fact_id'], 'field': fact['field'],
                       'status': 'pipeline_failed', 'reason': status_data.get('error_message') or status_data.get('status')}
            else:
                row = score_fact(fact, result_data)
            row['document_id'] = doc_id
            fact_rows.append(row)
            all_fact_rows.append(row)

        counts = Counter(r['status'] for r in fact_rows)
        assessed = sum(counts[k] for k in ('match', 'partial', 'missing', 'contradiction'))
        strict_agree = counts['match'] / assessed if assessed else None
        lenient_agree = (counts['match'] + counts['partial']) / assessed if assessed else None
        exec_stats = _latest_execution_stats(status_data.get('telemetry'))

        doc_summaries.append({
            'document_id': doc_id,
            'status': status_data.get('status', 'not_run'),
            'elapsed_seconds': status_data.get('elapsed_seconds'),
            'error_message': status_data.get('error_message'),
            'reference_facts': len(facts),
            'fact_counts': dict(counts),
            'assessed': assessed,
            'strict_agreement': strict_agree,
            'lenient_agreement': lenient_agree,
            'definitions_indexed': _find_definitions_count(doc_dir),
            'extraction_counts': status_data.get('extraction_counts'),
            'telemetry': exec_stats,
        })

    pooled_counts = Counter(r['status'] for r in all_fact_rows)
    pooled_assessed = sum(pooled_counts[k] for k in ('match', 'partial', 'missing', 'contradiction'))
    report = {
        'schema_version': 'provisional-extraction-scorer-v1',
        'reference_tier': 'provisional_ai_draft',
        'scoring_eligible_for_certified_gold': False,
        'completed_documents': sum(1 for d in doc_summaries if d['status'] == 'completed'),
        'total_documents': len(doc_summaries),
        'pooled': {
            'total_facts': len(all_fact_rows),
            'counts': dict(pooled_counts),
            'assessed': pooled_assessed,
            'strict_agreement': pooled_counts['match'] / pooled_assessed if pooled_assessed else None,
            'lenient_agreement': (pooled_counts['match'] + pooled_counts['partial']) / pooled_assessed if pooled_assessed else None,
        },
        'documents': doc_summaries,
        'facts': all_fact_rows,
    }

    if output_dir is not None:
        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True)
        (out / 'scores.json').write_text(json.dumps(report, indent=2, ensure_ascii=False))
        (out / 'report.md').write_text(render_markdown(report))
    return report


def render_markdown(report: dict) -> str:
    lines = [
        '# Offline Provisional Extraction Score Report',
        '',
        f"- **Reference tier:** `{report['reference_tier']}` (scoring_eligible_for_certified_gold=`false`)",
        f"- **Completed documents:** {report['completed_documents']}/{report['total_documents']}",
    ]
    pooled = report['pooled']
    if pooled['strict_agreement'] is not None:
        lines.append(
            f"- **Pooled provisional agreement ({pooled['assessed']} assessed facts):** "
            f"strict `{pooled['strict_agreement']*100:.1f}%` ({pooled['counts'].get('match', 0)} match), "
            f"match+partial `{pooled['lenient_agreement']*100:.1f}%` ({pooled['counts'].get('partial', 0)} partial), "
            f"{pooled['counts'].get('missing', 0)} missing, {pooled['counts'].get('pipeline_failed', 0)} pipeline_failed"
        )
    lines.extend([
        '',
        '| Doc | Status | Match | Partial | Missing | Defs (E1) | Parties | Fac | Int | Mat | Rep | Call | Cov | Sec | Defs/Rem | Cited | Est USD |',
        '| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |',
    ])
    for d in report['documents']:
        fc = d['fact_counts']
        ec = d.get('extraction_counts') or {}
        usd = (d.get('telemetry') or {}).get('estimated_usd')
        usd_str = f"{usd:.4f}" if isinstance(usd, (int, float)) else '-'
        lines.append(
            f"| {d['document_id']} | {d['status']} | {fc.get('match', 0)} | {fc.get('partial', 0)} | "
            f"{fc.get('missing', 0)} | {d['definitions_indexed'] if d['definitions_indexed'] is not None else '-'} | "
            f"{ec.get('parties', '-')} | {ec.get('facilities', '-')} | {ec.get('interest', '-')} | "
            f"{ec.get('maturity_terms', '-')} | {ec.get('repayment_terms', '-')} | {ec.get('call_protection', '-')} | "
            f"{ec.get('covenants', '-')} | {ec.get('guarantees_and_security', '-')} | "
            f"{ec.get('defaults_and_remedies', '-')} | {ec.get('source_evidence', '-')} | {usd_str} |"
        )
    return '\n'.join(lines) + '\n'


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Score a completed golden extraction run offline.')
    parser.add_argument('--reference', default='evaluations/ground_truth/extraction_drafts/2026-10-04/reference.draft.json')
    parser.add_argument('--run-root', required=True)
    parser.add_argument('--output-dir', default=None)
    args = parser.parse_args(argv)
    out = Path(args.output_dir) if args.output_dir else Path(args.run_root) / 'offline-evaluation'
    report = score_golden_run(Path(args.reference), Path(args.run_root), output_dir=out)
    print(render_markdown(report))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
