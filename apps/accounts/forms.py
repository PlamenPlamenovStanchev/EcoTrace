from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.db import IntegrityError, transaction


User = get_user_model()


class RegistrationForm(UserCreationForm):
    """Create a standard, non-privileged EcoTrace account."""

    email = forms.EmailField(
        label='Email address',
        max_length=User._meta.get_field('email').max_length,
        help_text='We use this address as part of your account identity.',
    )

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ('username', 'email')

    def clean_email(self):
        email = User.objects.normalize_email(self.cleaned_data['email'])
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('An account with this email address already exists.')
        return email

    def clean_password1(self):
        password = self.cleaned_data['password1']
        if password.isspace():
            raise forms.ValidationError('Password cannot consist only of whitespace.')
        return password

    def clean_password2(self):
        password = self.cleaned_data['password2']
        if password.isspace():
            raise forms.ValidationError('Password confirmation cannot consist only of whitespace.')
        return password

    def save(self, commit=True):
        """Save only allowlisted identity fields and handle a concurrent duplicate."""
        if not commit:
            return super().save(commit=False)

        try:
            with transaction.atomic():
                return super().save(commit=True)
        except IntegrityError:
            self.add_error(None, 'We could not create your account. Please review your details and try again.')
            return None


class ProfileForm(forms.ModelForm):
    """Allow a user to edit only their non-identity profile fields."""

    email = forms.EmailField(label='Email address', disabled=True, required=False)

    class Meta:
        model = User
        fields = ('display_name', 'bio')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['email'].initial = self.instance.email

    def save(self, commit=True):
        user = super().save(commit=False)
        if commit:
            user.save(update_fields=('display_name', 'bio'))
        return user


class EcoTraceAuthenticationForm(AuthenticationForm):
    """Standard username/password authentication for the EcoTrace login view."""

