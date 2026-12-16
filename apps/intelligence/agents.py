"""Role specifications retained from the reference six-agent architecture."""

from __future__ import annotations

from dataclasses import dataclass

from .state import AgentRole, SIX_AGENT_ORDER


@dataclass(frozen=True)
class AgentSpecification:
    role: AgentRole
    purpose: str
    external_model_permitted: bool


SIX_AGENT_SPECIFICATIONS: tuple[AgentSpecification, ...] = (
    AgentSpecification('orchestrator', 'Bound and route a request.', False),
    AgentSpecification('environmental_research', 'Summarize retrieved EPA evidence.', True),
    AgentSpecification('classification', 'Create a cautious category suggestion.', True),
    AgentSpecification('evidence_review', 'Flag unsupported conclusions.', True),
    AgentSpecification('report', 'Draft a labelled, non-authoritative report.', True),
    AgentSpecification('vision', 'Assess caller-approved image input in a future task.', True),
)

assert tuple(specification.role for specification in SIX_AGENT_SPECIFICATIONS) == SIX_AGENT_ORDER
