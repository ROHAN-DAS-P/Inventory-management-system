"""Accounts data model: the tenant (Company), its users and their invitations.

- Company    - one row per tenant. Not a TenantModel: it *is* the tenant.
- Role       - ADMIN > MANAGER > STAFF, stored on each user.
- User       - custom user that logs in with email and belongs to one company.
- Invitation - a single-use, expiring link an Admin sends to add a teammate.
"""

import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models
from django.utils import timezone
from django.utils.text import slugify

from core.models import TenantModel


class Company(models.Model):
    """The tenant."""

    name = models.CharField(max_length=200)
    # URL-friendly unique name, generated from the company name in save().
    slug = models.SlugField(max_length=220, unique=True)
    # Company policy read by inventory.services: may stock go below zero?
    allow_negative_stock = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name_plural = "companies"

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        # First save only: build a slug from the name and add -2, -3, ... until it is unique.
        if not self.slug:
            base = slugify(self.name)[:200] or "company"
            slug, n = base, 1
            while Company.objects.filter(slug=slug).exists():
                n += 1
                slug = f"{base}-{n}"
            self.slug = slug
        super().save(*args, **kwargs)


# TextChoices gives Role.ADMIN == "ADMIN" plus a readable label ("Admin").
class Role(models.TextChoices):
    ADMIN = "ADMIN", "Admin"
    MANAGER = "MANAGER", "Manager"
    STAFF = "STAFF", "Staff"


# Manager used by User.objects.create_user(...). Needed because we log in with
# email instead of Django's default username.
class UserManager(BaseUserManager):
    use_in_migrations = True

    def create_user(self, email, password=None, **extra):
        if not email:
            raise ValueError("Email is required")
        # Emails are stored lowercase so "Ann@X.com" and "ann@x.com" are the same user.
        user = self.model(email=self.normalize_email(email).lower(), **extra)
        # set_password() hashes the password; the plain text is never stored.
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra):
        extra.setdefault("is_staff", True)
        extra.setdefault("is_superuser", True)
        return self.create_user(email, password, **extra)


# AbstractBaseUser supplies password hashing and last_login; PermissionsMixin adds
# is_superuser and Django's groups/permissions (only used by the Django admin).
class User(AbstractBaseUser, PermissionsMixin):
    """Email-login user. Email is globally unique: one user belongs to exactly one company."""

    email = models.EmailField(unique=True)
    first_name = models.CharField(max_length=100, blank=True)
    last_name = models.CharField(max_length=100, blank=True)
    # Nullable only so a platform superuser can exist without a company. Such a user
    # is refused by IsTenantMember and cannot use the API.
    company = models.ForeignKey(
        Company, null=True, blank=True, on_delete=models.CASCADE, related_name="users"
    )
    # Checked on every request (core.permissions), so a role change applies at once.
    role = models.CharField(max_length=16, choices=Role.choices, default=Role.STAFF)
    # False = deactivated by an Admin: cannot log in, refresh or call the API.
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)  # Django admin site access only
    date_joined = models.DateTimeField(default=timezone.now)

    objects = UserManager()

    # Log in with email. REQUIRED_FIELDS lists extra prompts for createsuperuser.
    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []

    class Meta:
        ordering = ["email"]

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()

    def __str__(self):
        return self.email


# Defaults are module-level functions (not lambdas) so migrations can reference them.
def _default_expiry():
    return timezone.now() + timedelta(hours=settings.INVITE_TTL_HOURS)


def _token():
    # 32 random bytes from a cryptographically secure source -> ~43 URL-safe characters.
    return secrets.token_urlsafe(32)


# An Admin's invitation for a new teammate. Inherits company + created_at.
class Invitation(TenantModel):
    email = models.EmailField()
    role = models.CharField(max_length=16, choices=Role.choices, default=Role.STAFF)
    # The secret in the invite link; editable=False keeps it out of forms.
    token = models.CharField(max_length=64, unique=True, default=_token, editable=False)
    invited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    expires_at = models.DateTimeField(default=_default_expiry)
    # Set when the invite is used. Non-null means it can never be used again.
    accepted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    @property
    # Usable = not yet accepted and not expired.
    def is_valid(self) -> bool:
        return self.accepted_at is None and self.expires_at > timezone.now()

    @property
    # Status is derived from the dates rather than stored, so it can never be stale.
    def status(self) -> str:
        if self.accepted_at:
            return "ACCEPTED"
        return "PENDING" if self.expires_at > timezone.now() else "EXPIRED"

    # The link the invitee opens in the frontend (FRONTEND_URL from settings).
    def accept_url(self):
        return f"{settings.FRONTEND_URL}/accept-invite?token={self.token}"
