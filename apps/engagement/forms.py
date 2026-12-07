from django import forms

from .models import Collection
from .models import Comment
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
