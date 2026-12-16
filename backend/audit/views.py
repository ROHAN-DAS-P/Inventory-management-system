from rest_framework import serializers

from core.permissions import IsAdmin
from core.views import TenantReadOnlyViewSet

from .models import AuditLog


class AuditLogSerializer(serializers.ModelSerializer):
    actor_email = serializers.EmailField(source="actor.email", read_only=True, default=None)

    class Meta:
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
    queryset = AuditLog.objects.select_related("actor")
    serializer_class = AuditLogSerializer
    permission_classes = [IsAdmin]
    filterset_fields = ["action", "entity_type", "actor"]
    search_fields = ["action", "entity_type", "entity_id"]
    ordering_fields = ["created_at"]
