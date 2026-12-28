"""Stage D's data contract and deterministic checks, independent of any LLM.

Schema validation proves shape, not legal truth. Citation checks prove that a
source item was supplied, not that it logically establishes the model's claim.
Keep these boundaries explicit when evaluating extraction quality.
"""
from datetime import datetime
from decimal import Decimal
import re
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, model_validator


def _number(value):
    # JSON true is not the number 1; numeric strings are deliberately rejected.
    if type(value) not in (int, float):
        raise ValueError('Expected a JSON number, not a string or boolean.')
    return value


Number = Annotated[float, BeforeValidator(_number), Field(ge=0, allow_inf_nan=False)]
Text = Annotated[str, Field(min_length=1, pattern=r'\S')]
FactStatus = Literal['supported', 'missing', 'uncertain', 'not_applicable']


class StrictRecord(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)


class CitedRecord(StrictRecord):
    evidence_item_ids: list[Text]


class PartyRecord(CitedRecord):
    party_id: Text
    name: Text
    roles: list[Text] = Field(description=(
        'Agreement roles only, such as borrower, lender, agent or guarantor. '
        'Corporate parent/child links belong only in relationships; never use '
        'borrower_subsidiary, borrower_parent or other corporate relationship roles.'
    ))
    status: Literal['supported', 'uncertain']


class RelationshipRecord(CitedRecord):
    # Parent/child is corporate structure, separate from agreement roles.
    parent_party_id: Text
    child_party_id: Text
    status: Literal['supported', 'uncertain']


class AmountRecord(CitedRecord):
    value: Number | None
    kind: Literal['commitment', 'principal', 'outstanding', 'original', 'amended']
    status: FactStatus

    @model_validator(mode='after')
    def consistent_status(self):
        if self.status == 'supported' and (self.value is None or not self.evidence_item_ids):
            raise ValueError('Supported amount requires a numeric value and evidence.')
        if self.status in ('missing', 'not_applicable') and self.value is not None:
            raise ValueError('Missing/not-applicable amount cannot have a value.')
        return self


class LenderCommitment(CitedRecord):
    lender_party_id: Text
    amount: Number
    status: Literal['supported', 'uncertain']


class FacilityRecord(StrictRecord):
    facility_id: Text
    type: Text | None
    currency: Annotated[str, Field(pattern=r'^[A-Z]{3}$')] | None
    amount: AmountRecord
    lender_commitments: list[LenderCommitment]
    # An amount may be unknown even though the facility itself is established.
    # Existing amount/commitment citations also support the initial record shape.
    evidence_item_ids: list[Text] = Field(default_factory=list)


class TotalRate(StrictRecord):
    value: Number | None
    status: Literal['supported', 'missing', 'uncertain', 'not_applicable', 'missing_inputs']
    missing_inputs: list[Text]

    @model_validator(mode='after')
    def consistent_status(self):
        if self.status == 'supported' and (self.value is None or self.missing_inputs):
            raise ValueError('Supported total needs a number and no missing inputs.')
        if self.status in ('missing', 'not_applicable', 'missing_inputs') and self.value is not None:
            raise ValueError('Unavailable total must not have a number.')
        if self.status == 'missing_inputs' and not self.missing_inputs:
            raise ValueError('Identify missing total-rate inputs explicitly.')
        return self


class RateCalculation(CitedRecord):
    # This typed record is the ONLY executable rate rule. Never eval formula.
    kind: Literal['fixed', 'benchmark_plus_margin']
    fixed_rate: Number | None = None
    benchmark_rate: Number | None = None
    margin_rate: Number | None = None
    benchmark_floor_rate: Number | None = None

    @model_validator(mode='after')
    def one_rule(self):
        if self.kind == 'fixed' and any(x is not None for x in
            (self.benchmark_rate, self.margin_rate, self.benchmark_floor_rate)):
            raise ValueError('Fixed calculation cannot include floating-rate inputs.')
        if self.kind == 'benchmark_plus_margin' and self.fixed_rate is not None:
            raise ValueError('Floating calculation cannot include a fixed rate.')
        return self


