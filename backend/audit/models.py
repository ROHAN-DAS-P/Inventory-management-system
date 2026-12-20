"""Audit trail: who changed what, and when, inside each company."""

from django.conf import settings
from django.db import models

from core.models import TenantModel


class AuditLog(TenantModel):
    """Append-only record of who did what and when.

    Purpose: Store one row per important change (movements, company/user changes, invites).

    Why: Inventory needs accountability: an Admin can see who changed stock or settings.

    How: A TenantModel, so each entry belongs to a company. `actor` uses SET_NULL so the entry
    survives the user; `changes` holds free-form JSON details. save() refuses updates.
    """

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
        """Newest first, with an index on (company, created_at) for the audit log page."""

        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["company", "created_at"])]

    def save(self, *args, **kwargs):
        """Save a new entry; refuse to save an existing one again.

        Purpose / Why: An audit trail that can be edited is not trustworthy, so entries are
        append-only.

        How: A row that already has a primary key exists in the database, so raise.
        """
        if self.pk is not None:
            raise ValueError("Audit log entries are immutable.")
        super().save(*args, **kwargs)

    def __str__(self):
        """Readable label for the Django admin, e.g. "movement.created StockMovement#12"."""
        return f"{self.action} {self.entity_type}#{self.entity_id}"


def record(*, company, actor, action, entity, changes=None):
    """Write an audit row. Call inside the same transaction as the change.

    Purpose: The one helper every write path uses to log a change.

    Why: Calling it inside the change's transaction means the entry and the change are saved
    together or not at all. Keyword-only arguments (*) keep call sites readable.

    How: Creates an AuditLog with the entity's class name and primary key.
    """
    return AuditLog.objects.create(
        company=company,
        actor=actor,
        action=action,
        entity_type=entity.__class__.__name__,
        entity_id=str(entity.pk),
        changes=changes or {},
    )
