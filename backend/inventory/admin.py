"""Django admin pages for inventory (developers only).

The ledger and stock levels are read-only here too: changing them by hand would
bypass services.record_movement and break the ledger <-> stock level link.
"""

from django.contrib import admin

from .models import Category, Product, StockLevel, StockMovement, Supplier, Warehouse

admin.site.register([Category, Supplier, Warehouse])


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    """Purpose: Product list in the Django admin (developer tool)."""

    list_display = ["sku", "name", "company", "is_active"]
    list_filter = ["company"]


@admin.register(StockLevel)
class StockLevelAdmin(admin.ModelAdmin):
    """Purpose: Read-only stock levels in the Django admin.

    Why: Editing them by hand would bypass record_movement and break ledger consistency.
    """

    list_display = ["product", "warehouse", "quantity", "avg_cost"]

    def has_change_permission(self, request, obj=None):
        """Never allow editing stock levels in the admin."""
        return False


@admin.register(StockMovement)
class StockMovementAdmin(admin.ModelAdmin):
    """Purpose: Read-only ledger in the Django admin (no edit, no delete)."""

    list_display = ["movement_type", "product", "quantity", "from_warehouse", "to_warehouse"]

    def has_change_permission(self, request, obj=None):
        """Never allow editing movements in the admin."""
        return False

    def has_delete_permission(self, request, obj=None):
        """Never allow deleting movements in the admin."""
        return False
