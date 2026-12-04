from django import forms

from .validators import validate_uploaded_image


class ObservationImageUploadForm(forms.Form):
    """The only client-controlled value is the uploaded image itself."""

    image = forms.FileField(
        label='Image file',
        help_text='JPEG, PNG, or WebP. Maximum size: 10 MiB.',
        widget=forms.ClearableFileInput(
            attrs={'accept': 'image/jpeg,image/png,image/webp'}
        ),
    )

    def clean_image(self):
        uploaded_file = self.cleaned_data['image']
        self.validated_image = validate_uploaded_image(uploaded_file)
        return uploaded_file
