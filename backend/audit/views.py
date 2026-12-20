"""Read-only audit log API for Admins: GET /api/v1/audit-logs/."""

from rest_framework import serializers

from core.permissions import IsAdmin
from core.views import TenantReadOnlyViewSet

from .models import AuditLog


class AuditLogSerializer(serializers.ModelSerializer):
    """Purpose: JSON shape of an audit entry, including the actor's email.

    Why: The UI shows who did it without looking the user up separately.

    How: ModelSerializer; actor_email reads actor.email (None if the user is gone).
    """

    # Show the actor's email next to their id, so the UI need not look it up.
    actor_email = serializers.EmailField(source="actor.email", read_only=True, default=None)

    class Meta:
        """Model and fields exposed by the API."""

        model = AuditLog
        fields = [
            "id",
            "actor",
            "actor_email",
            "action",
            "entity_type",
            "entity_id",
            "changes",
            "created_at",
        ]


class AuditLogViewSet(TenantReadOnlyViewSet):
    """Purpose: GET /api/v1/audit-logs/ (list and detail), Admins only, read-only.

    Why: Read-only because the audit trail must never be changed through the API.

    How: TenantReadOnlyViewSet (company-scoped) + IsAdmin. select_related("actor") loads the users
    in the same query; filter with ?action=, ?entity_type=, ?actor=.
    """

    # select_related joins the user in the same query (avoids one query per row).
    queryset = AuditLog.objects.select_related("actor")
    serializer_class = AuditLogSerializer
    permission_classes = [IsAdmin]
    # ?action=..., ?entity_type=..., ?actor=<user id>; ?search= on the fields below.
    filterset_fields = ["action", "entity_type", "actor"]
    search_fields = ["action", "entity_type", "entity_id"]
    ordering_fields = ["created_at"]