class InterestRecord(CitedRecord):
    facility_id: Text
    term_kind: Literal['interest', 'fee'] = 'interest'
    # 1.5% monthly must not silently become 1.5% annually. Preserve the stated
    # period without annualizing or confusing a one-time fee with loan interest.
    rate_period: Text | None = None
    rate_type: Literal['fixed', 'floating', 'mixed', 'unknown']
    benchmark: Text | None
    margin_rate: Number | None
    benchmark_floor_rate: Number | None
    formula: Text | None
    total_rate: TotalRate
    payment_frequency: Text | None
    day_count: Text | None
    # Keep contractual conditions/PIK/grid language without pretending it is a
    # resolved numeric rate. The structured rule only covers the simple cases.
    conditions: Text | None = None
    pik_terms: Text | None = None
    calculation: RateCalculation | None = None


class CreditTerms(StrictRecord):
    """Model-facing sections only; Python supplies identity/completion metadata."""
    parties: list[PartyRecord]
    relationships: list[RelationshipRecord]
    facilities: list[FacilityRecord]
    interest: list[InterestRecord]
    issues: list[Text]


def calculate_total_rate(calculation: RateCalculation) -> float | None:
    """Calculate only known, typed inputs using exact decimal arithmetic."""
    if calculation.kind == 'fixed':
        return calculation.fixed_rate
    if calculation.benchmark_rate is None or calculation.margin_rate is None:
        return None
    base = Decimal(str(calculation.benchmark_rate))
    if calculation.benchmark_floor_rate is not None:
        base = max(base, Decimal(str(calculation.benchmark_floor_rate)))
    return float(base + Decimal(str(calculation.margin_rate)))


