from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.shortcuts import redirect

from allauth.account.adapter import get_adapter as get_account_adapter
from allauth.core.exceptions import ImmediateHttpResponse
from allauth.socialaccount.adapter import DefaultSocialAccountAdapter


User = get_user_model()


class EcoTraceSocialAccountAdapter(DefaultSocialAccountAdapter):
    """Admit only verified, new Google identities into EcoTrace accounts."""

    @staticmethod
    def _verified_email(sociallogin):
        for email_address in sociallogin.email_addresses:
            if not email_address.verified:
                continue
            email = User.objects.normalize_email(email_address.email)
            try:
                validate_email(email)
            except ValidationError:
                continue
            return email
        return None

    @staticmethod
    def _reject(request):
        messages.error(request, 'We could not sign you in with that Google account.')
        raise ImmediateHttpResponse(redirect('accounts:login'))

    def pre_social_login(self, request, sociallogin):
        if getattr(getattr(request, 'user', None), 'is_authenticated', False):
            self._reject(request)
        if sociallogin.is_existing:
            return

        email = self._verified_email(sociallogin)
        if not email:
            self._reject(request)
        if User.objects.filter(email__iexact=email).exists():
            self._reject(request)

    def is_open_for_signup(self, request, sociallogin):
        return self._verified_email(sociallogin) is not None

    def populate_user(self, request, sociallogin, data):
        user = super().populate_user(request, sociallogin, data)
        email = self._verified_email(sociallogin)
        if not email:
            self._reject(request)

        user.email = email
        user.username = get_account_adapter(request).generate_unique_username(
            [email.partition('@')[0], email],
        )
        user.is_staff = False
        user.is_superuser = False
        return user

    def save_user(self, request, sociallogin, form=None):
        try:
            with transaction.atomic():
                return super().save_user(request, sociallogin, form=form)
        except IntegrityError:
            self._reject(request)
