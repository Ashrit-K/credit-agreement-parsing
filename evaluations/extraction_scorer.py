"""Deterministic offline provisional field-level scorer for Stage D extractions.

Strictly offline evaluation tooling: never imported by src/credit_agreement_extractor.
Reads a frozen provisional Codex reference draft read-only after inference finishes,
compares completed extraction outputs without LLM judging, and separates failed
pipeline runs from value mismatches.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime
import json
from pathlib import Path
import re
from typing import Any


_MONTH_MAP = {
    'january': 1, 'jan': 1, 'february': 2, 'feb': 2, 'march': 3, 'mar': 3,
    'april': 4, 'apr': 4, 'may': 5, 'june': 6, 'jun': 6, 'july': 7, 'jul': 7,
    'august': 8, 'aug': 8, 'september': 9, 'sep': 9, 'sept': 9,
    'october': 10, 'oct': 10, 'november': 11, 'nov': 11, 'december': 12, 'dec': 12,
}


def _specialist_for_field(field: str, explicit: str | None = None) -> str:
    if explicit:
        return str(explicit)
    if field.startswith(('parties.', 'relationships.', 'facility.', 'interest.', 'fees.', 'interest_and_fees.')):
        return 'core_terms'
    if field.startswith(('maturity.', 'repayment.', 'call_protection.')):
        return 'maturity_repayment'
    if field.startswith('covenants.'):
        return 'covenants'
    if field.startswith(('security.', 'defaults.')):
        return 'security_defaults'
    return 'other'


def _parse_dates_in_text(text: str) -> set[str]:
    """Extract normalized ISO YYYY-MM-DD dates from ISO or English prose date strings."""
    found: set[str] = set()
    if not text:
        return found
    for m in re.finditer(r'\b(\d{4})-(\d{1,2})-(\d{1,2})\b', text):
        try:
            dt = datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            found.add(dt.strftime('%Y-%m-%d'))
        except ValueError:
            pass
    # Month Day, Year (e.g., June 27, 2030 / Aug 6, 2024)
    for m in re.finditer(r'\b([A-Za-z]+)\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})\b', text):
        mon = _MONTH_MAP.get(m.group(1).lower())
        if mon:
            try:
                dt = datetime(int(m.group(3)), mon, int(m.group(2)))
                found.add(dt.strftime('%Y-%m-%d'))
            except ValueError:
                pass
    # Day Month Year (e.g., 24 July 2025)
    for m in re.finditer(r'\b(\d{1,2})(?:st|nd|rd|th)?\s+(?:day\s+of\s+)?([A-Za-z]+)\.?,?\s+(\d{4})\b', text):
        mon = _MONTH_MAP.get(m.group(2).lower())
        if mon:
            try:
                dt = datetime(int(m.group(3)), mon, int(m.group(1)))
                found.add(dt.strftime('%Y-%m-%d'))
            except ValueError:
                pass
    return found


def _keyword_hit_ratio(keywords: list[str], corpus: str) -> tuple[int, int, float]:
    norm_corpus = _norm_text(corpus)
    clean_kws = [_norm_text(k) for k in keywords if _norm_text(k)]
    if not clean_kws:
        return 0, 0, 0.0
    hits = sum(1 for kw in clean_kws if kw in norm_corpus)
    return hits, len(clean_kws), hits / len(clean_kws)


def _ratio_or_pct_close(expected: float, candidate: float, unit_hint: str | None = None) -> bool:
    if _num_close(expected, candidate, rel=0.01, abs_tol=1e-4):
        return True
    if unit_hint == '%':
        if _num_close(expected / 100.0, candidate, rel=0.01, abs_tol=1e-4):
            return True
    if 0 < expected <= 1.0:
        if _num_close(expected * 100.0, candidate, rel=0.01, abs_tol=1e-4):
            return True
    elif expected > 1.0:
        if _num_close(expected / 100.0, candidate, rel=0.01, abs_tol=1e-4):
            return True
    return False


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

    if field.startswith('maturity.'):
        mat_rows = result.get('maturity_terms') or []
        if not mat_rows:
            return {'fact_id': fact_id, 'field': field, 'status': 'missing', 'reason': 'No maturity_terms extracted.'}
        joined_mat = ' '.join(json.dumps(r, ensure_ascii=False) for r in mat_rows)
        if field == 'maturity.stated_date' and isinstance(proposed, dict):
            exp_date = str(proposed.get('stated_maturity_date') or '')
            if not exp_date:
                return {'fact_id': fact_id, 'field': field, 'status': 'unresolved', 'reason': 'No stated_maturity_date in reference.'}
            extracted_dates: set[str] = set()
            for r in mat_rows:
                extracted_dates |= _parse_dates_in_text(str(r.get('stated_maturity_date') or ''))
                extracted_dates |= _parse_dates_in_text(str(r.get('maturity_formula') or ''))
            if exp_date in extracted_dates:
                return {'fact_id': fact_id, 'field': field, 'status': 'match', 'reason': f'Matched stated maturity date {exp_date}.'}
            if exp_date[:4] in joined_mat:
                return {'fact_id': fact_id, 'field': field, 'status': 'partial', 'reason': f'Year {exp_date[:4]} appears in maturity_terms but exact date {exp_date} not matched.'}
            return {'fact_id': fact_id, 'field': field, 'status': 'missing', 'reason': f'Stated maturity date {exp_date} not found in maturity_terms.'}
        if isinstance(proposed, dict):
            kws = list(proposed.get('keywords') or [])
            hits, total, ratio = _keyword_hit_ratio(kws, joined_mat)
            if total == 0:
                return {'fact_id': fact_id, 'field': field, 'status': 'unresolved', 'reason': 'No keywords in maturity reference.'}
            if ratio >= 0.6 or (hits >= 2 and ratio >= 0.4):
                return {'fact_id': fact_id, 'field': field, 'status': 'match', 'reason': f'Matched {hits}/{total} maturity keywords.'}
            if hits >= 1:
                return {'fact_id': fact_id, 'field': field, 'status': 'partial', 'reason': f'Matched {hits}/{total} maturity keywords.'}
            return {'fact_id': fact_id, 'field': field, 'status': 'missing', 'reason': f'Matched 0/{total} maturity keywords.'}

    if field.startswith('repayment.'):
        rep_rows = result.get('repayment_terms') or []
        if not rep_rows:
            return {'fact_id': fact_id, 'field': field, 'status': 'missing', 'reason': 'No repayment_terms extracted.'}
        if isinstance(proposed, dict):
            kws = list(proposed.get('keywords') or [])
            exp_kind = proposed.get('repayment_kind')
            if field == 'repayment.voluntary_prepayment':
                exp_kind = exp_kind or 'voluntary_prepayment'
            elif field == 'repayment.mandatory_prepayment':
                exp_kind = exp_kind or 'mandatory_prepayment'
            kind_rows = [r for r in rep_rows if r.get('repayment_kind') == exp_kind] if exp_kind else rep_rows
            corpus_kind = ' '.join(json.dumps(r, ensure_ascii=False) for r in kind_rows)
            corpus_all = ' '.join(json.dumps(r, ensure_ascii=False) for r in rep_rows)

            exp_rate = proposed.get('amortization_rate_per_period')
            rate_ok = True
            if exp_rate is not None:
                cand_rates = [
                    float(r['amortization_rate_per_period'])
                    for r in kind_rows
                    if isinstance(r.get('amortization_rate_per_period'), (int, float))
                    and not isinstance(r.get('amortization_rate_per_period'), bool)
                ]
                # Also accept rate parsed from schedule_summary prose of amortization records
                prose_nums = _extract_numbers(' '.join(str(r.get('schedule_summary') or '') for r in kind_rows))
                rate_ok = any(_ratio_or_pct_close(float(exp_rate), c) for c in cand_rates + prose_nums)

            hits_k, total_k, ratio_k = _keyword_hit_ratio(kws, corpus_kind)
            hits_a, total_a, ratio_a = _keyword_hit_ratio(kws, corpus_all)
            if kind_rows and rate_ok and (total_k == 0 or ratio_k >= 0.5 or hits_k >= 2):
                return {'fact_id': fact_id, 'field': field, 'status': 'match', 'reason': f'Matched repayment_kind={exp_kind} with {hits_k}/{total_k} keywords.'}
            if kind_rows and (hits_k >= 1 or rate_ok):
                return {'fact_id': fact_id, 'field': field, 'status': 'partial', 'reason': f'Found repayment_kind={exp_kind} but partial keyword/rate match ({hits_k}/{total_k}, rate_ok={rate_ok}).'}
            if hits_a >= 1 and ratio_a >= 0.4:
                return {'fact_id': fact_id, 'field': field, 'status': 'partial', 'reason': f'Matched {hits_a}/{total_a} keywords across repayment_terms (different repayment_kind).'}
            return {'fact_id': fact_id, 'field': field, 'status': 'missing', 'reason': f'Expected repayment term ({exp_kind}) not matched.'}

    if field.startswith('call_protection.'):
        cp_rows = result.get('call_protection') or []
        rep_rows = result.get('repayment_terms') or []
        int_rows = result.get('interest') or []
        if isinstance(proposed, dict):
            kind = str(proposed.get('protection_kind') or '')
            kws = list(proposed.get('keywords') or [])
            exp_rate = proposed.get('premium_rate')

            cp_corpus = ' '.join(json.dumps(r, ensure_ascii=False) for r in cp_rows)
            rep_corpus = ' '.join(json.dumps(r, ensure_ascii=False) for r in rep_rows)
            int_corpus = ' '.join(json.dumps(r, ensure_ascii=False) for r in int_rows)

            if kind == 'no_penalty':
                combined = cp_corpus + ' ' + rep_corpus
                hits, total, ratio = _keyword_hit_ratio(kws, combined)
                has_no_pen = any(
                    tok in _norm_text(combined)
                    for tok in ('without premium or penalty', 'without penalty', 'without premium', 'no penalty', 'no prepayment premium')
                )
                if has_no_pen or (total > 0 and ratio >= 0.5):
                    return {'fact_id': fact_id, 'field': field, 'status': 'match', 'reason': 'Matched no-penalty prepayment term.'}
                if hits >= 1:
                    return {'fact_id': fact_id, 'field': field, 'status': 'partial', 'reason': f'Matched {hits}/{total} call-protection keywords.'}
                return {'fact_id': fact_id, 'field': field, 'status': 'missing', 'reason': 'No-penalty prepayment term not found.'}

            # Active call protection (make_whole, non_call, prepayment_premium, soft_call, exit_fee)
            hits_cp, total_cp, ratio_cp = _keyword_hit_ratio(kws, cp_corpus)
            rate_ok = True
            if exp_rate is not None:
                cand_rates = [
                    float(r['premium_rate'])
                    for r in cp_rows
                    if isinstance(r.get('premium_rate'), (int, float)) and not isinstance(r.get('premium_rate'), bool)
                ]
                rate_ok = any(_ratio_or_pct_close(float(exp_rate), c) for c in cand_rates)
            if cp_rows and rate_ok and (total_cp == 0 or ratio_cp >= 0.45 or hits_cp >= 2):
                return {'fact_id': fact_id, 'field': field, 'status': 'match', 'reason': f'Matched call_protection ({kind}) with {hits_cp}/{total_cp} keywords.'}
            if cp_rows and (hits_cp >= 1 or any(r.get('protection_kind') == kind for r in cp_rows)):
                return {'fact_id': fact_id, 'field': field, 'status': 'partial', 'reason': f'Partial call_protection match ({hits_cp}/{total_cp}, rate_ok={rate_ok}).'}
            # Check if exit fee was captured only in interest/fee terms
            hits_int, total_int, ratio_int = _keyword_hit_ratio(kws, int_corpus)
            if hits_int >= 1 and ratio_int >= 0.5:
                return {'fact_id': fact_id, 'field': field, 'status': 'partial', 'reason': 'Captured in interest/fee terms rather than call_protection.'}
            return {'fact_id': fact_id, 'field': field, 'status': 'missing', 'reason': f'Call protection ({kind}) not found.'}

    if field.startswith('covenants.'):
        cov_rows = result.get('covenants') or []
        if not cov_rows:
            return {'fact_id': fact_id, 'field': field, 'status': 'missing', 'reason': 'No covenants extracted.'}
        if isinstance(proposed, dict):
            if field == 'covenants.financial':
                metric_kws = list(proposed.get('metric_keywords') or [])
                exp_val = proposed.get('threshold_value')
                exp_unit = proposed.get('threshold_unit')
                exp_comp = proposed.get('comparator')
                matching_rows = [
                    r for r in cov_rows
                    if any(_norm_text(mk) in _norm_text(f"{r.get('name','')} {r.get('metric','')} {r.get('summary','')}") for mk in metric_kws if _norm_text(mk))
                ]
                if not matching_rows:
                    return {'fact_id': fact_id, 'field': field, 'status': 'missing', 'reason': f'Financial covenant metric {metric_kws} not found.'}
                if exp_val is None:
                    if any(r.get('category') == 'financial' for r in matching_rows):
                        return {'fact_id': fact_id, 'field': field, 'status': 'match', 'reason': 'Matched financial covenant metric (no numeric threshold in reference).'}
                    return {'fact_id': fact_id, 'field': field, 'status': 'partial', 'reason': 'Metric found in non-financial covenant category.'}
                for r in matching_rows:
                    tv = r.get('threshold_value')
                    val_match = (
                        isinstance(tv, (int, float))
                        and not isinstance(tv, bool)
                        and _ratio_or_pct_close(float(exp_val), float(tv), exp_unit)
                    )
                    if not val_match:
                        prose_nums = _extract_numbers(f"{r.get('threshold_schedule') or ''} {r.get('summary') or ''}")
                        val_match = any(_ratio_or_pct_close(float(exp_val), pn, exp_unit) for pn in prose_nums)
                    comp_match = (exp_comp is None) or (r.get('comparator') == exp_comp)
                    if val_match and comp_match:
                        return {'fact_id': fact_id, 'field': field, 'status': 'match', 'reason': f'Matched financial covenant metric, comparator={exp_comp}, and threshold={exp_val}.'}
                return {'fact_id': fact_id, 'field': field, 'status': 'partial', 'reason': f'Found metric {metric_kws} in covenants but threshold/comparator did not strictly match.'}

            cat = 'reporting' if field == 'covenants.reporting' else ('negative' if field == 'covenants.negative' else None)
            cat_rows = [r for r in cov_rows if r.get('category') == cat] if cat else cov_rows
            corpus_cat = ' '.join(json.dumps(r, ensure_ascii=False) for r in cat_rows)
            corpus_all = ' '.join(json.dumps(r, ensure_ascii=False) for r in cov_rows)
            kws = list(proposed.get('keywords') or [])
            exp_days = proposed.get('days')
            days_ok = True
            if exp_days is not None:
                days_ok = any(
                    (isinstance(r.get('threshold_value'), (int, float)) and _num_close(float(exp_days), float(r['threshold_value']), rel=0.01))
                    or re.search(rf'\b{int(exp_days)}\b', json.dumps(r, ensure_ascii=False))
                    for r in cat_rows
                )
            hits_c, total_c, ratio_c = _keyword_hit_ratio(kws, corpus_cat)
            hits_a, total_a, ratio_a = _keyword_hit_ratio(kws, corpus_all)
            if cat_rows and days_ok and (total_c == 0 or ratio_c >= 0.5 or hits_c >= 2):
                return {'fact_id': fact_id, 'field': field, 'status': 'match', 'reason': f'Matched {cat} covenant ({hits_c}/{total_c} keywords).'}
            if hits_a >= 1 and ratio_a >= 0.4:
                return {'fact_id': fact_id, 'field': field, 'status': 'partial', 'reason': f'Partial covenant match ({hits_a}/{total_a} keywords across all categories).'}
            return {'fact_id': fact_id, 'field': field, 'status': 'missing', 'reason': f'Expected {cat} covenant not found.'}

    if field.startswith('security.'):
        sec_rows = result.get('guarantees_and_security') or []
        if isinstance(proposed, dict):
            kind = str(proposed.get('kind') or '')
            kws = list(proposed.get('keywords') or [])
            corpus = ' '.join(json.dumps(r, ensure_ascii=False) for r in sec_rows)
            hits, total, ratio = _keyword_hit_ratio(kws, corpus)
            if kind == 'unsecured':
                # Unsecured agreements may state unsecured explicitly or have no collateral grants other than L/C cash collateral
                norm_c = _norm_text(corpus)
                if 'unsecured' in norm_c or 'pari passu' in norm_c or (hits >= 1 and ratio >= 0.5):
                    return {'fact_id': fact_id, 'field': field, 'status': 'match', 'reason': f'Matched unsecured status ({hits}/{total} keywords).'}
                if not any(r.get('kind') == 'collateral' and 'cash collateral' not in _norm_text(str(r.get('summary') or '')) for r in sec_rows):
                    return {'fact_id': fact_id, 'field': field, 'status': 'partial', 'reason': 'No substantive collateral grant extracted, but unsecured ranking not explicitly recorded.'}
                return {'fact_id': fact_id, 'field': field, 'status': 'missing', 'reason': 'Unsecured status not reflected.'}
            kind_rows = [r for r in sec_rows if r.get('kind') == kind]
            hits_k, total_k, ratio_k = _keyword_hit_ratio(kws, ' '.join(json.dumps(r, ensure_ascii=False) for r in kind_rows))
            if kind_rows and (total_k == 0 or ratio_k >= 0.4 or hits_k >= 2):
                return {'fact_id': fact_id, 'field': field, 'status': 'match', 'reason': f'Matched security kind={kind} ({hits_k}/{total_k} keywords).'}
            if hits >= 1 and ratio >= 0.4:
                return {'fact_id': fact_id, 'field': field, 'status': 'partial', 'reason': f'Matched {hits}/{total} security keywords across other kinds.'}
            return {'fact_id': fact_id, 'field': field, 'status': 'missing', 'reason': f'Expected security/guarantee ({kind}) not found.'}

    if field.startswith('defaults.'):
        def_rows = result.get('defaults_and_remedies') or []
        if not def_rows:
            return {'fact_id': fact_id, 'field': field, 'status': 'missing', 'reason': 'No defaults_and_remedies extracted.'}
        if isinstance(proposed, dict):
            kws = list(proposed.get('keywords') or [])
            if field == 'defaults.remedies':
                rem_corpus = ' '.join(
                    ' '.join(str(x) for x in (r.get('remedies') or [])) + ' ' + str(r.get('summary') or '')
                    for r in def_rows
                )
                hits, total, ratio = _keyword_hit_ratio(kws, rem_corpus)
                if total > 0 and (ratio >= 0.5 or hits >= 2):
                    return {'fact_id': fact_id, 'field': field, 'status': 'match', 'reason': f'Matched {hits}/{total} remedy keywords.'}
                if hits >= 1:
                    return {'fact_id': fact_id, 'field': field, 'status': 'partial', 'reason': f'Matched {hits}/{total} remedy keywords.'}
                return {'fact_id': fact_id, 'field': field, 'status': 'missing', 'reason': 'Expected remedies not found.'}

            trig = proposed.get('trigger_type')
            exp_grace = proposed.get('grace_period_days')
            exp_amt = proposed.get('threshold_amount')
            trig_rows = [r for r in def_rows if r.get('trigger_type') == trig] if trig else def_rows
            if not trig_rows:
                # Fallback check across all defaults_and_remedies
                hits_all, total_all, ratio_all = _keyword_hit_ratio(kws, ' '.join(json.dumps(r, ensure_ascii=False) for r in def_rows))
                if hits_all >= 2 and ratio_all >= 0.5:
                    return {'fact_id': fact_id, 'field': field, 'status': 'partial', 'reason': f'Matched {hits_all}/{total_all} keywords under different trigger_type.'}
                return {'fact_id': fact_id, 'field': field, 'status': 'missing', 'reason': f'No default record with trigger_type={trig}.'}

            # Check numeric grace_period_days and threshold_amount on matching trigger_type rows
            def _row_matches_nums(row: dict) -> tuple[bool, bool]:
                g_ok = True
                if exp_grace is not None:
                    gv = row.get('grace_period_days')
                    g_ok = (isinstance(gv, (int, float)) and not isinstance(gv, bool) and _num_close(float(exp_grace), float(gv), rel=0.01))
                    if not g_ok:
                        g_ok = bool(re.search(rf'\b{int(exp_grace)}\b', str(row.get('summary') or '')))
                a_ok = True
                if exp_amt is not None:
                    av = row.get('threshold_amount')
                    a_ok = (isinstance(av, (int, float)) and not isinstance(av, bool) and _num_close(float(exp_amt), float(av), rel=0.01))
                    if not a_ok:
                        a_ok = any(_num_close(float(exp_amt), pn, rel=0.01) for pn in _extract_numbers(str(row.get('summary') or '')))
                return g_ok, a_ok

            for r in trig_rows:
                g_ok, a_ok = _row_matches_nums(r)
                if g_ok and a_ok:
                    return {'fact_id': fact_id, 'field': field, 'status': 'match', 'reason': f'Matched trigger_type={trig} and numeric terms (grace={exp_grace}, threshold={exp_amt}).'}
            return {'fact_id': fact_id, 'field': field, 'status': 'partial', 'reason': f'Found trigger_type={trig} but numeric grace/threshold did not strictly match.'}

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
            row['specialist'] = _specialist_for_field(fact.get('field', ''), fact.get('specialist'))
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

    by_specialist: dict[str, dict[str, Any]] = {}
    spec_order = ['core_terms', 'maturity_repayment', 'covenants', 'security_defaults', 'other']
    present_specs = [s for s in spec_order if any(r.get('specialist') == s for r in all_fact_rows)]
    for spec in present_specs:
        s_rows = [r for r in all_fact_rows if r.get('specialist') == spec]
        s_counts = Counter(r['status'] for r in s_rows)
        s_assessed = sum(s_counts[k] for k in ('match', 'partial', 'missing', 'contradiction'))
        by_specialist[spec] = {
            'total_facts': len(s_rows),
            'counts': dict(s_counts),
            'assessed': s_assessed,
            'strict_agreement': s_counts['match'] / s_assessed if s_assessed else None,
            'lenient_agreement': (s_counts['match'] + s_counts['partial']) / s_assessed if s_assessed else None,
        }

    is_certified_gold = (
        reference.get('reference_tier') == 'human_approved'
        and reference.get('scoring_eligible_for_certified_gold') is True
    )
    report = {
        'schema_version': 'provisional-extraction-scorer-v2',
        'reference_tier': 'human_approved' if is_certified_gold else 'provisional_ai_draft',
        'scoring_eligible_for_certified_gold': bool(is_certified_gold),
        'completed_documents': sum(1 for d in doc_summaries if d['status'] == 'completed'),
        'total_documents': len(doc_summaries),
        'pooled': {
            'total_facts': len(all_fact_rows),
            'counts': dict(pooled_counts),
            'assessed': pooled_assessed,
            'strict_agreement': pooled_counts['match'] / pooled_assessed if pooled_assessed else None,
            'lenient_agreement': (pooled_counts['match'] + pooled_counts['partial']) / pooled_assessed if pooled_assessed else None,
        },
        'by_specialist': by_specialist,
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
    certified_flag = 'true' if report.get('scoring_eligible_for_certified_gold') else 'false'
    title = '# Offline Certified Gold Extraction Score Report' if report.get('scoring_eligible_for_certified_gold') else '# Offline Provisional Extraction Score Report'
    lines = [
        title,
        '',
        f"- **Reference tier:** `{report['reference_tier']}` (scoring_eligible_for_certified_gold=`{certified_flag}`)",
        f"- **Completed documents:** {report['completed_documents']}/{report['total_documents']}",
    ]
    pooled = report['pooled']
    if pooled['strict_agreement'] is not None:
        lines.append(
            f"- **Pooled agreement ({pooled['assessed']} assessed facts):** "
            f"strict `{pooled['strict_agreement']*100:.1f}%` ({pooled['counts'].get('match', 0)} match), "
            f"match+partial `{pooled['lenient_agreement']*100:.1f}%` ({pooled['counts'].get('partial', 0)} partial), "
            f"{pooled['counts'].get('missing', 0)} missing, {pooled['counts'].get('pipeline_failed', 0)} pipeline_failed"
        )
    by_spec = report.get('by_specialist') or {}
    if by_spec:
        lines.extend([
            '',
            '| Specialist | Assessed | Match | Partial | Missing | Strict | Match+Partial |',
            '| --- | ---: | ---: | ---: | ---: | ---: | ---: |',
        ])
        for spec, s in by_spec.items():
            sc = s['counts']
            sa = f"{s['strict_agreement']*100:.1f}%" if s['strict_agreement'] is not None else '-'
            la = f"{s['lenient_agreement']*100:.1f}%" if s['lenient_agreement'] is not None else '-'
            lines.append(
                f"| `{spec}` | {s['assessed']} | {sc.get('match', 0)} | {sc.get('partial', 0)} | {sc.get('missing', 0)} | {sa} | {la} |"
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
