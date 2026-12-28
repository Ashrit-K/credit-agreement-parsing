"""Public package interface for the credit-agreement extraction scaffold."""

from .api import extract_parties
from .chunking import ChunkArtifact, InvalidChunkInputError, build_chunks
from .conversion import (
    ConversionArtifact,
    InvalidDocumentInputError,
    convert_document,
)
from .hierarchy import InvalidHierarchyInputError
from .chunk_validation import InvalidTopicInputError
from .topic_reflection import TopicClassificationArtifact, reflect_topics
from .topic_map import TopicMapArtifact, build_topic_map
from .definitions import DefinitionsIndexArtifact, build_definitions_index
from .evidence import EvidenceArtifact, retrieve_evidence
from .orchestrator import extract_credit_terms
from .runner import run_pipeline
from .llm import OpenCodeClient, OpenRouterClient, default_llm_client, LlmResponse, LlmError
from .stages import (
    CANONICAL_STAGES,
    CANONICAL_TO_LEGACY,
    LEGACY_TO_CANONICAL,
    normalize_stage,
)
from .tracing import summarize_run

__all__ = [
    "extract_credit_terms", "run_pipeline",
    "DefinitionsIndexArtifact", "build_definitions_index",
    "EvidenceArtifact", "retrieve_evidence",
    "TopicClassificationArtifact", "reflect_topics", "TopicMapArtifact", "build_topic_map",
    "OpenCodeClient", "OpenRouterClient", "default_llm_client", "LlmResponse", "LlmError",
    "CANONICAL_STAGES", "CANONICAL_TO_LEGACY", "LEGACY_TO_CANONICAL", "normalize_stage",
    "summarize_run",
    "ConversionArtifact",
    "ChunkArtifact",
    "InvalidChunkInputError",
    "InvalidDocumentInputError",
    "InvalidHierarchyInputError",
    "convert_document",
    "build_chunks",
    "extract_parties",
    "InvalidTopicInputError",
]