def validate_extraction(payload: dict, allowed_ids: set[str]) -> dict:
    """Validate facts, references and rate consistency without mutating input."""
    result = CreditTerms.model_validate(payload)

    def citations(record, *, required=True, label='record'):
        ids = record.evidence_item_ids
        bad_ids = sorted(set(ids) - allowed_ids)
        has_dup = len(ids) != len(set(ids))
        if (required and not ids) or has_dup or bad_ids:
            raise ValueError(
                f'Evidence citations must be unique supplied source item IDs '
                f'(record={label}, empty={not ids}, duplicate={has_dup}, out_of_scope={bad_ids}).'
            )

    parties = {}
    seen_names = set()
    for party in result.parties:
        if party.party_id in parties:
            raise ValueError(
                f'Duplicate party ID/name; use one entity with multiple roles (party_id={party.party_id}).'
            )
        folded = party.name.strip().casefold()
        if folded in seen_names:
            raise ValueError(
                f'Duplicate party ID/name; use one entity with multiple roles (name={party.name!r}).'
            )
        parties[party.party_id] = party
        seen_names.add(folded)
    for party in result.parties:
        citations(party, label=f'party:{party.party_id}')
        # Roles are labels, not legal names. Preserve names/source wording but
        # normalize "Lender" and " lender " to the same machine-readable role.
        party.roles = ['_'.join(role.strip().casefold().split()) for role in party.roles]
        if len(party.roles) != len(set(party.roles)):
            raise ValueError(f'Duplicate agreement roles (party_id={party.party_id}, roles={party.roles}).')
        for role in party.roles:
            # Inspect whole tokens, including compound labels: the old exact
            # denylist missed "borrower_subsidiary". Keep agreement roles open
            # rather than introducing an unapproved closed role vocabulary.
            tokens = re.split(r'[_\s-]+', role)
            corporate_role = bool({'parent', 'child', 'subsidiary'} & set(tokens))
            corporate_role |= any(pair == ('holding', 'company')
                                  for pair in zip(tokens, tokens[1:]))
            if corporate_role:
                raise ValueError(
                    f'Corporate parent-child relationships are not agreement roles; '
                    f'use relationships with parent_party_id and child_party_id '
                    f'(party_id={party.party_id}, role={role!r}).'
                )

    children = {p: [] for p in parties}
    seen_links = set()
    for link in result.relationships:
        pair = (link.parent_party_id, link.child_party_id)
        citations(link, label=f'relationship:{pair[0]}->{pair[1]}')
        if (not set(pair) <= parties.keys() or pair[0] == pair[1] or pair in seen_links):
            raise ValueError(
                f'Invalid or duplicate parent-child reference '
                f'(parent_party_id={pair[0]}, child_party_id={pair[1]}).'
            )
        children[pair[0]].append(pair[1]); seen_links.add(pair)
    # Iterative traversal avoids recursion failures on large corporate chains.
    for start in children:
        stack = [(start, frozenset())]
        while stack:
            node, ancestors = stack.pop()
            if node in ancestors:
                raise ValueError(f'Parent-child cycle detected (party_id={node}).')
            stack.extend((child, ancestors | {node}) for child in children[node])

    facilities = {}
    for facility in result.facilities:
        if facility.facility_id in facilities:
            raise ValueError(f'Duplicate facility ID (facility_id={facility.facility_id}).')
        facilities[facility.facility_id] = facility
    for facility in result.facilities:
        citations(facility, required=False, label=f'facility:{facility.facility_id}')
        citations(facility.amount, required=facility.amount.status not in ('missing',),
                  label=f'facility_amount:{facility.facility_id}')
        if not (facility.evidence_item_ids or facility.amount.evidence_item_ids
                or facility.lender_commitments):
            raise ValueError(
                f'Facility identity requires supplied source evidence (facility_id={facility.facility_id}).'
            )
        for commitment in facility.lender_commitments:
            citations(commitment, label=f'commitment:{facility.facility_id}:{commitment.lender_party_id}')
            lender = parties.get(commitment.lender_party_id)
            if lender is None or 'lender' not in lender.roles:
                raise ValueError(
                    f'Lender commitment must reference an identified lender '
                    f'(facility_id={facility.facility_id}, lender_party_id={commitment.lender_party_id}, '
                    f'party_roles={lender.roles if lender else None}).'
                )

    for idx, interest in enumerate(result.interest):
        citations(interest, label=f'interest:{interest.facility_id}[{idx}]')
        if interest.facility_id not in facilities:
            raise ValueError(
                f'Interest references an unknown facility '
                f'(facility_id={interest.facility_id}, known_facilities={sorted(facilities)}).'
            )
        calculation = interest.calculation
        if calculation is not None:
            citations(calculation, label=f'calculation:{interest.facility_id}[{idx}]')
            if ((calculation.kind == 'fixed' and interest.rate_type != 'fixed') or
                (calculation.kind == 'benchmark_plus_margin' and interest.rate_type != 'floating')):
                raise ValueError(
                    f'Calculation kind and interest rate type disagree '
                    f'(facility_id={interest.facility_id}, kind={calculation.kind}, rate_type={interest.rate_type}).'
                )
            for key in ('margin_rate', 'benchmark_floor_rate'):
                if getattr(calculation, key) != getattr(interest, key):
                    raise ValueError(
                        f'Calculation inputs differ from extracted interest terms '
                        f'(facility_id={interest.facility_id}, field={key}).'
                    )
            computed = calculate_total_rate(calculation)
            if interest.total_rate.value is not None:
                if computed is None or Decimal(str(interest.total_rate.value)) != Decimal(str(computed)):
                    raise ValueError(
                        f'Numeric total does not match deterministic calculation '
                        f'(facility_id={interest.facility_id}, reported={interest.total_rate.value}, computed={computed}).'
                    )
            elif (computed is not None and interest.total_rate.status == 'missing'
                  and not interest.total_rate.missing_inputs):
                # Complete, cited applicable inputs can yield a total even when
                # the model did not do the arithmetic. Never override uncertainty.
                interest.total_rate = TotalRate(value=computed, status='supported', missing_inputs=[])
        elif interest.total_rate.value is not None:
            raise ValueError(
                f'Numeric total requires a typed calculation with applicability evidence '
                f'(facility_id={interest.facility_id}, reported={interest.total_rate.value}).'
            )
    return result.model_dump(mode='json')


# --- Specialist 2: Maturity, Repayment & Call Protection ---

