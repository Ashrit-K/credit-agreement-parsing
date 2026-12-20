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


def _full_v2_sample_result():
    return {
        **_sample_result(),
        'maturity_terms': [
            {
                'facility_id': 'f1',
                'stated_maturity_date': 'June 27, 2030',
                'maturity_formula': 'June 27, 2030, subject to two 1-year extension options',
                'extension_options': 'Company may request one or two years extension from Anniversary Date',
                'termination_rights': None,
                'status': 'supported',
            },
        ],
        'repayment_terms': [
            {
                'facility_id': 'f1',
                'repayment_kind': 'amortization',
                'schedule_summary': 'Quarterly amortization of 0.25% (1/4 of 1%) starting September 2015',
                'amortization_rate_per_period': 0.0025,
                'amortization_period': 'quarterly',
                'mandatory_prepayment_triggers': [],
                'status': 'supported',
            },
            {
                'facility_id': 'f1',
                'repayment_kind': 'voluntary_prepayment',
                'schedule_summary': 'Borrower may prepay at any time without premium or penalty on 3 Business Days notice.',
                'amortization_rate_per_period': None,
                'amortization_period': None,
                'mandatory_prepayment_triggers': [],
                'status': 'supported',
            },
            {
                'facility_id': 'f1',
                'repayment_kind': 'mandatory_prepayment',
                'schedule_summary': 'Mandatory prepayment from 100% of Net Cash Proceeds of Asset Sales and Excess Cash Flow.',
                'amortization_rate_per_period': None,
                'amortization_period': None,
                'mandatory_prepayment_triggers': ['Asset Sales', 'Excess Cash Flow'],
                'status': 'supported',
            },
        ],
        'call_protection': [
            {
                'facility_id': 'f1',
                'protection_kind': 'exit_fee',
                'premium_rate': 0.05,
                'step_down_schedule': None,
                'window_description': 'Final Payment equal to 5.00% of original principal payable on maturity or prepayment.',
                'applies_to_triggers': ['Maturity Date', 'prepayment'],
                'status': 'supported',
            },
        ],
        'covenants': [
            {
                'covenant_id': 'c1',
                'category': 'financial',
                'name': 'Total Senior Secured Leverage Ratio',
                'metric': 'Total Senior Secured Leverage Ratio',
                'comparator': 'max',
                'threshold_value': 5.85,
                'threshold_unit': 'x',
                'testing_frequency': 'quarterly',
                'summary': 'Total Senior Secured Leverage Ratio shall not exceed 5.85:1.00 tested quarterly.',
                'status': 'supported',
            },
            {
                'covenant_id': 'c2',
                'category': 'financial',
                'name': 'Group RAR',
                'metric': 'Group RAR',
                'comparator': 'max',
                'threshold_value': 0.90,
                'threshold_unit': 'fraction',
                'testing_frequency': 'semi-annually',
                'summary': 'Group RAR shall not exceed 90%.',
                'status': 'supported',
            },
            {
                'covenant_id': 'c3',
                'category': 'reporting',
                'name': 'Annual Audited Financial Statements',
                'metric': None,
                'comparator': 'requirement',
                'threshold_value': 90.0,
                'threshold_unit': 'days',
                'testing_frequency': 'annually',
                'summary': 'Deliver audited annual financial statements within 90 days after fiscal year-end.',
                'status': 'supported',
            },
            {
                'covenant_id': 'c4',
                'category': 'negative',
                'name': 'Limitation on Liens',
                'metric': None,
                'comparator': 'prohibition',
                'threshold_value': None,
                'threshold_unit': None,
                'testing_frequency': 'ongoing',
                'summary': 'Borrower shall not create or suffer any Lien except Permitted Liens.',
                'status': 'supported',
            },
        ],
        'guarantees_and_security': [
            {
                'kind': 'collateral',
                'provider_party_ids': ['p1'],
                'provider_names': ['Borrower'],
                'collateral_scope': 'First-priority security interest in personal property Collateral',
                'lien_priority': 'first-priority',
                'summary': 'Secured by first-priority lien on personal property Collateral under Security Agreement.',
                'status': 'supported',
            },
        ],
        'defaults_and_remedies': [
            {
                'trigger_type': 'payment_default',
                'grace_period_days': 5.0,
                'threshold_amount': None,
                'threshold_currency': None,
                'remedies': ['Required Lenders may accelerate Loans and terminate Commitments immediately due and payable'],
                'summary': 'Failure to pay principal when due or interest/fees within 5 Business Days.',
                'status': 'supported',
            },
            {
                'trigger_type': 'cross_default',
                'grace_period_days': None,
                'threshold_amount': 15_000_000.0,
                'threshold_currency': 'USD',
                'remedies': ['Acceleration'],
                'summary': 'Cross-default on Indebtedness of at least $15,000,000.',
                'status': 'supported',
            },
            {
                'trigger_type': 'judgment',
                'grace_period_days': 30.0,
                'threshold_amount': 250_000.0,
                'threshold_currency': 'USD',
                'remedies': ['Acceleration'],
                'summary': 'Undischarged money judgment exceeding $250,000 for 30 days.',
                'status': 'supported',
            },
        ],
    }


