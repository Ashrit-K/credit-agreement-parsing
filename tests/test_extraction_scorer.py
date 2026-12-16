"""Unit tests for the offline provisional extraction scorer."""
from __future__ import annotations

import json
from evaluations.extraction_scorer import score_fact, score_golden_run


def _sample_result():
    return {
        'parties': [
            {'party_id': 'p1', 'name': 'Amerigo Resources Ltd.', 'roles': ['borrower']},
            {'party_id': 'p2', 'name': 'Kestrel Holdings Ltd.', 'roles': ['lender']},
            {'party_id': 'p3', 'name': 'Amerigo Banking Corporation', 'roles': []},
        ],
        'relationships': [
            {'parent_party_id': 'p1', 'child_party_id': 'p3'},
        ],
        'facilities': [{
            'facility_id': 'f1', 'type': 'revolving', 'currency': 'USD',
            'amount': {'value': 13_000_000, 'kind': 'commitment', 'status': 'supported'},
            'lender_commitments': [{'lender_party_id': 'p2', 'amount': 6_600_000, 'status': 'supported'}],
        }],
        'interest': [{
            'facility_id': 'f1', 'term_kind': 'interest', 'rate_period': 'per_month',
            'rate_type': 'fixed', 'margin_rate': None, 'benchmark_floor_rate': None,
            'total_rate': {'value': 0.015, 'status': 'supported', 'missing_inputs': []},
            'payment_frequency': 'semi-annually in arrears', 'day_count': 'actual/month',
        }],
    }


def test_score_fact_matches_parties_relationships_facilities_and_interest():
    res = _sample_result()
    assert score_fact({'fact_id': 'F1', 'field': 'parties.borrower', 'proposed_value': 'Amerigo Resources Ltd.'}, res)['status'] == 'match'
    assert score_fact({'fact_id': 'F2', 'field': 'relationships.subsidiary', 'proposed_value': {'parent': 'Amerigo Resources Ltd.', 'child': 'Amerigo Banking Corporation'}}, res)['status'] == 'match'
    assert score_fact({'fact_id': 'F3', 'field': 'facility.commitment', 'proposed_value': {'amount': 13_000_000, 'currency': 'USD'}}, res)['status'] == 'match'
    assert score_fact({'fact_id': 'F4', 'field': 'facility.lender_commitment.Kestrel', 'proposed_value': 6_600_000}, res)['status'] == 'match'
    assert score_fact({'fact_id': 'F5', 'field': 'interest.fixed_rate', 'proposed_value': '1.5% per month'}, res)['status'] == 'match'
    assert score_fact({'fact_id': 'F6', 'field': 'interest.payment', 'proposed_value': 'Semi-annually in arrears'}, res)['status'] == 'match'
    assert score_fact({'fact_id': 'F7', 'field': 'parties.administrative_agent', 'proposed_value': 'Missing Bank N.A.'}, res)['status'] == 'missing'


def test_redacted_rate_not_fabricated_and_pipeline_failed_separated(tmp_path):
    redacted_res = {'parties': [], 'relationships': [], 'facilities': [],
                    'interest': [{'margin_rate': None, 'total_rate': {'value': None, 'status': 'missing'}}]}
    assert score_fact({'fact_id': 'R1', 'field': 'interest.A.margin',
                       'value_status': 'proposed_unknown_redacted', 'proposed_value': 'redacted'},
                      redacted_res)['status'] == 'match'

    ref = {'documents': [
        {'document_id': '011', 'facts': [{'fact_id': '011-F1', 'field': 'parties.borrower', 'proposed_value': 'Amerigo Resources Ltd.'}]},
        {'document_id': '002', 'facts': [{'fact_id': '002-F1', 'field': 'parties.borrower', 'proposed_value': 'Informa PLC'}]},
    ]}
    ref_path = tmp_path / 'ref.json'
    ref_path.write_text(json.dumps(ref))

    run_root = tmp_path / 'run'
    d11 = run_root / 'documents/011'
    d11.mkdir(parents=True)
    (d11 / 'status.json').write_text(json.dumps({'status': 'completed', 'extraction_counts': {'parties': 3}}))
    (d11 / 'extraction.result.json').write_text(json.dumps(_sample_result()))

    d02 = run_root / 'documents/002'
    d02.mkdir(parents=True)
    (d02 / 'status.json').write_text(json.dumps({'status': 'failed', 'error_message': 'boom'}))

    out_dir = tmp_path / 'out'
    report = score_golden_run(ref_path, run_root, output_dir=out_dir)
    assert report['completed_documents'] == 1 and report['total_documents'] == 2
    assert report['pooled']['counts']['match'] == 1
    assert report['pooled']['counts']['pipeline_failed'] == 1
    assert report['pooled']['strict_agreement'] == 1.0
    assert (out_dir / 'scores.json').is_file() and (out_dir / 'report.md').is_file()


def test_multi_tranche_sum_and_bps_pricing_grid_match():
    res = {
        'parties': [], 'relationships': [],
        'facilities': [
            {'facility_id': 'f1', 'amount': {'value': 25_000_000, 'status': 'supported'}, 'lender_commitments': []},
            {'facility_id': 'f2', 'amount': {'value': 25_000_000, 'status': 'supported'}, 'lender_commitments': []},
        ],
        'interest': [{
            'facility_id': 'f2', 'margin_rate': None, 'benchmark_floor_rate': 0.0,
            'formula': 'Term SOFR + 0.10%, floored at 0%.',
            'conditions': 'Margin grid: >=350% = 130 bps; 325-350% = 180 bps; <325% = 215 bps.',
            'total_rate': {'value': None, 'status': 'missing_inputs'},
        }],
    }
    assert score_fact({'fact_id': 'T1', 'field': 'facility.total_loan_amount', 'proposed_value': 'USD 50 million'}, res)['status'] == 'match'
    assert score_fact({'fact_id': 'T2', 'field': 'interest.floating_margin_grid', 'proposed_value': '1.30%, 1.80%, 2.15%'}, res)['status'] == 'match'
    assert score_fact({'fact_id': 'T3', 'field': 'interest.SOFR_adjustment_and_floor', 'proposed_value': '0.10% adjustment'}, res)['status'] == 'match'
