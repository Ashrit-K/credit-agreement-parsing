"""Regression tests for the 4 general Stage D precision & citation-fidelity guards.

Covers:
1. Strict ISO YYYY-MM-DD or null enforcement on MaturityRecord.stated_maturity_date in D3
   (keeping backward-compatible Pydantic deserialization for older saved records).
2. Explicit kind='unsecured' support on SecurityGuaranteeRecord.
3. General prompt contracts across all 4 Stage D specialists:
   - ISO-or-null stated_maturity_date + subject-facility scope (no third-party debt baskets)
   - Multi-instrument filing scope rule (e.g., 8-K bundling indenture + credit agreement)
   - Stage E definition citation & structured numeric threshold propagation
   - Explicit unsecured status + boilerplate exclusion from kind='collateral'
4. Bounded D3 retry with validation_feedback when a specialist emits prose in stated_maturity_date.
"""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from credit_agreement_extractor.extraction_models import (
    MaturityRecord,
    validate_maturity_repayment,
    validate_security_defaults,
)
from credit_agreement_extractor.extraction_specialist import (
    COVENANTS_PROMPT_VERSION,
    COVENANTS_SYSTEM_PROMPT,
    MATURITY_REPAYMENT_PROMPT_VERSION,
    MATURITY_REPAYMENT_SYSTEM_PROMPT,
    MaturityRepaymentSpecialist,
    PROMPT_VERSION,
    SECURITY_DEFAULTS_PROMPT_VERSION,
    SECURITY_DEFAULTS_SYSTEM_PROMPT,
    SYSTEM_PROMPT,
)


def _maturity_payload(stated_maturity_date):
    return {
        'maturity_terms': [
            {
                'facility_id': 'fac-1',
                'stated_maturity_date': stated_maturity_date,
                'maturity_formula': 'First anniversary of the Closing Date',
                'extension_options': None,
                'termination_rights': None,
                'status': 'supported',
                'evidence_item_ids': ['#/texts/10'],
            }
        ],
        'repayment_terms': [],
        'call_protection': [],
        'issues': [],
    }


@pytest.mark.parametrize('valid_date', ['2030-06-27', '2024-02-29', None])
def test_validate_maturity_repayment_accepts_iso_date_or_null(valid_date):
    out = validate_maturity_repayment(
        _maturity_payload(valid_date),
        {'#/texts/10'},
        known_facility_ids={'fac-1'},
    )
    assert out['maturity_terms'][0]['stated_maturity_date'] == valid_date


@pytest.mark.parametrize(
    'bad_date',
    [
        'first anniversary of the Closing Date',
        '24 July 2025',
        'June 27, 2030',
        '2025-02-30',
        '2025-13-01',
        'Maturity Date means the earlier of...',
    ],
)
def test_validate_maturity_repayment_rejects_prose_or_invalid_stated_maturity_date(bad_date):
    with pytest.raises(ValueError, match=r'YYYY-MM-DD.*maturity_formula'):
        validate_maturity_repayment(
            _maturity_payload(bad_date),
            {'#/texts/10'},
            known_facility_ids={'fac-1'},
        )


def test_maturity_record_model_remains_backward_compatible_for_saved_json():
    rec = MaturityRecord.model_validate({
        'facility_id': 'fac-1',
        'stated_maturity_date': '24 July 2025',
        'maturity_formula': '12 months after Signing Date',
        'status': 'supported',
        'evidence_item_ids': ['#/texts/10'],
    })
    assert rec.stated_maturity_date == '24 July 2025'


def test_validate_security_defaults_accepts_explicit_unsecured_kind():
    payload = {
        'guarantees_and_security': [
            {
                'kind': 'unsecured',
                'provider_party_ids': [],
                'provider_names': [],
                'collateral_scope': None,
                'lien_priority': 'pari passu unsecured',
                'summary': 'Senior unsecured obligations ranking pari passu with all other unsecured unsubordinated debt.',
                'status': 'supported',
                'evidence_item_ids': ['#/texts/402'],
            }
        ],
        'defaults_and_remedies': [],
        'issues': [],
    }
    out = validate_security_defaults(payload, {'#/texts/402'}, known_party_ids={'p1'})
    assert out['guarantees_and_security'][0]['kind'] == 'unsecured'


