"""Accounts API: auth endpoints, the current user, company settings, users, invites.

Endpoints (all under /api/v1/):
  POST auth/signup/, auth/login/, auth/refresh/, auth/accept-invite/  public, rate-limited
  GET  auth/me/                                                       any member
  GET/PATCH company/                                                  read any, write Admin
  GET/PATCH users/, GET/POST/DELETE invitations/                      Admin only
  GET  health/                                                        public liveness check
"""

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
    """Purpose: Mixin for public auth endpoints (signup, login, refresh, accept-invite).

    Why: They must work without a token, but must be rate-limited to slow down password guessing and
    signup spam.

    How: No authentication classes (an expired token in the header must not break login), AllowAny,
    and the "auth" throttle scope (10/min by default).
    """

    # Skip JWT parsing: an expired token in the header must not break login.
    authentication_classes = []
    permission_classes = [permissions.AllowAny]
    throttle_scope = "auth"

    def get_throttles(self):
        """Return the scoped throttle for this view.

        Why: Throttling is not enabled project-wide, so these views opt in explicitly.
        """
        from rest_framework.throttling import ScopedRateThrottle

        return [ScopedRateThrottle()]


class SignupView(_PublicThrottled, generics.GenericAPIView):
    """Purpose: POST /auth/signup/: create a company and its first Admin, then log in.

    How: SignupSerializer validates and creates both rows, an audit entry records it, and the
    response contains a token pair and the user (201 Created).
    """

    serializer_class = SignupSerializer

    def post(self, request):
        """Validate the signup, create company + Admin, audit it, return tokens and user."""
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        # SignupSerializer.create() makes the company and the admin in one transaction.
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
    """Purpose: POST /auth/login/: SimpleJWT's login view using our LoginSerializer."""

    serializer_class = LoginSerializer


class RefreshView(_PublicThrottled, TokenRefreshView):
    """Purpose: POST /auth/refresh/: new token pair; refused for deactivated users."""

    serializer_class = RefreshSerializer


class AcceptInviteView(_PublicThrottled, generics.GenericAPIView):
    """Purpose: POST /auth/accept-invite/: create the invited user and log them in.

    Why: An invite must be usable exactly once, even if the link is submitted twice at the same
    moment.

    How: Validates the body, then in one transaction locks the invite row, re-checks it, creates the
    user with the invite's company and role, marks it accepted and audits it.
    """

    serializer_class = AcceptInviteSerializer

    def post(self, request):
        """Accept the invitation atomically and return a token pair and the new user.

        How: select_for_update() locks the invite row, so a second concurrent request waits, then
        sees accepted_at set and is rejected.
        """
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        with transaction.atomic():
            # Lock the invite row, then re-check it. If two requests use the same link at the
            # same time, the second waits here and then sees accepted_at set -> rejected.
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
            # Mark the invite used in the same transaction as creating the user.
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
    """Purpose: GET /auth/me/: who am I? Returns the current user and company.

    Why: After a page reload the frontend has only tokens; it calls this to restore the session and
    learn the role.
    """

    serializer_class = MeSerializer

    def get_object(self):
        """Return the authenticated user (there is no id in the URL)."""
        return self.request.user


class CompanyView(generics.RetrieveUpdateAPIView):
    """The caller's own company. Admins may change name / negative-stock policy.

    Purpose: GET/PATCH /company/.

    Why: There is no id in the URL: a user can only ever read or change their own company.

    How: ReadAnyWriteAdmin (read any member, write Admin); only GET and PATCH are allowed. Changes
    are audited with before/after values.
    """

    serializer_class = CompanySerializer
    permission_classes = [ReadAnyWriteAdmin]
    http_method_names = ["get", "patch", "head", "options"]

    def get_object(self):
        """Return the caller's company."""
        return self.request.user.company

    def perform_update(self, serializer):
        """Save the change and audit exactly which fields changed.

        How: Serialises the company before and after saving and records {field: [old, new]} in the
        same transaction.
        """
        # Snapshot before/after so the audit log records exactly which fields changed,
        # as {field: [old, new]}.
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
    """Admins list users, change roles and (de)activate. Users are created via invites.

    Purpose: /users/: list, retrieve and PATCH only.

    Why: No create (users join through invitations) and no delete (deactivate instead, so their
    movements and audit entries stay attributable).

    How: Mixins choose the allowed actions; IsAdmin restricts it to Admins.
    """

    queryset = User.objects.all()
    serializer_class = UserSerializer
    permission_classes = [IsAdmin]
    http_method_names = ["get", "patch", "head", "options"]
    filterset_fields = ["role", "is_active"]
    search_fields = ["email", "first_name", "last_name"]
    ordering_fields = ["email", "date_joined", "role"]

    def get_queryset(self):
        """Return the users of the caller's company only.

        Why: User is not a TenantModel (it has a plain manager), so there is no for_company(); the
        company filter is written out explicitly.
        """
        # (User is not a TenantModel, so there is no for_company(); filter by hand.)
        # User has a plain manager, so scope explicitly.
        if getattr(self, "swagger_fake_view", False):
            return User.objects.none()
        return User.objects.filter(company=self.request.user.company)

    def perform_update(self, serializer):
        """Change a user's role or active flag, with a self-lockout guard and an audit entry.

        Why: An Admin must not demote or deactivate themselves, which could leave the company with
        no Admin.

        How: Compares the requested role/active values with the current ones, raises if the target
        is the caller, then saves and records a role_changed / status_changed entry.
        """
        user = serializer.instance
        before = {"role": user.role, "is_active": user.is_active}
        new_role = serializer.validated_data.get("role", user.role)
        new_active = serializer.validated_data.get("is_active", user.is_active)

        # Stop an Admin locking themselves out (and possibly leaving no Admin at all).
        if user == self.request.user and (new_role != Role.ADMIN or not new_active):
            raise ValidationError("You cannot demote or deactivate yourself.")

        with transaction.atomic():
            updated = serializer.save()
            after = {"role": updated.role, "is_active": updated.is_active}
            diff = {k: [before[k], after[k]] for k in after if before[k] != after[k]}
            if diff:
                # Pick a specific audit action name for the kind of change.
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
    """Purpose: /invitations/: list, create and delete (revoke) invitations. Admins only.

    How: Mixins choose the allowed actions; TenantScopedMixin keeps it to the caller's company.
    """

    queryset = Invitation.objects.select_related("invited_by")
    serializer_class = InvitationSerializer
    permission_classes = [IsAdmin]
    filterset_fields = ["role"]
    search_fields = ["email"]

    def perform_create(self, serializer):
        """Create the invitation with the caller's company and the caller as inviter.

        Why: The client only chooses email and role. There is no email sending in the MVP, so the
        link is logged and also returned to the Admin in the response.
        """
        with transaction.atomic():
            # The server sets company and inviter; the client only sends email and role.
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
        """Revoke a pending invitation (its link stops working); accepted ones stay.

        Why: An accepted invitation is history; deleting it would lose who invited whom.
        """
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
    """Purpose: GET /api/v1/health/: liveness check for Docker or monitoring.

    How: Public, no database access, hidden from Swagger (extend_schema(exclude=True)).
    """

    authentication_classes = []
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        """Return {"status": "ok"}."""
        return Response({"status": "ok"})
