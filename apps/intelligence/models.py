"""Durable, privacy-bounded intelligence analysis records."""
import uuid

from django.db import models


class IntelligenceAnalysis(models.Model):
    class Status(models.TextChoices):
        QUEUED = 'queued', 'Queued'
        RUNNING = 'running', 'Running'
        REVIEW_REQUIRED = 'review_required', 'Review required'
        COMPLETED = 'completed', 'Completed'
        REJECTED = 'rejected', 'Rejected'
        FAILED = 'failed', 'Failed'

    observation = models.ForeignKey('observations.Observation', on_delete=models.PROTECT, related_name='intelligence_analyses')
    workflow_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.QUEUED)
    draft_report = models.TextField(blank=True)
    citations = models.JSONField(default=list)
    agent_trace = models.JSONField(default=list)
    usage = models.JSONField(default=dict)
    limitations = models.JSONField(default=list)
    resume_state = models.JSONField(default=dict)
    diagnostic_code = models.CharField(max_length=64, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [models.Index(fields=('observation', 'status'), name='intel_observation_status_idx'), models.Index(fields=('status', 'created_at'), name='intelligence_status_6b10d8_idx')]
        constraints = [models.CheckConstraint(condition=models.Q(status__in=('queued','running','review_required','completed','rejected','failed')), name='intelligence_analysis_status_valid')]
