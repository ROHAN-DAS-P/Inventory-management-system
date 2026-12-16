import logging

from django.db import transaction
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import generics, mixins, permissions, status, viewsets
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from audit.models import record
from core.permissions import IsAdmin, ReadAnyWriteAdmin
from core.views import TenantScopedMixin

from .models import Invitation, Role, User
from .serializers import (
    AcceptInviteSerializer,
    CompanySerializer,
    InvitationSerializer,
    LoginSerializer,
    MeSerializer,
    RefreshSerializer,
    SignupSerializer,
    UserSerializer,
    tokens_for,
)

logger = logging.getLogger(__name__)


class _PublicThrottled:
    authentication_classes = []
    permission_classes = [permissions.AllowAny]
    throttle_scope = "auth"

    def get_throttles(self):
        from rest_framework.throttling import ScopedRateThrottle

        return [ScopedRateThrottle()]


class SignupView(_PublicThrottled, generics.GenericAPIView):
    serializer_class = SignupSerializer

    def post(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        record(
            company=user.company,
            actor=user,
            action="company.created",
            entity=user.company,
            changes={"name": user.company.name, "admin": user.email},
        )
        return Response(
            {**tokens_for(user), "user": MeSerializer(user).data}, status=status.HTTP_201_CREATED
        )


class LoginView(_PublicThrottled, TokenObtainPairView):
    serializer_class = LoginSerializer


class RefreshView(_PublicThrottled, TokenRefreshView):
    serializer_class = RefreshSerializer


class AcceptInviteView(_PublicThrottled, generics.GenericAPIView):
    serializer_class = AcceptInviteSerializer

    def post(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        with transaction.atomic():
            invite = Invitation.objects.select_for_update().get(pk=serializer.invite.pk)
            if not invite.is_valid:
                raise ValidationError({"token": ["Invitation is invalid or has expired."]})
            user = User.objects.create_user(
                email=invite.email,
                password=data["password"],
                first_name=data.get("first_name", ""),
                last_name=data.get("last_name", ""),
                company=invite.company,
                role=invite.role,
            )
            invite.accepted_at = timezone.now()
            invite.save(update_fields=["accepted_at"])
            record(
                company=invite.company,
                actor=user,
                action="invite.accepted",
                entity=user,
                changes={"email": user.email, "role": user.role},
            )
        return Response(
            {**tokens_for(user), "user": MeSerializer(user).data}, status=status.HTTP_201_CREATED
        )


class MeView(generics.RetrieveAPIView):
    serializer_class = MeSerializer

    def get_object(self):
        return self.request.user


class CompanyView(generics.RetrieveUpdateAPIView):
    """The caller's own company. Admins may change name / negative-stock policy."""

    serializer_class = CompanySerializer
    permission_classes = [ReadAnyWriteAdmin]
    http_method_names = ["get", "patch", "head", "options"]

    def get_object(self):
        return self.request.user.company

    def perform_update(self, serializer):
        before = CompanySerializer(serializer.instance).data
        with transaction.atomic():
            company = serializer.save()
            after = CompanySerializer(company).data
            diff = {k: [before[k], after[k]] for k in after if before.get(k) != after[k]}
            record(
                company=company,
                actor=self.request.user,
                action="company.updated",
                entity=company,
                changes=diff,
            )


class UserViewSet(
    TenantScopedMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet,
):
    """Admins list users, change roles and (de)activate. Users are created via invites."""

    queryset = User.objects.all()
    serializer_class = UserSerializer
    permission_classes = [IsAdmin]
    http_method_names = ["get", "patch", "head", "options"]
    filterset_fields = ["role", "is_active"]
    search_fields = ["email", "first_name", "last_name"]
    ordering_fields = ["email", "date_joined", "role"]

    def get_queryset(self):
        # User has a plain manager, so scope explicitly.
        if getattr(self, "swagger_fake_view", False):
            return User.objects.none()
        return User.objects.filter(company=self.request.user.company)

    def perform_update(self, serializer):
        user = serializer.instance
        before = {"role": user.role, "is_active": user.is_active}
        new_role = serializer.validated_data.get("role", user.role)
        new_active = serializer.validated_data.get("is_active", user.is_active)

        if user == self.request.user and (new_role != Role.ADMIN or not new_active):
            raise ValidationError("You cannot demote or deactivate yourself.")

        with transaction.atomic():
            updated = serializer.save()
            after = {"role": updated.role, "is_active": updated.is_active}
            diff = {k: [before[k], after[k]] for k in after if before[k] != after[k]}
            if diff:
                action = "user.role_changed" if "role" in diff else "user.status_changed"
                if "role" in diff and "is_active" in diff:
                    action = "user.updated"
                record(
                    company=updated.company,
                    actor=self.request.user,
                    action=action,
                    entity=updated,
                    changes={"email": updated.email, **diff},
                )


class InvitationViewSet(
    TenantScopedMixin,
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    queryset = Invitation.objects.select_related("invited_by")
    serializer_class = InvitationSerializer
    permission_classes = [IsAdmin]
    filterset_fields = ["role"]
    search_fields = ["email"]

    def perform_create(self, serializer):
        with transaction.atomic():
            invite = serializer.save(company=self.get_company(), invited_by=self.request.user)
            record(
                company=invite.company,
                actor=self.request.user,
                action="invite.created",
                entity=invite,
                changes={"email": invite.email, "role": invite.role},
            )
        # No SMTP in the MVP: the link is logged (and returned to the admin in the response).
        logger.info("Invitation for %s: %s", invite.email, invite.accept_url())

    def perform_destroy(self, instance):
        if instance.accepted_at:
            raise ValidationError("Accepted invitations cannot be revoked.")
        record(
            company=instance.company,
            actor=self.request.user,
            action="invite.revoked",
            entity=instance,
            changes={"email": instance.email},
        )
        instance.delete()


@extend_schema(exclude=True)
class HealthView(APIView):
    authentication_classes = []
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        return Response({"status": "ok"})
