from django.contrib.auth import password_validation
from django.db import transaction
from django.utils import timezone
from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer, TokenRefreshSerializer
from rest_framework_simplejwt.tokens import RefreshToken

from .models import Company, Invitation, Role, User


def tokens_for(user):
    refresh = RefreshToken.for_user(user)
    return {"access": str(refresh.access_token), "refresh": str(refresh)}


class CompanySerializer(serializers.ModelSerializer):
    class Meta:
        model = Company
        fields = ["id", "name", "slug", "allow_negative_stock", "created_at"]
        read_only_fields = ["id", "slug", "created_at"]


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


class MeSerializer(UserSerializer):
    company = CompanySerializer(read_only=True)

    class Meta(UserSerializer.Meta):
        fields = UserSerializer.Meta.fields + ["company"]


class _PasswordMixin:
    def validate_password(self, value):
        password_validation.validate_password(value)
        return value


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

    @transaction.atomic
    def create(self, validated_data):
        company = Company.objects.create(name=validated_data["company_name"])
        return User.objects.create_user(
            email=validated_data["email"],
            password=validated_data["password"],
            first_name=validated_data.get("first_name", ""),
            last_name=validated_data.get("last_name", ""),
            company=company,
            role=Role.ADMIN,
        )


class LoginSerializer(TokenObtainPairSerializer):
    def validate(self, attrs):
        attrs[self.username_field] = attrs.get(self.username_field, "").lower()
        data = super().validate(attrs)
        if self.user.company_id is None:
            raise serializers.ValidationError("This account is not attached to a company.")
        data["user"] = MeSerializer(self.user).data
        return data


class RefreshSerializer(TokenRefreshSerializer):
    """Refuse to refresh tokens of deactivated users."""

    def validate(self, attrs):
        token = RefreshToken(attrs["refresh"])
        user_id = token.payload.get("user_id")
        if not User.objects.filter(pk=user_id, is_active=True).exists():
            raise serializers.ValidationError("User is inactive or no longer exists.")
        return super().validate(attrs)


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


class AcceptInviteSerializer(_PasswordMixin, serializers.Serializer):
    token = serializers.CharField()
    password = serializers.CharField(write_only=True, style={"input_type": "password"})
    first_name = serializers.CharField(max_length=100, required=False, allow_blank=True)
    last_name = serializers.CharField(max_length=100, required=False, allow_blank=True)

    def validate_token(self, value):
        invite = Invitation.objects.select_related("company").filter(token=value).first()
        if invite is None or not invite.is_valid:
            raise serializers.ValidationError("Invitation is invalid or has expired.")
        if User.objects.filter(email=invite.email).exists():
            raise serializers.ValidationError("A user with this email already exists.")
        self.invite = invite
        return value
