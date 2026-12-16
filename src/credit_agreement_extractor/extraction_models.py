"""Stage D's data contract and deterministic checks, independent of any LLM.

Schema validation proves shape, not legal truth. Citation checks prove that a
source item was supplied, not that it logically establishes the model's claim.
Keep these boundaries explicit when evaluating extraction quality.
"""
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
