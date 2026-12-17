"""Durable observation-backed bridge to the bounded intelligence graph."""
from __future__ import annotations

from typing import Any, Callable, Literal

from .configuration import IntelligenceConfiguration
from .contracts import AgentTraceEntry, EvidenceItem, ObservationAnalysisInput, ObservationAnalysisOutput
from .models import IntelligenceAnalysis
from .privacy import PrivacyOutcome, screen_provider_text
from .repository import IntelligenceAnalysisRepository
from .retrieval import EvidenceRetriever
from .runtime import ExecutionBudget, Provider, RuntimeLimitExceeded, build_graph
from .tools import calculate_completeness

Decision = Literal['approve', 'reject', 'revise']


class ObservationIntelligenceService:
    """Persists only safe analysis fields; graph checkpoints are never durable."""

    def __init__(self, configuration: IntelligenceConfiguration, *, provider: Provider | None = None,
                 retriever: EvidenceRetriever | None = None,
                 provider_factory: Callable[[], Provider] | None = None,
                 repository: IntelligenceAnalysisRepository | None = None) -> None:
        self.configuration = configuration
        self._provider, self._retriever = provider, retriever
        self._provider_factory = provider_factory
        self._repository = repository or IntelligenceAnalysisRepository()

    def analyze(self, observation_id: int) -> ObservationAnalysisOutput:
        return self.start(observation_id)

    def start(self, observation_id: int) -> ObservationAnalysisOutput:
        if not self.configuration.enabled:
            return ObservationAnalysisOutput(status='disabled', diagnostic_code='FEATURE_DISABLED', limitations=('No runtime dependency was accessed.',))
        from apps.observations.models import Observation
        try:
            observation = Observation.objects.select_related('category').get(pk=observation_id)
        except (Observation.DoesNotExist, TypeError, ValueError):
            return ObservationAnalysisOutput(status='failed', diagnostic_code='OBSERVATION_NOT_FOUND')
        return self._run(self._repository.create(observation), observation)

    def start_idempotent(self, observation_id: int) -> ObservationAnalysisOutput:
        if not self.configuration.enabled:
            return ObservationAnalysisOutput(status='disabled', diagnostic_code='FEATURE_DISABLED', limitations=('No runtime dependency was accessed.',))
        from apps.observations.models import Observation
        try:
            analysis, created = self._repository.create_or_latest_for_observation(observation_id)
        except (Observation.DoesNotExist, TypeError, ValueError):
            return ObservationAnalysisOutput(status='failed', diagnostic_code='OBSERVATION_NOT_FOUND')
        if not created:
            return self._persisted_output(analysis)
        return self._run(analysis, analysis.observation)

    def resume(self, workflow_id: str, decision: Decision) -> ObservationAnalysisOutput:
        if decision not in ('approve', 'reject', 'revise'):
            raise ValueError('decision is invalid.')
        analysis = self._repository.load(workflow_id)
        if analysis is None:
            return ObservationAnalysisOutput(status='unavailable', diagnostic_code='WORKFLOW_UNAVAILABLE')
        if decision == 'approve':
            return self._persisted_output(self._repository.transition(workflow_id, expected=IntelligenceAnalysis.Status.REVIEW_REQUIRED, target=IntelligenceAnalysis.Status.COMPLETED))
        if decision == 'reject':
            return self._persisted_output(self._repository.transition(workflow_id, expected=IntelligenceAnalysis.Status.REVIEW_REQUIRED, target=IntelligenceAnalysis.Status.REJECTED))
        revisions = int(analysis.resume_state.get('revisions', 0))
        if revisions >= 1:
            raise RuntimeLimitExceeded('REVISION_LIMIT')
        analysis = self._repository.transition(workflow_id, expected=IntelligenceAnalysis.Status.REVIEW_REQUIRED,
                                               target=IntelligenceAnalysis.Status.RUNNING,
                                               resume_state={'revisions': revisions + 1})
        return self._run(analysis, analysis.observation)

    def result(self, workflow_id: str) -> ObservationAnalysisOutput:
        analysis = self._repository.load(workflow_id)
        if analysis is None:
            return ObservationAnalysisOutput(status='unavailable', diagnostic_code='WORKFLOW_UNAVAILABLE')
        return self._persisted_output(analysis)

    def _run(self, analysis: IntelligenceAnalysis, observation: Any) -> ObservationAnalysisOutput:
        screened = screen_provider_text(observation.description)
        if screened.outcome is PrivacyOutcome.BLOCKED:
            return self._persisted_output(self._repository.transition(
                analysis.workflow_id, expected=analysis.status, target=IntelligenceAnalysis.Status.FAILED,
                diagnostic_code='PRIVACY_REVIEW_REQUIRED', limitations=['Observation description requires expert privacy review.'],
            ))
        if self._provider is None and self._provider_factory is not None:
            self._provider = self._provider_factory()
        if self._provider is None or self._retriever is None:
            return self._persisted_output(self._repository.transition(
                analysis.workflow_id, expected=analysis.status, target=IntelligenceAnalysis.Status.FAILED,
                diagnostic_code='RUNTIME_DEPENDENCY_UNAVAILABLE',
            ))
        analysis_input = ObservationAnalysisInput(screened.provider_text or '', observation.category.name)
        budget = ExecutionBudget(); budget.begin()
        graph = build_graph(self._provider, self._retriever, budget, durable_review=True)
        try:
            state = graph.invoke({'request_text': analysis_input.description})
        except RuntimeLimitExceeded:
            return self._persisted_output(self._repository.transition(
                analysis.workflow_id, expected=analysis.status,
                target=IntelligenceAnalysis.Status.FAILED,
                diagnostic_code='ANALYSIS_LIMIT_EXCEEDED',
            ))
        except Exception as error:
            from .openrouter import OpenRouterUnavailable, PrivacyReviewRequired
            if isinstance(error, OpenRouterUnavailable):
                diagnostic_code = 'PROVIDER_UNAVAILABLE'
            elif isinstance(error, PrivacyReviewRequired):
                diagnostic_code = 'PRIVACY_REVIEW_REQUIRED'
            elif isinstance(error, ValueError):
                diagnostic_code = 'ANALYSIS_INPUT_INVALID'
            else:
                diagnostic_code = 'ANALYSIS_EXECUTION_FAILED'
            return self._persisted_output(self._repository.transition(
                analysis.workflow_id, expected=analysis.status,
                target=IntelligenceAnalysis.Status.FAILED,
                diagnostic_code=diagnostic_code,
            ))
        output = self._output(state, str(analysis.workflow_id), budget, self._completeness(analysis_input))
        return self._persisted_output(self._repository.transition(
            analysis.workflow_id, expected=analysis.status, target=IntelligenceAnalysis.Status.REVIEW_REQUIRED,
            **self._safe_values(output, analysis.resume_state),
        ))

    @staticmethod
    def _completeness(value: ObservationAnalysisInput) -> float | None:
        return None if value.valid_samples is None else calculate_completeness(value.valid_samples, value.planned_samples)['completeness_percent']

    @staticmethod
    def _output(state: dict[str, Any], workflow_id: str, budget: ExecutionBudget, completeness: float | None) -> ObservationAnalysisOutput:
        evidence = tuple(EvidenceItem(**item) for item in state.get('evidence', []))
        trace = tuple(AgentTraceEntry(agent=item['agent'], status='skipped' if item['status'].startswith('skipped') else 'completed') for item in state.get('agent_trace', []))
        usage = {name: getattr(budget, name) for name in ('provider_calls', 'input_tokens', 'output_tokens', 'tool_calls', 'revisions')}
        return ObservationAnalysisOutput(status='needs_expert_review', completeness_percent=completeness, evidence=evidence, agent_trace=trace, draft_report=state.get('draft_report'), workflow_id=workflow_id, usage=usage, limitations=('Non-authoritative output requires expert review.',))

    @staticmethod
    def _safe_text(value: str) -> str:
        screened = screen_provider_text(value)
        return screened.provider_text if screened.outcome is not PrivacyOutcome.BLOCKED else ''

    def _safe_values(self, output: ObservationAnalysisOutput, resume_state: dict[str, Any]) -> dict[str, Any]:
        citations = []
        for item in output.evidence:
            source, excerpt = self._safe_text(item.source), self._safe_text(item.excerpt)
            if source and excerpt:
                citations.append({'source': source, 'excerpt': excerpt, 'document_id': item.document_id, 'page': item.page})
        return {'draft_report': self._safe_text(output.draft_report or ''), 'citations': citations,
                'agent_trace': [{'agent': item.agent, 'status': item.status} for item in output.agent_trace],
                'usage': output.usage, 'limitations': list(output.limitations), 'resume_state': resume_state}

    @staticmethod
    def _persisted_output(analysis: IntelligenceAnalysis) -> ObservationAnalysisOutput:
        status = {IntelligenceAnalysis.Status.COMPLETED: 'approved', IntelligenceAnalysis.Status.REJECTED: 'rejected', IntelligenceAnalysis.Status.FAILED: 'failed'}.get(analysis.status, 'needs_expert_review')
        return ObservationAnalysisOutput(status=status, human_review_required=analysis.status == IntelligenceAnalysis.Status.REVIEW_REQUIRED,
            evidence=tuple(EvidenceItem(**item) for item in analysis.citations), agent_trace=tuple(AgentTraceEntry(**item) for item in analysis.agent_trace),
            draft_report=analysis.draft_report or None, workflow_id=str(analysis.workflow_id), usage=analysis.usage,
            limitations=tuple(analysis.limitations), diagnostic_code=analysis.diagnostic_code or None)
