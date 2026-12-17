import uuid
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    initial = True
    dependencies = [('observations', '0001_initial')]
    operations = [migrations.CreateModel(name='IntelligenceAnalysis', fields=[
        ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
        ('workflow_id', models.UUIDField(default=uuid.uuid4, editable=False, unique=True)),
        ('status', models.CharField(choices=[('queued','Queued'),('running','Running'),('review_required','Review required'),('completed','Completed'),('rejected','Rejected'),('failed','Failed')], default='queued', max_length=20)),
        ('draft_report', models.TextField(blank=True)), ('citations', models.JSONField(default=list)), ('agent_trace', models.JSONField(default=list)), ('usage', models.JSONField(default=dict)), ('limitations', models.JSONField(default=list)), ('resume_state', models.JSONField(default=dict)), ('diagnostic_code', models.CharField(blank=True, max_length=64)), ('created_at', models.DateTimeField(auto_now_add=True)), ('updated_at', models.DateTimeField(auto_now=True)),
        ('observation', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='intelligence_analyses', to='observations.observation'))],
        options={'indexes':[models.Index(fields=['observation','status'], name='intel_observation_status_idx'),models.Index(fields=['status','created_at'], name='intelligence_status_6b10d8_idx')], 'constraints':[models.CheckConstraint(condition=models.Q(('status__in', ('queued','running','review_required','completed','rejected','failed'))), name='intelligence_analysis_status_valid')]})]
