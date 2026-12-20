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
    """The tenant.

    Purpose: One row per customer company; every other business row points to one.

    Why: It is the unit of isolation: users only ever see data of their own company. It is not a
    TenantModel because it *is* the tenant.

    How: name, a unique slug generated on first save, and allow_negative_stock, the policy read by
    inventory.services when stock would go below zero.
    """

    name = models.CharField(max_length=200)
    # URL-friendly unique name, generated from the company name in save().
    slug = models.SlugField(max_length=220, unique=True)
    # Company policy read by inventory.services: may stock go below zero?
    allow_negative_stock = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        """Plural name shown in the Django admin ("companies")."""

        verbose_name_plural = "companies"

    def __str__(self):
        """Readable label (the company name) for the admin and logs."""
        return self.name

    def save(self, *args, **kwargs):
        """Save the company, generating a unique slug the first time.

        Purpose / Why: A URL-friendly unique identifier without asking the user for one.

        How: slugify(name), then append -2, -3, ... until no other company uses it.
        """
        # First save only: build a slug from the name and add -2, -3, ... until it is unique.
        if not self.slug:
            base = slugify(self.name)[:200] or "company"
            slug, n = base, 1
            while Company.objects.filter(slug=slug).exists():
                n += 1
                slug = f"{base}-{n}"
            self.slug = slug
        super().save(*args, **kwargs)


class Role(models.TextChoices):
    """Purpose: The three user roles, stored on User.role.

    Why: Permissions are role based: ADMIN > MANAGER > STAFF (ranked in core.permissions).

    How: TextChoices gives Role.ADMIN == "ADMIN" plus a readable label ("Admin").
    """

    ADMIN = "ADMIN", "Admin"
    MANAGER = "MANAGER", "Manager"
    STAFF = "STAFF", "Staff"


class UserManager(BaseUserManager):
    """Purpose: Creates users (User.objects.create_user / create_superuser).

    Why: We log in with email instead of a username, so Django's default manager does not fit; this
    one normalises the email and hashes the password.

    How: Subclass of BaseUserManager; use_in_migrations lets migrations use it.
    """

    use_in_migrations = True

    def create_user(self, email, password=None, **extra):
        """Create and save a user with a hashed password.

        How: Requires an email, stores it lowercase (so "Ann@X.com" and "ann@x.com" are one user),
        and hashes the password with set_password(); plain text is never stored.
        """
        if not email:
            raise ValueError("Email is required")
        # Emails are stored lowercase so "Ann@X.com" and "ann@x.com" are the same user.
        user = self.model(email=self.normalize_email(email).lower(), **extra)
        # set_password() hashes the password; the plain text is never stored.
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **extra):
        """Create a Django-admin superuser (is_staff + is_superuser).

        Note: a superuser without a company cannot use the API (IsTenantMember refuses it).
        """
        extra.setdefault("is_staff", True)
        extra.setdefault("is_superuser", True)
        return self.create_user(email, password, **extra)


class User(AbstractBaseUser, PermissionsMixin):
    """Email-login user. Email is globally unique: one user belongs to exactly one company.

    Purpose: The account that logs in and calls the API.

    Why: Each request's company and role come from here, so the API never trusts the client to say
    which company it is acting for.

    How: AbstractBaseUser supplies password hashing and last_login; PermissionsMixin adds
    is_superuser and groups (used by the Django admin only). `company` is nullable only for
    superusers; `role` and `is_active` are checked on every request.
    """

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
        """Default ordering: alphabetical by email."""

        ordering = ["email"]

    @property
    def full_name(self) -> str:
        """Purpose: First and last name joined, or "" when neither is set (shown in the UI)."""
        return f"{self.first_name} {self.last_name}".strip()

    def __str__(self):
        """Readable label: the user's email."""
        return self.email


def _default_expiry():
    """Return the default expiry time of a new invitation (now + INVITE_TTL_HOURS).

    Why a function: Django calls it for each new row; a module-level function (not a lambda) can be
    referenced by migrations.
    """
    return timezone.now() + timedelta(hours=settings.INVITE_TTL_HOURS)


def _token():
    """Return a new random invitation token.

    Why: The token is the only secret in an invite link, so it must be unguessable.

    How: secrets.token_urlsafe(32): 32 cryptographically secure random bytes, URL-safe.
    """
    # 32 random bytes from a cryptographically secure source -> ~43 URL-safe characters.
    return secrets.token_urlsafe(32)


class Invitation(TenantModel):
    """Purpose: An Admin's invitation for a new teammate to join the company with a role.

    Why: Users join an existing company only by invitation, so company and role are decided by an
    Admin, not by the person signing up.

    How: A TenantModel with email, role, a unique random token, the inviter and an expiry.
    accepted_at is set when the link is used; after that the invite can never be used again.
    """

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
        """Newest invitations first."""

        ordering = ["-created_at"]

    @property
    # Usable = not yet accepted and not expired.
    def is_valid(self) -> bool:
        """Purpose: True while the invite can still be used (not accepted and not expired)."""
        return self.accepted_at is None and self.expires_at > timezone.now()

    @property
    # Status is derived from the dates rather than stored, so it can never be stale.
    def status(self) -> str:
        """Purpose: "ACCEPTED", "PENDING" or "EXPIRED", shown in the users page.

        Why: Calculated from the dates rather than stored, so it can never be out of date.
        """
        if self.accepted_at:
            return "ACCEPTED"
        return "PENDING" if self.expires_at > timezone.now() else "EXPIRED"

    def accept_url(self):
        """Purpose: The link the invitee opens: <FRONTEND_URL>/accept-invite?token=<token>."""
        return f"{settings.FRONTEND_URL}/accept-invite?token={self.token}"