class MaturityRecord(CitedRecord):
    facility_id: Text | None = None
    stated_maturity_date: Text | None = None
    maturity_formula: Text | None = None
    extension_options: Text | None = None
    termination_rights: Text | None = None
    status: FactStatus


class RepaymentRecord(CitedRecord):
    facility_id: Text | None = None
    repayment_kind: Literal[
        'amortization', 'bullet', 'voluntary_prepayment',
        'mandatory_prepayment', 'waterfall_application', 'other',
    ]
    schedule_summary: Text | None = None
    amortization_rate_per_period: Number | None = None
    amortization_period: Text | None = None
    mandatory_prepayment_triggers: list[Text] = Field(default_factory=list)
    status: FactStatus


class CallProtectionRecord(CitedRecord):
    facility_id: Text | None = None
    protection_kind: Literal[
        'non_call', 'make_whole', 'prepayment_premium',
        'soft_call', 'exit_fee', 'other',
    ]
    premium_rate: Number | None = None
    step_down_schedule: Text | None = None
    window_description: Text | None = None
    applies_to_triggers: list[Text] = Field(default_factory=list)
    status: FactStatus


class MaturityRepaymentOutput(StrictRecord):
    maturity_terms: list[MaturityRecord]
    repayment_terms: list[RepaymentRecord]
    call_protection: list[CallProtectionRecord]
    issues: list[Text]


# --- Specialist 3: Covenants ---

class CovenantRecord(CitedRecord):
    covenant_id: Text
    category: Literal['financial', 'affirmative', 'negative', 'reporting']
    name: Text
    metric: Text | None = None
    comparator: Literal[
        'max', 'min', 'equal', 'incurrence', 'prohibition', 'requirement', 'other',
    ] | None = None
    threshold_value: Number | None = None
    threshold_unit: Text | None = None
    threshold_schedule: Text | None = None
    testing_frequency: Text | None = None
    summary: Text
    status: FactStatus


class CovenantsOutput(StrictRecord):
    covenants: list[CovenantRecord]
    issues: list[Text]


# --- Specialist 4: Guarantees, Security & Defaults ---

class SecurityGuaranteeRecord(CitedRecord):
    kind: Literal['guarantee', 'collateral', 'lien_priority', 'release_condition', 'unsecured', 'other']
    provider_party_ids: list[Text] = Field(default_factory=list)
    provider_names: list[Text] = Field(default_factory=list)
    collateral_scope: Text | None = None
    lien_priority: Text | None = None
    summary: Text
    status: FactStatus


class DefaultRemedyRecord(CitedRecord):
    trigger_type: Literal[
        'payment_default', 'covenant_breach', 'cross_default', 'insolvency',
        'change_of_control', 'misrepresentation', 'judgment',
        'material_adverse_effect', 'other',
    ]
    grace_period_days: Number | None = None
    threshold_amount: Number | None = None
    threshold_currency: Annotated[str, Field(pattern=r'^[A-Z]{3}$')] | None = None
    remedies: list[Text] = Field(default_factory=list)
    summary: Text
    status: FactStatus


class SecurityDefaultsOutput(StrictRecord):
    guarantees_and_security: list[SecurityGuaranteeRecord]
    defaults_and_remedies: list[DefaultRemedyRecord]
    issues: list[Text]


def _check_citations(record: CitedRecord, allowed_ids: set[str], *,
                     required: bool, label: str) -> None:
    ids = record.evidence_item_ids
    bad_ids = sorted(set(ids) - allowed_ids)
    has_dup = len(ids) != len(set(ids))
    if (required and not ids) or has_dup or bad_ids:
        raise ValueError(
            f'Evidence citations must be unique supplied source item IDs '
            f'(record={label}, empty={not ids}, duplicate={has_dup}, out_of_scope={bad_ids}).'
        )


_ISO_DATE_RE = re.compile(r'^\d{4}-\d{2}-\d{2}$')


