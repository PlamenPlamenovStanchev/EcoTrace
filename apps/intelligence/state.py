"""Dependency-free state compatible with the reference six-agent workflow."""

from __future__ import annotations

from typing import Literal, NotRequired, TypedDict


AgentRole = Literal[
    'orchestrator',
    'environmental_research',
    'classification',
    'evidence_review',
    'report',
    'vision',
]

SIX_AGENT_ORDER: tuple[AgentRole, ...] = (
    'orchestrator',
    'environmental_research',
    'classification',
    'evidence_review',
    'report',
    'vision',
)


class EcoTraceState(TypedDict):
    """JSON-compatible data only; clients and credentials never enter state."""

    contract_version: str
    request_text: str
    execution_step: int
    max_steps: int
    max_tool_calls: int
    human_review_required: bool
    approval_status: Literal['pending', 'approved', 'revision_requested', 'rejected']
    agent_trace: list[dict[str, str]]
    retrieved_evidence: NotRequired[list[dict[str, str | int | None]]]
    completeness_result: NotRequired[dict[str, int | float]]
    draft_report: NotRequired[str]


def create_initial_state(request_text: str, *, max_steps: int, max_tool_calls: int) -> EcoTraceState:
    if not request_text.strip():
        raise ValueError('request_text must be non-empty.')
    if max_steps < 1 or max_tool_calls < 0:
        raise ValueError('execution bounds are invalid.')
    return {
        'contract_version': 'v1',
        'request_text': request_text,
        'execution_step': 0,
        'max_steps': max_steps,
        'max_tool_calls': max_tool_calls,
        'human_review_required': True,
        'approval_status': 'pending',
        'agent_trace': [],
    }
