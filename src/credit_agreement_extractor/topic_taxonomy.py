"""Shared versioned topic IDs and classification meanings."""

TAXONOMY_VERSION = "credit-topics-v3"
TOPIC_DEFINITIONS_VERSION = "credit-topic-definitions-v3"

TOPIC_DEFINITIONS = {
    "contract_definitions": (
        "Passages defining contractual terms, including dedicated definitions "
        "sections and definitions embedded in operative clauses. Merely using "
        "a defined term does not qualify. Also assign substantive topics where "
        "the definition supplies useful evidence about that topic."
    ),
    "parties_and_roles": (
        "Identities, transaction roles, parent companies, and relationships among "
        "borrowers, lenders, guarantors, and agents. Merely mentioning Borrower "
        "or Lender is not sufficient."
    ),
    "facility_and_commitment_terms": (
        "Facility types, loan amounts, commitments, borrowing bases, availability, "
        "drawdowns, and conditions for borrowing."
    ),
    "interest_and_fees": (
        "Interest rates, benchmarks, margins, pricing grids, accrual conventions, "
        "interest-payment timing, payment-in-kind (PIK) options/toggles and "
        "capitalized interest, and facility-related fees. Prepayment premiums "
        "belong under repayment_and_prepayment, not here merely because they are "
        "called fees."
    ),
    "maturity_termination_extension": (
        "Maturity dates, expiry, termination rights, and provisions extending "
        "maturity or availability."
    ),
    "repayment_and_prepayment": (
        "Principal repayment, amortization, voluntary and mandatory prepayments, "
        "application of repayments, and call-protection provisions "
        "(early-repayment restrictions, prepayment premiums, penalties, and "
        "make-whole amounts)."
    ),
    "covenants": (
        "Ongoing obligations and restrictions, including financial tests, reporting "
        "duties, affirmative covenants, and negative covenants."
    ),
    "guarantees_and_security": (
        "Guarantees, collateral, security interests, liens, priority, and release "
        "of guarantees or security."
    ),
    "default_and_remedies": (
        "Events of default, cure periods, acceleration, enforcement, and lender "
        "remedies. A missed-interest-payment default belongs here; also label "
        "interest_and_fees only if it establishes substantive interest terms."
    ),
}
# Dictionary order defines deterministic output order.
VOCABULARY = tuple(TOPIC_DEFINITIONS)

# Flat taxonomy in v3: no active subtopics. Kept as an empty dict for imports.
PARENT_TOPICS: dict[str, str] = {}

# Legacy subtopic-to-parent mapping for read-only backward compatibility with
# saved credit-topics-v1 and credit-topics-v2 runs, topic maps, and annotations.
LEGACY_SUBTOPIC_PARENTS: dict[str, str] = {
    "interest_and_fees.pik_toggle": "interest_and_fees",
    "repayment_and_prepayment.call_protection": "repayment_and_prepayment",
}

LEGACY_TAXONOMY_VERSIONS: dict[str, tuple[str, ...]] = {
    "credit-topics-v1": (
        "parties_and_roles",
        "facility_and_commitment_terms",
        "interest_and_fees",
        "interest_and_fees.pik_toggle",
        "maturity_termination_extension",
        "repayment_and_prepayment",
        "repayment_and_prepayment.call_protection",
        "covenants",
        "guarantees_and_security",
        "default_and_remedies",
    ),
    "credit-topics-v2": (
        "contract_definitions",
        "parties_and_roles",
        "facility_and_commitment_terms",
        "interest_and_fees",
        "interest_and_fees.pik_toggle",
        "maturity_termination_extension",
        "repayment_and_prepayment",
        "repayment_and_prepayment.call_protection",
        "covenants",
        "guarantees_and_security",
        "default_and_remedies",
    ),
}

SUPPORTED_TAXONOMY_VERSIONS: dict[str, tuple[str, ...]] = {
    **LEGACY_TAXONOMY_VERSIONS,
    TAXONOMY_VERSION: VOCABULARY,
}


def normalize_legacy_topic(topic: str) -> str:
    """Fold deprecated v1/v2 subtopic IDs into their flat v3 parent topic."""
    return LEGACY_SUBTOPIC_PARENTS.get(topic, topic)
