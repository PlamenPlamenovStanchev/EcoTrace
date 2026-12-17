from django.db.models.deletion import PROTECT

from apps.intelligence.models import IntelligenceAnalysis
from apps.observations.models import Observation


def test_intelligence_analysis_defaults_and_safe_schema():
    first, second = IntelligenceAnalysis(), IntelligenceAnalysis()
    assert first.status == IntelligenceAnalysis.Status.QUEUED
    assert first.workflow_id != second.workflow_id
    assert first.citations == [] and first.citations is not second.citations
    assert first.usage == {} and first.usage is not second.usage
    fields = {field.name for field in IntelligenceAnalysis._meta.fields}
    assert {'draft_report', 'citations', 'agent_trace', 'usage', 'limitations', 'resume_state'} <= fields
    assert not {'description', 'prompt', 'api_key', 'provider_body', 'latitude', 'longitude', 'image', 'url'} & fields


def test_relationship_constraints_and_indexes_are_declared():
    observation = IntelligenceAnalysis._meta.get_field('observation')
    assert observation.remote_field.model is Observation
    assert observation.remote_field.on_delete is PROTECT
    assert any('status' in index.fields for index in IntelligenceAnalysis._meta.indexes)
    assert any('status__in' in str(constraint.condition) for constraint in IntelligenceAnalysis._meta.constraints)