def test_stage_d_prompts_encode_all_four_precision_and_citation_rules():
    assert PROMPT_VERSION == 'credit-terms-v5'
    assert MATURITY_REPAYMENT_PROMPT_VERSION == 'maturity-repayment-v4'
    assert COVENANTS_PROMPT_VERSION == 'covenants-v4'
    assert SECURITY_DEFAULTS_PROMPT_VERSION == 'security-defaults-v3'

    # Clean structured formatting: no mid-sentence hard wraps and no user-side output_schema reference
    for prompt in (
        SYSTEM_PROMPT,
        MATURITY_REPAYMENT_SYSTEM_PROMPT,
        COVENANTS_SYSTEM_PROMPT,
        SECURITY_DEFAULTS_SYSTEM_PROMPT,
    ):
        assert 'output_schema' not in prompt
        for line in prompt.splitlines():
            if not line:
                continue
            assert line.startswith('- ') or line.startswith('You are ') or line.endswith(':'), line

    # Rule 1: ISO-or-null stated_maturity_date + subject-facility scope
    assert 'YYYY-MM-DD' in MATURITY_REPAYMENT_SYSTEM_PROMPT
    assert 'maturity_formula' in MATURITY_REPAYMENT_SYSTEM_PROMPT
    assert 'third-party debt' in MATURITY_REPAYMENT_SYSTEM_PROMPT.lower()

    # Rule 2: Multi-instrument filing scope across all 3 secondary specialists
    for prompt in (
        MATURITY_REPAYMENT_SYSTEM_PROMPT,
        COVENANTS_SYSTEM_PROMPT,
        SECURITY_DEFAULTS_SYSTEM_PROMPT,
    ):
        low = prompt.lower()
        assert 'multiple debt instruments' in low or 'indenture' in low

    # Rule 3: Stage E definition citation & threshold propagation across all 4 specialists
    for prompt in (
        SYSTEM_PROMPT,
        MATURITY_REPAYMENT_SYSTEM_PROMPT,
        COVENANTS_SYSTEM_PROMPT,
        SECURITY_DEFAULTS_SYSTEM_PROMPT,
    ):
        assert 'relevant_definitions' in prompt
        assert 'evidence_item_ids' in prompt

    # Rule 4: Explicit unsecured status & boilerplate filtering in security_defaults
    sec_low = SECURITY_DEFAULTS_SYSTEM_PROMPT.lower()
    assert 'unsecured' in sec_low
    assert 'federal reserve' in sec_low
    assert 'negative-lien' in sec_low or 'negative lien' in sec_low

    # Rule 5 (Dec 28 held-out guards): exclude break-funding from call_protection and
    # exclude mandatory prepayment sweeps from covenants (especially category="financial").
    mat_low = MATURITY_REPAYMENT_SYSTEM_PROMPT.lower()
    assert 'break-funding' in mat_low and 'call_protection' in mat_low and 'make_whole' in mat_low
    cov_low = COVENANTS_SYSTEM_PROMPT.lower()
    assert 'mandatory prepayment sweeps' in cov_low and 'net cash proceeds' in cov_low
    assert 'category="financial"' in cov_low


def test_maturity_specialist_recovers_on_attempt_2_after_prose_date_d3_rejection(tmp_path):
    responses = [
        json.dumps(_maturity_payload('first anniversary of the Closing Date')),
        json.dumps(_maturity_payload(None)),
    ]
    seen_requests = []

    class StubClient:
        def complete(self, system, request, **options):
            seen_requests.append(request)
            text = responses.pop(0)
            return SimpleNamespace(
                text=text,
                model=options['model'],
                api_style=options.get('api_style') or 'chat',
                usage={'input_tokens': 10, 'output_tokens': 10},
                cost={'USD': 0.0},
                latency_seconds=0.01,
            )

    packet = {
        'source_sha256': 'a' * 64,
        'requested_topics': ['maturity_and_extension'],
        'topics': {
            'maturity_and_extension': [
                {
                    'group_id': 'g1',
                    'evidence_item_ids': ['#/texts/10'],
                    'context_item_ids': [],
                    'evidence': [{'item_id': '#/texts/10', 'text': 'Bridge Loan Maturity Date means the first anniversary of the Closing Date.', 'pages': [16]}],
                    'context': [],
                }
            ]
        },
    }
    specialist = MaturityRepaymentSpecialist()
    result, _, _, _, _ = specialist.run(
        lambda: packet,
        client=StubClient(),
        model='deepseek-v4-pro',
        reference_context={'known_facilities': [{'facility_id': 'fac-1'}]},
        trace_root=tmp_path,
    )
    assert len(seen_requests) == 2
    assert 'validation_feedback' in seen_requests[1]
    assert 'YYYY-MM-DD' in json.dumps(seen_requests[1]['validation_feedback'])
    assert result['maturity_terms'][0]['stated_maturity_date'] is None
