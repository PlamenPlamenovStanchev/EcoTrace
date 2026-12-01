from django.contrib.auth.models import AbstractUser, UserManager as DjangoUserManager
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower


class UserManager(DjangoUserManager):
    """Create users with a consistent lowercase email identity."""

    @classmethod
    def normalize_email(cls, email):
        if email is None:
            return ''
        normalized_email = super().normalize_email(email.strip())
        return normalized_email.lower()

    def create_user(self, username, email=None, password=None, **extra_fields):
        email = self.normalize_email(email)
        if not email:
            raise ValueError('The email address must be set.')
        return super().create_user(username, email, password, **extra_fields)

    def create_superuser(self, username, email=None, password=None, **extra_fields):
        email = self.normalize_email(email)
        if not email:
            raise ValueError('The email address must be set.')
        return super().create_superuser(username, email, password, **extra_fields)


class User(AbstractUser):
    email = models.EmailField(unique=True)
    display_name = models.CharField(max_length=100, blank=True)
    bio = models.TextField(max_length=500, blank=True)

    objects = UserManager()

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=~Q(email=''),
                name='accounts_user_email_not_empty',
            ),
            models.UniqueConstraint(
                Lower('email'),
                name='accounts_user_email_ci_unique',
            ),
        ]

    def clean(self):
        super().clean()
        self.email = self.__class__.objects.normalize_email(self.email)
        if not self.email:
            raise ValidationError({'email': 'Email address is required.'})

    def save(self, *args, **kwargs):
        update_fields = kwargs.get('update_fields')
        if update_fields is None or 'email' in update_fields:
            self.email = self.__class__.objects.normalize_email(self.email)
            if not self.email:
                raise ValidationError({'email': 'Email address is required.'})
        super().save(*args, **kwargs)
