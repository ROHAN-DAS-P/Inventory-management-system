"""Serializers for accounts: they validate request bodies and shape JSON responses.

A serializer converts between JSON and Python objects. ``is_valid()`` runs field
checks and the ``validate_<field>()`` methods below; ``save()`` calls ``create()``.
"""

from django.contrib.auth import password_validation
from django.db import transaction
from django.utils import timezone
from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer, TokenRefreshSerializer
from rest_framework_simplejwt.tokens import RefreshToken

from .models import Company, Invitation, Role, User


def tokens_for(user):
    """Issue a new JWT pair for `user`: {"access": ..., "refresh": ...}.

    Purpose: Log a user in straight after signup or accepting an invite.

    Why: Those flows create the user, so there is no password check left to do; the user should land
    in the app already authenticated.

    How: SimpleJWT's RefreshToken.for_user() signs a refresh token; its .access_token is the
    matching short-lived access token.
    """
    refresh = RefreshToken.for_user(user)
    return {"access": str(refresh.access_token), "refresh": str(refresh)}


class CompanySerializer(serializers.ModelSerializer):
    """Purpose: JSON shape of the company (GET/PATCH /company/).

    Why: Admins may change only the name and the negative-stock policy.

    How: id, slug and created_at are read-only; the rest is writable.
    """

    class Meta:
        """Model, exposed fields and which of them are read-only."""

        model = Company
        fields = ["id", "name", "slug", "allow_negative_stock", "created_at"]
        read_only_fields = ["id", "slug", "created_at"]


class UserSerializer(serializers.ModelSerializer):
    """Purpose: A user as Admins see and edit them (GET/PATCH /users/).

    Why: Admins change role and active status; the email is the login and stays fixed.

    How: ModelSerializer; email, full_name, date_joined and last_login are read-only.
    """

    class Meta:
        """Model, exposed fields and which of them are read-only."""

        model = User
        fields = [
            "id",
            "email",
            "first_name",
            "last_name",
            "full_name",
            "role",
            "is_active",
            "date_joined",
            "last_login",
        ]
        read_only_fields = ["id", "email", "full_name", "date_joined", "last_login"]


class MeSerializer(UserSerializer):
    """Purpose: The current user plus their company (GET /auth/me/, login and signup).

    Why: The frontend needs both in one call to show the company name and decide by role what to
    display.

    How: UserSerializer with a nested read-only CompanySerializer.
    """

    company = CompanySerializer(read_only=True)

    class Meta(UserSerializer.Meta):
        """UserSerializer's fields plus "company"."""

        fields = UserSerializer.Meta.fields + ["company"]


class _PasswordMixin:
    """Purpose: Shared password validation for signup and accept-invite.

    Why: Both create a password, so both must follow the same rules.

    How: validate_password() runs Django's AUTH_PASSWORD_VALIDATORS (minimum length, common
    passwords, all-numeric, too similar to the user's details).
    """

    def validate_password(self, value):
        """Raise a validation error if the password breaks Django's password rules."""
        password_validation.validate_password(value)
        return value


class SignupSerializer(_PasswordMixin, serializers.Serializer):
    """Purpose: Validates POST /auth/signup/ and creates a company with its first Admin.

    Why: A plain Serializer (not a ModelSerializer) because one request creates two rows.

    How: validate_email() rejects used emails; create() makes both rows in one transaction.
    """

    company_name = serializers.CharField(max_length=200)
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, style={"input_type": "password"})
    first_name = serializers.CharField(max_length=100, required=False, allow_blank=True)
    last_name = serializers.CharField(max_length=100, required=False, allow_blank=True)

    def validate_email(self, value):
        """Lowercase the email and reject it if a user already has it.

        Why: Emails are unique across the system (one user belongs to one company).
        """
        value = value.lower()
        if User.objects.filter(email=value).exists():
            raise serializers.ValidationError("A user with this email already exists.")
        return value

    @transaction.atomic
    def create(self, validated_data):
        """Create the company and its Admin user together.

        Why: @transaction.atomic: if creating the user fails, the company is rolled back too, so
        there is never a company without an Admin.

        How: Company first, then create_user() with role ADMIN in that company.
        """
        company = Company.objects.create(name=validated_data["company_name"])
        return User.objects.create_user(
            email=validated_data["email"],
            password=validated_data["password"],
            first_name=validated_data.get("first_name", ""),
            last_name=validated_data.get("last_name", ""),
            company=company,
            # Whoever signs up a company becomes its first Admin.
            role=Role.ADMIN,
        )