def test_score_fact_v2_maturity_repayment_call_covenants_security_defaults():
    res = _full_v2_sample_result()
    assert score_fact({
        'fact_id': 'V1', 'specialist': 'maturity_repayment', 'field': 'maturity.stated_date',
        'proposed_value': {'stated_maturity_date': '2030-06-27', 'facility_hint': 'Revolver'},
    }, res)['status'] == 'match'
    assert score_fact({
        'fact_id': 'V2', 'specialist': 'maturity_repayment', 'field': 'maturity.extension_option',
        'proposed_value': {'keywords': ['one or two years', 'extension', 'anniversary'], 'description': '1-2 yr extension'},
    }, res)['status'] == 'match'
    assert score_fact({
        'fact_id': 'V3', 'specialist': 'maturity_repayment', 'field': 'repayment.schedule',
        'proposed_value': {'repayment_kind': 'amortization', 'amortization_rate_per_period': 0.0025, 'amortization_period': 'quarterly', 'keywords': ['quarterly', '0.25%']},
    }, res)['status'] == 'match'
    assert score_fact({
        'fact_id': 'V4', 'specialist': 'maturity_repayment', 'field': 'repayment.mandatory_prepayment',
        'proposed_value': {'keywords': ['asset sales', 'excess cash flow', '100%']},
    }, res)['status'] == 'match'
    assert score_fact({
        'fact_id': 'V5', 'specialist': 'maturity_repayment', 'field': 'call_protection.term',
        'proposed_value': {'protection_kind': 'exit_fee', 'premium_rate': 0.05, 'keywords': ['final payment', '5.00%']},
    }, res)['status'] == 'match'
    assert score_fact({
        'fact_id': 'V6', 'specialist': 'maturity_repayment', 'field': 'call_protection.term',
        'proposed_value': {'protection_kind': 'no_penalty', 'premium_rate': 0.0, 'keywords': ['without premium or penalty']},
    }, res)['status'] == 'match'
    assert score_fact({
        'fact_id': 'V7', 'specialist': 'covenants', 'field': 'covenants.financial',
        'proposed_value': {'name': 'Leverage', 'metric_keywords': ['senior secured leverage'], 'comparator': 'max', 'threshold_value': 5.85, 'threshold_unit': 'x'},
    }, res)['status'] == 'match'
    # Percent vs fraction normalization (90.0% vs 0.90)
    assert score_fact({
        'fact_id': 'V8', 'specialist': 'covenants', 'field': 'covenants.financial',
        'proposed_value': {'name': 'Group RAR', 'metric_keywords': ['group rar'], 'comparator': 'max', 'threshold_value': 90.0, 'threshold_unit': '%'},
    }, res)['status'] == 'match'
    assert score_fact({
        'fact_id': 'V9', 'specialist': 'covenants', 'field': 'covenants.reporting',
        'proposed_value': {'keywords': ['90 days', 'audited', 'financial statements'], 'days': 90},
    }, res)['status'] == 'match'
    assert score_fact({
        'fact_id': 'V10', 'specialist': 'covenants', 'field': 'covenants.negative',
        'proposed_value': {'keywords': ['lien', 'permitted liens']},
    }, res)['status'] == 'match'
    assert score_fact({
        'fact_id': 'V11', 'specialist': 'security_defaults', 'field': 'security.status',
        'proposed_value': {'kind': 'collateral', 'keywords': ['first-priority', 'personal property', 'collateral']},
    }, res)['status'] == 'match'
    assert score_fact({
        'fact_id': 'V12', 'specialist': 'security_defaults', 'field': 'defaults.payment',
        'proposed_value': {'trigger_type': 'payment_default', 'grace_period_days': 5, 'keywords': ['5', 'interest']},
    }, res)['status'] == 'match'
    assert score_fact({
        'fact_id': 'V13', 'specialist': 'security_defaults', 'field': 'defaults.cross_default',
        'proposed_value': {'trigger_type': 'cross_default', 'threshold_amount': 15_000_000.0, 'threshold_currency': 'USD', 'keywords': ['15,000,000']},
    }, res)['status'] == 'match'
    assert score_fact({
        'fact_id': 'V14', 'specialist': 'security_defaults', 'field': 'defaults.remedies',
        'proposed_value': {'keywords': ['required lenders', 'accelerate', 'immediately due and payable']},
    }, res)['status'] == 'match'
    # Missing fact returns missing
    assert score_fact({
        'fact_id': 'V15', 'specialist': 'covenants', 'field': 'covenants.financial',
        'proposed_value': {'name': 'Minimum Liquidity', 'metric_keywords': ['minimum liquidity'], 'comparator': 'min', 'threshold_value': 50_000_000.0, 'threshold_unit': 'USD'},
    }, res)['status'] == 'missing'


def test_score_golden_run_emits_by_specialist_and_certified_gold_tier(tmp_path):
    ref = {
        'schema_version': 'extraction-certified-gold-v1',
        'reference_tier': 'human_approved',
        'scoring_eligible_for_certified_gold': True,
        'documents': [{
            'document_id': '011',
            'facts': [
                {'fact_id': 'F1', 'field': 'parties.borrower', 'proposed_value': 'Amerigo Resources Ltd.'},
                {'fact_id': 'F2', 'specialist': 'covenants', 'field': 'covenants.financial',
                 'proposed_value': {'name': 'Leverage', 'metric_keywords': ['senior secured leverage'], 'comparator': 'max', 'threshold_value': 5.85}},
            ],
        }],
    }
    ref_path = tmp_path / 'gold.json'
    ref_path.write_text(json.dumps(ref))
    run_root = tmp_path / 'run'
    d11 = run_root / 'documents/011'
    d11.mkdir(parents=True)
    (d11 / 'status.json').write_text(json.dumps({'status': 'completed'}))
    (d11 / 'extraction.result.json').write_text(json.dumps(_full_v2_sample_result()))

    report = score_golden_run(ref_path, run_root)
    assert report['reference_tier'] == 'human_approved'
    assert report['scoring_eligible_for_certified_gold'] is True
    assert set(report['by_specialist']) == {'core_terms', 'covenants'}
    assert report['by_specialist']['core_terms']['strict_agreement'] == 1.0
    assert report['by_specialist']['covenants']['strict_agreement'] == 1.0
