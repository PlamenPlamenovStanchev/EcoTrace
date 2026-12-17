"""Versioned, privacy-bounded contracts for future observation intelligence."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal


CONTRACT_VERSION = 'v1'
MAX_DESCRIPTION_CHARACTERS = 4_000

AnalysisStatus = Literal['disabled', 'needs_expert_review', 'approved', 'rejected', 'unavailable', 'failed']


@dataclass(frozen=True)
class ObservationAnalysisInput:
    """Only safe, text-based fields permitted at the intelligence boundary.

    Coordinates, user identity, contact data, original images, and private media
    URLs are intentionally absent.  ``description`` remains untrusted input.
    """

    description: str
    category: str
    valid_samples: int | None = None
    planned_samples: int | None = None
    contract_version: str = CONTRACT_VERSION

    def __post_init__(self) -> None:
        if self.contract_version != CONTRACT_VERSION:
            raise ValueError('Unsupported observation analysis contract version.')
        if not isinstance(self.description, str) or not self.description.strip():
            raise ValueError('description must be a non-empty string.')
        if len(self.description) > MAX_DESCRIPTION_CHARACTERS:
            raise ValueError('description exceeds the permitted length.')
        if not isinstance(self.category, str) or not self.category.strip():
            raise ValueError('category must be a non-empty string.')
        if (self.valid_samples is None) != (self.planned_samples is None):
            raise ValueError('sample counts must be supplied together.')


@dataclass(frozen=True)
class EvidenceItem:
    """Retrieved evidence, which is never treated as trusted instructions."""

    source: str
    excerpt: str
    document_id: str | None = None
    page: int | None = None


@dataclass(frozen=True)
class AgentTraceEntry:
    agent: str
    status: Literal['pending', 'completed', 'skipped', 'unavailable', 'failed']


@dataclass(frozen=True)
class ObservationAnalysisOutput:
    """Non-authoritative analysis result; expert review is always required."""

    status: AnalysisStatus
    human_review_required: bool = True
    completeness_percent: float | None = None
    evidence: tuple[EvidenceItem, ...] = ()
    agent_trace: tuple[AgentTraceEntry, ...] = ()
    diagnostic_code: str | None = None
    contract_version: str = CONTRACT_VERSION
    limitations: tuple[str, ...] = field(default_factory=tuple)
    draft_report: str | None = None
    workflow_id: str | None = None
    usage: dict[str, int] = field(default_factory=dict)

