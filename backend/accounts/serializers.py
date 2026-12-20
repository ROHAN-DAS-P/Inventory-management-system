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


# Issue a fresh JWT pair for a user (used after signup and after accepting an invite).
def tokens_for(user):
    refresh = RefreshToken.for_user(user)
    return {"access": str(refresh.access_token), "refresh": str(refresh)}


# Company settings. Only name and allow_negative_stock are writable.
class CompanySerializer(serializers.ModelSerializer):
    class Meta:
        model = Company
        fields = ["id", "name", "slug", "allow_negative_stock", "created_at"]
        read_only_fields = ["id", "slug", "created_at"]


# Users as Admins see them. Email is read-only; role and is_active are editable.
class UserSerializer(serializers.ModelSerializer):
    class Meta:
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


# The current user plus their company (GET /auth/me/ and login/signup responses).
class MeSerializer(UserSerializer):
    company = CompanySerializer(read_only=True)

    class Meta(UserSerializer.Meta):
        fields = UserSerializer.Meta.fields + ["company"]


# Shared by signup and accept-invite: apply Django's password rules (length,
# common passwords, all-numeric, too similar to the email).
class _PasswordMixin:
    def validate_password(self, value):
        password_validation.validate_password(value)
        return value


# Plain Serializer (not a ModelSerializer): one request creates TWO rows.
class SignupSerializer(_PasswordMixin, serializers.Serializer):
    company_name = serializers.CharField(max_length=200)
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True, style={"input_type": "password"})
    first_name = serializers.CharField(max_length=100, required=False, allow_blank=True)
    last_name = serializers.CharField(max_length=100, required=False, allow_blank=True)

    def validate_email(self, value):
        value = value.lower()
        if User.objects.filter(email=value).exists():
            raise serializers.ValidationError("A user with this email already exists.")
        return value

    # Company and admin are created together or not at all.
    @transaction.atomic
    def create(self, validated_data):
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


# SimpleJWT's email+password -> token pair, extended to lowercase the email,
# refuse users without a company and include the user in the response.
class LoginSerializer(TokenObtainPairSerializer):
    def validate(self, attrs):
        attrs[self.username_field] = attrs.get(self.username_field, "").lower()
        # Checks the password and is_active; raises 401 on bad credentials.
        data = super().validate(attrs)
        if self.user.company_id is None:
            raise serializers.ValidationError("This account is not attached to a company.")
        data["user"] = MeSerializer(self.user).data
        return data


# POST /auth/refresh/: exchange a refresh token for a new pair.
class RefreshSerializer(TokenRefreshSerializer):
    """Refuse to refresh tokens of deactivated users."""

    def validate(self, attrs):
        # Decoding also verifies the signature and expiry (invalid -> 401).
        token = RefreshToken(attrs["refresh"])
        user_id = token.payload.get("user_id")
        if not User.objects.filter(pk=user_id, is_active=True).exists():
            raise serializers.ValidationError("User is inactive or no longer exists.")
        # Rotation is on, so this returns a NEW refresh token as well as an access token.
        return super().validate(attrs)


# Invitations as Admins see them; on create the client only sends email + role.
class InvitationSerializer(serializers.ModelSerializer):
    accept_url = serializers.SerializerMethodField()
    invited_by_email = serializers.EmailField(source="invited_by.email", read_only=True)

    class Meta:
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

    # Only show the link while it can still be used.
    def get_accept_url(self, obj) -> str | None:
        return obj.accept_url() if obj.is_valid else None

    def validate_email(self, value):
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


# POST /auth/accept-invite/. Company and role come from the invite, not the body.
class AcceptInviteSerializer(_PasswordMixin, serializers.Serializer):
    token = serializers.CharField()
    password = serializers.CharField(write_only=True, style={"input_type": "password"})
    first_name = serializers.CharField(max_length=100, required=False, allow_blank=True)
    last_name = serializers.CharField(max_length=100, required=False, allow_blank=True)

    def validate_token(self, value):
        # Same message for unknown, used and expired tokens: nothing to learn by guessing.
        invite = Invitation.objects.select_related("company").filter(token=value).first()
        if invite is None or not invite.is_valid:
            raise serializers.ValidationError("Invitation is invalid or has expired.")
        if User.objects.filter(email=invite.email).exists():
            raise serializers.ValidationError("A user with this email already exists.")
        # Hand the invite to the view, which re-checks it under a row lock.
        self.invite = invite
        return value
