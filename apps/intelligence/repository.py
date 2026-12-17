"""Transactional persistence boundary for privacy-bounded analyses."""
from django.db import transaction

from .models import IntelligenceAnalysis


class StaleAnalysisTransition(RuntimeError): pass


class IntelligenceAnalysisRepository:
    SAFE_FIELDS = {'draft_report', 'citations', 'agent_trace', 'usage', 'limitations', 'resume_state', 'diagnostic_code'}

    def create(self, observation):
        return IntelligenceAnalysis.objects.create(observation=observation)

    def load(self, workflow_id):
        return IntelligenceAnalysis.objects.filter(workflow_id=workflow_id).first()

    def latest_for_observation(self, observation_id):
        return IntelligenceAnalysis.objects.filter(observation_id=observation_id).order_by('-created_at').first()

    def create_or_latest_for_observation(self, observation_id):
        """Serialize duplicate task delivery on the immutable observation row."""
        from apps.observations.models import Observation

        with transaction.atomic():
            observation = Observation.objects.select_for_update().select_related('category').get(pk=observation_id)
            existing = self.latest_for_observation(observation_id)
            if existing is not None:
                return existing, False
            return IntelligenceAnalysis.objects.create(observation=observation), True

    def transition(self, workflow_id, *, expected, target, **values):
        if set(values) - self.SAFE_FIELDS:
            raise ValueError('unsafe persistence field')
        with transaction.atomic():
            analysis = IntelligenceAnalysis.objects.select_for_update().get(workflow_id=workflow_id)
            if analysis.status == target:
                if any(
                        getattr(analysis, name) != value
                        for name, value in values.items()
                ):
                    raise StaleAnalysisTransition(
                        'conflicting_idempotent_transition'
                    )
                return analysis
            if analysis.status != expected:
                raise StaleAnalysisTransition('stale_analysis_transition')
            for name, value in values.items(): setattr(analysis, name, value)
            analysis.status = target
            analysis.save(update_fields=[*values, 'status', 'updated_at'])
            return analysis
