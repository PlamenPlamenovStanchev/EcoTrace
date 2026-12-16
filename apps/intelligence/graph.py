"""A bounded graph plan; LangGraph construction awaits dependency approval."""

from __future__ import annotations

from dataclasses import dataclass

from .configuration import IntelligenceConfiguration
from .state import AgentRole, SIX_AGENT_ORDER


@dataclass(frozen=True)
class GraphPlan:
    roles: tuple[AgentRole, ...]
    max_steps: int
    max_tool_calls: int
    human_review_required: bool = True


def build_graph_plan(configuration: IntelligenceConfiguration) -> GraphPlan:
    """Describe the only allowed execution envelope without constructing clients."""
    configuration.validate()
    return GraphPlan(
        roles=SIX_AGENT_ORDER,
        max_steps=configuration.max_steps,
        max_tool_calls=configuration.max_tool_calls,
    )
