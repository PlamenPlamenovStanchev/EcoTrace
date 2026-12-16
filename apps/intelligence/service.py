"""Explicit intelligence entry point; no caller can alter observation status."""

from __future__ import annotations

from .configuration import IntelligenceConfiguration
from .contracts import AgentTraceEntry, ObservationAnalysisInput, ObservationAnalysisOutput
from .state import SIX_AGENT_ORDER
from .tools import calculate_completeness


class ObservationIntelligenceService:
    """Produces non-authoritative analysis only when a future caller invokes it."""

    def __init__(self, configuration: IntelligenceConfiguration) -> None:
        self.configuration = configuration

    def analyze(self, analysis_input: ObservationAnalysisInput) -> ObservationAnalysisOutput:
        if not self.configuration.enabled:
            return ObservationAnalysisOutput(
                status='disabled',
                diagnostic_code='FEATURE_DISABLED',
                limitations=('No model, retrieval, or network call was attempted.',),
            )

        completeness = None
        if analysis_input.valid_samples is not None:
            completeness = calculate_completeness(
                analysis_input.valid_samples,
                analysis_input.planned_samples,
            )['completeness_percent']
        return ObservationAnalysisOutput(
            status='needs_expert_review',
            completeness_percent=completeness,
            agent_trace=tuple(AgentTraceEntry(agent=agent, status='pending') for agent in SIX_AGENT_ORDER),
            limitations=(
                'External model and knowledge-base execution are not wired in this foundation.',
                'An expert must make every verification decision.',
            ),
        )