class LoginSerializer(TokenObtainPairSerializer):
    """Purpose: POST /auth/login/: check email + password and return a token pair + user.

    Why: SimpleJWT's serializer does the password and is_active checks; we extend it for our rules.

    How: Lowercases the email, refuses accounts without a company, adds the user (with company and
    role) to the response so the frontend needs no extra call.
    """

    def validate(self, attrs):
        """Authenticate, then add the user's details to the token response."""
        attrs[self.username_field] = attrs.get(self.username_field, "").lower()
        # Checks the password and is_active; raises 401 on bad credentials.
        data = super().validate(attrs)
        if self.user.company_id is None:
            raise serializers.ValidationError("This account is not attached to a company.")
        data["user"] = MeSerializer(self.user).data
        return data


class RefreshSerializer(TokenRefreshSerializer):
    """Refuse to refresh tokens of deactivated users.

    Purpose: POST /auth/refresh/: exchange a refresh token for a new pair.

    Why: SimpleJWT would refresh any valid token. A deactivated user must be locked out immediately,
    not only when their refresh token expires (7 days later).

    How: Decodes the token (which verifies signature and expiry), checks the user is still active,
    then lets SimpleJWT issue the new pair (rotation returns a new refresh token).
    """

    def validate(self, attrs):
        """Check the token's user is active, then issue a new token pair."""
        # Decoding also verifies the signature and expiry (invalid -> 401).
        token = RefreshToken(attrs["refresh"])
        user_id = token.payload.get("user_id")
        if not User.objects.filter(pk=user_id, is_active=True).exists():
            raise serializers.ValidationError("User is inactive or no longer exists.")
        # Rotation is on, so this returns a NEW refresh token as well as an access token.
        return super().validate(attrs)


class InvitationSerializer(serializers.ModelSerializer):
    """Purpose: JSON shape of invitations (GET/POST /invitations/).

    Why: On create the client sends only email and role; company and inviter are set by the view,
    and the token never appears except inside accept_url.

    How: ModelSerializer with read-only status, dates, inviter email and accept_url.
    """

    accept_url = serializers.SerializerMethodField()
    invited_by_email = serializers.EmailField(source="invited_by.email", read_only=True)

    class Meta:
        """Model, exposed fields and which of them are read-only."""

        model = Invitation
        fields = [
            "id",
            "email",
            "role",
            "status",
            "expires_at",
            "accepted_at",
            "created_at",
            "invited_by_email",
            "accept_url",
        ]
        read_only_fields = ["id", "status", "expires_at", "accepted_at", "created_at"]

    def get_accept_url(self, obj) -> str | None:
        """Purpose: The invite link, but only while it can still be used (else None)."""
        return obj.accept_url() if obj.is_valid else None

    def validate_email(self, value):
        """Lowercase the email; reject existing users and duplicate pending invites.

        Why: An email can belong to only one user, and two live links for one person would be
        confusing. Re-inviting is allowed after the previous invite expired or was revoked.
        """
        value = value.lower()
        if User.objects.filter(email=value).exists():
            raise serializers.ValidationError("A user with this email already exists.")
        company = self.context["request"].user.company
        # Re-inviting is allowed once the previous invite expired or was revoked.
        if (
            Invitation.objects.for_company(company)
            .filter(email=value, accepted_at__isnull=True, expires_at__gt=timezone.now())
            .exists()
        ):
            raise serializers.ValidationError("A pending invitation already exists.")
        return value


class AcceptInviteSerializer(_PasswordMixin, serializers.Serializer):
    """Purpose: Validates POST /auth/accept-invite/ (token, password, optional names).

    Why: The body has no email, company or role: those come from the invitation, so the invitee
    cannot choose a different company or a higher role.

    How: validate_token() finds a valid invite and stores it on self.invite for the view.
    """

    token = serializers.CharField()
    password = serializers.CharField(write_only=True, style={"input_type": "password"})
    first_name = serializers.CharField(max_length=100, required=False, allow_blank=True)
    last_name = serializers.CharField(max_length=100, required=False, allow_blank=True)

    def validate_token(self, value):
        """Find the invitation for this token and check it can still be used.

        Why: The same error for unknown, used and expired tokens, so guessing reveals nothing.

        How: Looks the token up, checks is_valid and that the email has no account yet, then keeps
        the invite on self.invite. The view re-checks it under a row lock.
        """
        # Same message for unknown, used and expired tokens: nothing to learn by guessing.
        invite = Invitation.objects.select_related("company").filter(token=value).first()
        if invite is None or not invite.is_valid:
            raise serializers.ValidationError("Invitation is invalid or has expired.")
        if User.objects.filter(email=invite.email).exists():
            raise serializers.ValidationError("A user with this email already exists.")
        # Hand the invite to the view, which re-checks it under a row lock.
        self.invite = invite
        return value