def _validate_iso_date(value: str | None, *, label: str) -> None:
    if value is None:
        return
    if not _ISO_DATE_RE.fullmatch(value):
        raise ValueError(
            f'stated_maturity_date must be an ISO calendar date YYYY-MM-DD or null; '
            f'put relative dates, formulas, or prose maturity rules in maturity_formula instead '
            f'(record={label}, got={value!r}).'
        )
    try:
        datetime.strptime(value, '%Y-%m-%d')
    except ValueError as exc:
        raise ValueError(
            f'stated_maturity_date must be a valid ISO calendar date YYYY-MM-DD or null; '
            f'put relative dates, formulas, or prose maturity rules in maturity_formula instead '
            f'(record={label}, got={value!r}).'
        ) from exc


def validate_maturity_repayment(payload: dict, allowed_ids: set[str], *,
                                known_facility_ids: set[str] | None = None) -> dict:
    """Validate maturity, repayment, and call protection output and facility references."""
    result = MaturityRepaymentOutput.model_validate(payload)
    known = set(known_facility_ids) if known_facility_ids else None
    for idx, rec in enumerate(result.maturity_terms):
        _check_citations(rec, allowed_ids, required=rec.status != 'missing',
                         label=f'maturity_terms[{idx}]')
        _validate_iso_date(rec.stated_maturity_date, label=f'maturity_terms[{idx}]')
        if known is not None and rec.facility_id is not None and rec.facility_id not in known:
            raise ValueError(
                f'Maturity record references unknown facility '
                f'(facility_id={rec.facility_id}, known_facilities={sorted(known)}).'
            )
    for idx, rec in enumerate(result.repayment_terms):
        _check_citations(rec, allowed_ids, required=rec.status != 'missing',
                         label=f'repayment_terms[{idx}]')
        if known is not None and rec.facility_id is not None and rec.facility_id not in known:
            raise ValueError(
                f'Repayment record references unknown facility '
                f'(facility_id={rec.facility_id}, known_facilities={sorted(known)}).'
            )
    for idx, rec in enumerate(result.call_protection):
        _check_citations(rec, allowed_ids, required=rec.status != 'missing',
                         label=f'call_protection[{idx}]')
        if known is not None and rec.facility_id is not None and rec.facility_id not in known:
            raise ValueError(
                f'Call protection record references unknown facility '
                f'(facility_id={rec.facility_id}, known_facilities={sorted(known)}).'
            )
    return result.model_dump(mode='json')


def validate_covenants(payload: dict, allowed_ids: set[str]) -> dict:
    """Validate financial, affirmative, negative, and reporting covenants."""
    result = CovenantsOutput.model_validate(payload)
    seen_ids: set[str] = set()
    for idx, cov in enumerate(result.covenants):
        if cov.covenant_id in seen_ids:
            raise ValueError(f'Duplicate covenant_id ({cov.covenant_id}).')
        seen_ids.add(cov.covenant_id)
        _check_citations(cov, allowed_ids, required=cov.status != 'missing',
                         label=f'covenant:{cov.covenant_id}[{idx}]')
    return result.model_dump(mode='json')


def validate_security_defaults(payload: dict, allowed_ids: set[str], *,
                               known_party_ids: set[str] | None = None) -> dict:
    """Validate guarantees/security and events of default/remedies."""
    result = SecurityDefaultsOutput.model_validate(payload)
    known = set(known_party_ids) if known_party_ids else None
    for idx, rec in enumerate(result.guarantees_and_security):
        _check_citations(rec, allowed_ids, required=rec.status != 'missing',
                         label=f'guarantees_and_security[{idx}]')
        if len(rec.provider_party_ids) != len(set(rec.provider_party_ids)):
            raise ValueError(f'Duplicate provider_party_ids in guarantees_and_security[{idx}].')
        if known is not None:
            unknown = sorted(set(rec.provider_party_ids) - known)
            if unknown:
                raise ValueError(
                    f'Security/guarantee record references unknown party '
                    f'(unknown={unknown}, known_parties={sorted(known)}).'
                )
    for idx, rec in enumerate(result.defaults_and_remedies):
        _check_citations(rec, allowed_ids, required=rec.status != 'missing',
                         label=f'defaults_and_remedies[{idx}]')
    return result.model_dump(mode='json')
