"""Audit trail: who changed what, and when, inside each company."""

from django.conf import settings
from django.db import models

from core.models import TenantModel


class AuditLog(TenantModel):
    """Append-only record of who did what and when."""

    # Keep the audit row even if the user is ever removed (actor becomes null).
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    action = models.CharField(max_length=64, db_index=True)  # e.g. "movement.created"
    # What was changed, e.g. entity_type="Product", entity_id="42".
    entity_type = models.CharField(max_length=64)
    entity_id = models.CharField(max_length=64)
    # Free-form details, e.g. {"before": {...}, "after": {...}} or the movement data.
    changes = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["company", "created_at"])]

    # Append-only: creating is allowed, saving an existing row again is not.
    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise ValueError("Audit log entries are immutable.")
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.action} {self.entity_type}#{self.entity_id}"


# Keyword-only arguments (*) make call sites self-explanatory.
def record(*, company, actor, action, entity, changes=None):
    """Write an audit row. Call inside the same transaction as the change."""
    return AuditLog.objects.create(
        company=company,
        actor=actor,
        action=action,
        entity_type=entity.__class__.__name__,
        entity_id=str(entity.pk),
        changes=changes or {},
    )
