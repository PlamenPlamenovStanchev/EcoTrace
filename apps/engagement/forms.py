from django import forms

from .models import Collection, Comment, ContentReport
from .services import collection_observation_queryset


class CollectionForm(forms.ModelForm):
    class Meta:
        model = Collection
        fields = ('name', 'description', 'observations')
        widgets = {'description': forms.Textarea(attrs={'rows': 5})}

    def __init__(self, *args, owner, **kwargs):
        self.owner = owner
        super().__init__(*args, **kwargs)
        self.fields['observations'].queryset = collection_observation_queryset(owner)

    def clean_name(self):
        name = ' '.join(self.cleaned_data['name'].split())
        if not name:
            raise forms.ValidationError('Collection name cannot be blank.')
        duplicates = Collection.objects.filter(owner=self.owner, name__iexact=name)
        if self.instance.pk:
            duplicates = duplicates.exclude(pk=self.instance.pk)
        if duplicates.exists():
            raise forms.ValidationError('You already have a collection with this name.')
        return name


class CommentForm(forms.ModelForm):
    class Meta:
        model = Comment
        fields = ('body',)
        widgets = {'body': forms.Textarea(attrs={'rows': 4})}

    def clean_body(self):
        body = ' '.join(self.cleaned_data['body'].split())
        if not body:
            raise forms.ValidationError('Comment body cannot be blank.')
        return body


class ContentReportForm(forms.ModelForm):
    class Meta:
        model = ContentReport
        fields = ('reason', 'details')
        widgets = {'details': forms.Textarea(attrs={'rows': 5})}

    def clean_details(self):
        return self.cleaned_data['details'].strip()


class ContentReportDecisionForm(forms.Form):
    decision = forms.ChoiceField(choices=(
        (ContentReport.Status.RESOLVED, 'Resolve'),
        (ContentReport.Status.DISMISSED, 'Dismiss'),
    ))
    hide_observation = forms.BooleanField(required=False)

    def clean(self):
        cleaned_data = super().clean()
        if cleaned_data.get('decision') == ContentReport.Status.DISMISSED and cleaned_data.get('hide_observation'):
            self.add_error('hide_observation', 'Only resolved reports may hide an observation.')
        return cleaned_data
