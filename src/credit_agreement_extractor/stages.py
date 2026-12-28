"""Canonical sequential pipeline stage IDs and legacy alias mappings.

Sequential stages follow execution order:
- Stage 1 (S1, S1.1–S1.11, S1.3a): Document intake and conversion (was A / A1–A11, A3.1)
- Stage 2 (S2.1–S2.5): Chunking, topic indexing & retrieval (was B1–B5)
- Stage 3 (S3.1–S3.4): Contract definitions index & bounded lookup (was E1, E1.1, E2, E3)
- Stage 4 (S4.1–S4.4): Orchestrated extraction & validation (was D1–D4)
- Shared (LLM): Cross-cutting LLM transport gateway (was C)

Legacy IDs remain supported in readers/reviewers so saved historical and
stage-b-v2 runs continue loading cleanly without mutating disk artifacts.
"""
from __future__ import annotations

import re

CANONICAL_STAGES: tuple[str, ...] = (
    'S1',
    'S1.1', 'S1.2', 'S1.3', 'S1.3a',
    'S1.4', 'S1.5', 'S1.6', 'S1.7', 'S1.8', 'S1.9', 'S1.10', 'S1.11',
    'S2.1', 'S2.2', 'S2.3', 'S2.4', 'S2.5',
    'S3.1', 'S3.2', 'S3.3', 'S3.4',
    'S4.1', 'S4.2', 'S4.3', 'S4.4',
    'LLM',
)

LEGACY_STAGES: tuple[str, ...] = (
    'A',
    'A1', 'A2', 'A3', 'A3.1',
    'A4', 'A5', 'A6', 'A7', 'A8', 'A9', 'A10', 'A11',
    'B1', 'B2', 'B3', 'B4', 'B5', 'B6',
    'C',
    'E1', 'E1.1', 'E2', 'E3',
    'D1', 'D2', 'D3', 'D4',
)

ALL_STAGES: tuple[str, ...] = (*CANONICAL_STAGES, *LEGACY_STAGES)

LEGACY_TO_CANONICAL: dict[str, str] = {
    'A': 'S1',
    'A1': 'S1.1',
    'A2': 'S1.2',
    'A3': 'S1.3',
    'A3.1': 'S1.3a',
    'A4': 'S1.4',
    'A5': 'S1.5',
    'A6': 'S1.6',
    'A7': 'S1.7',
    'A8': 'S1.8',
    'A9': 'S1.9',
    'A10': 'S1.10',
    'A11': 'S1.11',
    'B1': 'S2.1',
    'B2': 'S2.2',
    'B3': 'S2.3',
    'B4': 'S2.4',
    'B5': 'S2.5',
    'E1': 'S3.1',
    'E1.1': 'S3.2',
    'E2': 'S3.3',
    'E3': 'S3.4',
    'D1': 'S4.1',
    'D2': 'S4.2',
    'D3': 'S4.3',
    'D4': 'S4.4',
    'C': 'LLM',
}

CANONICAL_TO_LEGACY: dict[str, str] = {
    canonical: legacy for legacy, canonical in LEGACY_TO_CANONICAL.items()
}

STAGE_LABELS: dict[str, str] = {
    'S1': 'Conversion',
    'S1.1': 'Input path',
    'S1.2': 'Validate + hash',
    'S1.3': 'Cache check',
    'S1.3a': 'Cached artifact',
    'S1.4': 'Format router',
    'S1.5': 'PDF setup',
    'S1.6': 'HTML setup',
    'S1.7': 'Decompress gzip',
    'S1.8': 'Docling conversion',
    'S1.9': 'JSON + Markdown',
    'S1.10': 'Hierarchy sidecar',
    'S1.11': 'Finalize artifact',
    'S2.1': 'Page-first chunks',
    'S2.2': 'LLM classification',
    'S2.3': 'Topic map',
    'S2.4': 'Retrieve topics',
    'S2.5': 'Evidence packet',
    'S3.1': 'Identify definitions',
    'S3.2': 'Validate definitions',
    'S3.3': 'Match definitions',
    'S3.4': 'Lookup definitions',
    'S4.1': 'Orchestrator',
    'S4.2': 'Extraction specialists',
    'S4.3': 'Validate extraction',
    'S4.4': 'Persist result',
    'LLM': 'Shared LLM Gateway',
}

_STAGE_TOKEN = (
    r'S1(?:\.(?:3a|1[01]|[1-9]))?|S2\.[1-5]|S3\.[1-4]|S4\.[1-4]|LLM'
    r'|A(?:3\.1|1[01]|[1-9])?|B[1-6]|C|E(?:1(?:\.1)?|2|3)|D[1-4]'
)
_SNAPSHOT_KIND = (
    r'(?:input|output|request|response|final|validation(?:-error)?'
    r'|evidence(?:-packet)?|manifest|index|lookup|selection)'
)
SNAPSHOT_FILENAME_RE = re.compile(
    rf'^({_STAGE_TOKEN})-{_SNAPSHOT_KIND}[A-Za-z0-9_.-]*\.json$'
)


def normalize_stage(stage: str | None) -> str | None:
    """Map a legacy stage-b-v2 ID to its canonical sequential ID."""
    if stage is None:
        return None
    return LEGACY_TO_CANONICAL.get(stage, stage)


def stage_aliases(canonical_stage: str) -> tuple[str, ...]:
    """Return (canonical_stage, legacy_stage) when a legacy alias exists."""
    legacy = CANONICAL_TO_LEGACY.get(canonical_stage)
    return (canonical_stage, legacy) if legacy is not None else (canonical_stage,)


def is_canonical_stage(stage: str | None) -> bool:
    """Return True when stage is a canonical sequential S1–S4 or LLM ID."""
    return stage in CANONICAL_STAGES
