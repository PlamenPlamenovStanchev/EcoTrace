from django import forms

from .models import Category, Observation, Tag


OBSERVATION_EDITABLE_FIELDS = (
    'title',
    'description',
    'category',
    'tags',
    'observed_at',
    'latitude',
    'longitude',
    'region_label',
)


class ObservationBaseForm(forms.ModelForm):
    """Shared, non-privileged editing contract for observation forms."""

    class Meta:
        model = Observation
        fields = OBSERVATION_EDITABLE_FIELDS
        widgets = {
            'observed_at': forms.DateTimeInput(
                attrs={'type': 'datetime-local'},
                format='%Y-%m-%dT%H:%M',
            ),
            'description': forms.Textarea(attrs={'rows': 5}),
        }
        help_texts = {
            'observed_at': 'Enter the time in the configured local timezone.',
            'latitude': 'Optional; provide both latitude and longitude together.',
            'longitude': 'Optional; provide both latitude and longitude together.',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['category'].queryset = Category.objects.filter(is_active=True)
        self.fields['tags'].queryset = Tag.objects.all()
        self.fields['observed_at'].input_formats = ('%Y-%m-%dT%H:%M',)


class ObservationCreateForm(ObservationBaseForm):
    """Collect the fields an observer may set while creating a draft."""


class ObservationUpdateForm(ObservationBaseForm):
    """Edit a draft's content while showing its server-authoritative status."""

    status = forms.ChoiceField(
        choices=Observation.Status.choices,
        disabled=True,
        required=False,
        label='Status',
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['status'].initial = self.instance.status


class ObservationSubmissionForm(forms.Form):
    """A deliberately fieldless confirmation boundary for submission."""


class ObservationDecisionForm(forms.Form):
    observation = forms.CharField(disabled=True, required=False, label='Observation')
    decision = forms.ChoiceField(choices=())
    rationale = forms.CharField(widget=forms.Textarea(attrs={'rows': 5}), max_length=2_000)

    def __init__(self, *args, observation, **kwargs):
        super().__init__(*args, **kwargs)
        from apps.verification.models import VerificationReview
        self.fields['observation'].initial = observation.title
        self.fields['decision'].choices = VerificationReview.Decision.choices

    def clean_rationale(self):
        rationale = self.cleaned_data['rationale'].strip()
        if not rationale:
            raise forms.ValidationError('Provide a rationale for this decision.')
        return rationale


class IntelligenceReviewDecisionForm(forms.Form):
    decision = forms.ChoiceField(choices=(
        ('approve', 'Approve'), ('reject', 'Reject'), ('revise', 'Request one revision'),
    ))
    feedback = forms.CharField(required=False, max_length=500, widget=forms.Textarea(attrs={'rows': 3}))

    def clean_feedback(self):
        return self.cleaned_data['feedback'].strip()
