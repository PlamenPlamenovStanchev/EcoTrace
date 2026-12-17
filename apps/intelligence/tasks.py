"""Identifier-only Celery adapters for durable intelligence workflows."""
from __future__ import annotations

from uuid import UUID

from celery import shared_task
from django.conf import settings

from .configuration import IntelligenceConfiguration
from .openrouter import OpenRouterAdapter
from .runtime import LexicalRetriever
from .service import ObservationIntelligenceService


def build_intelligence_service() -> ObservationIntelligenceService:
    """Construct the bounded service without placing configuration in task data."""
    configuration = IntelligenceConfiguration.from_django_settings()
    if not configuration.enabled:
        return ObservationIntelligenceService(configuration)
    api_key = str(settings.INTELLIGENCE_OPENROUTER_API_KEY)
    if not api_key.strip():
        return ObservationIntelligenceService(configuration)
    return ObservationIntelligenceService(
        configuration,
        provider_factory=lambda: OpenRouterAdapter(configuration, api_key),
        retriever=LexicalRetriever(()),
    )


def _task_result(output) -> dict[str, str | None]:
    """Return only durable, non-sensitive task evidence."""
    return {
        'status': output.status,
        'workflow_id': output.workflow_id,
        'diagnostic_code': output.diagnostic_code,
    }


@shared_task(name='ecotrace.intelligence.start', ignore_result=False)
def start_intelligence_analysis_task(observation_id: int) -> dict[str, str | None]:
    if isinstance(observation_id, bool) or not isinstance(observation_id, int) or observation_id < 1:
        raise ValueError('observation_id is invalid.')
    return _task_result(build_intelligence_service().start_idempotent(observation_id))


@shared_task(name='ecotrace.intelligence.resume', ignore_result=False)
def resume_intelligence_analysis_task(workflow_id: str, decision: str) -> dict[str, str | None]:
    try:
        workflow_id = str(UUID(str(workflow_id)))
    except (TypeError, ValueError, AttributeError):
        raise ValueError('workflow_id is invalid.') from None
    if decision not in ('approve', 'reject', 'revise'):
        raise ValueError('decision is invalid.')
    return _task_result(build_intelligence_service().resume(workflow_id, decision))
