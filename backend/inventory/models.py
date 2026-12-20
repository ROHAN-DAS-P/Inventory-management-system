"""Inventory data model.

Catalogue:  Category, Product, Warehouse, Supplier  (plain per-company records)
Ledger:     StockMovement - every stock change, insert-only, never edited
Read model: StockLevel    - current quantity + average cost per product per warehouse,
                            kept in step with the ledger by inventory.services

All of them inherit TenantModel, so each row has a company and is read through
``Model.objects.for_company(company)``.
"""

from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models

from core.models import TenantModel

# Decimal precision presets shared by the fields below (never floats for money/stock):
# quantities to 4 places (e.g. 0.25 kg), prices to 2, average cost to 4 so rounding
# errors do not build up over many receipts.
QTY = {"max_digits": 14, "decimal_places": 4}
MONEY = {"max_digits": 14, "decimal_places": 2}
COST = {"max_digits": 16, "decimal_places": 4}
ZERO = Decimal("0")


# Product grouping, e.g. "Electronics". Name unique within a company.
class Category(TenantModel):
    name = models.CharField(max_length=120)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "categories"
        constraints = [
            models.UniqueConstraint(fields=["company", "name"], name="uniq_category_per_company")
        ]

    def __str__(self):
        return self.name


# A stock-keeping unit. Quantities are NOT stored here: they live in StockLevel.
class Product(TenantModel):
    # Unit of measure shown next to quantities.
    class Unit(models.TextChoices):
        PIECE = "PCS", "Piece"
        BOX = "BOX", "Box"
        KG = "KG", "Kilogram"
        G = "G", "Gram"
        L = "L", "Litre"
        ML = "ML", "Millilitre"
        M = "M", "Metre"

    sku = models.CharField(max_length=64)
    name = models.CharField(max_length=200)
    category = models.ForeignKey(
        Category, null=True, blank=True, on_delete=models.SET_NULL, related_name="products"
    )
    unit = models.CharField(max_length=8, choices=Unit.choices, default=Unit.PIECE)
    # Default/list prices. The real cost of stock on hand is StockLevel.avg_cost;
    # cost_price is only a fallback when a return/adjustment arrives without a cost.
    cost_price = models.DecimalField(**MONEY, default=ZERO, validators=[MinValueValidator(ZERO)])
    selling_price = models.DecimalField(**MONEY, default=ZERO, validators=[MinValueValidator(ZERO)])
    # Low-stock threshold: total quantity <= reorder_level -> "low stock".
    reorder_level = models.DecimalField(**QTY, default=ZERO, validators=[MinValueValidator(ZERO)])
    barcode = models.CharField(max_length=64, blank=True)
    # Inactive products stay in history but cannot be used in new movements.
    is_active = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            # SKU is unique per company, so two companies may both use "A-1".
            models.UniqueConstraint(fields=["company", "sku"], name="uniq_sku_per_company")
        ]

    def __str__(self):
        return f"{self.sku} — {self.name}"


# A stock location. Code (e.g. "MAIN") is unique within a company.
class Warehouse(TenantModel):
    name = models.CharField(max_length=120)
    code = models.CharField(max_length=32)
    address = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["company", "code"], name="uniq_warehouse_code")
        ]

    def __str__(self):
        return f"{self.code} — {self.name}"


# Who we buy from; optionally linked to purchase movements.
class Supplier(TenantModel):
    name = models.CharField(max_length=200)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=40, blank=True)
    address = models.TextField(blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


# What a movement means, and which warehouse fields it uses:
#   PURCHASE_IN  -> to_warehouse        (stock arrives from a supplier, with a cost)
#   SALE_OUT     -> from_warehouse      (stock leaves to a customer)
#   TRANSFER     -> from + to           (moves between two of our warehouses)
#   ADJUSTMENT   -> from OR to          (stock-take correction: down or up)
#   RETURN       -> to_warehouse        (a customer brings stock back)
class MovementType(models.TextChoices):
    PURCHASE_IN = "PURCHASE_IN", "Purchase in"
    SALE_OUT = "SALE_OUT", "Sale out"
    TRANSFER = "TRANSFER", "Transfer"
    ADJUSTMENT = "ADJUSTMENT", "Adjustment"
    RETURN = "RETURN", "Customer return"


# Raised when code tries to edit or delete a ledger row.
class ImmutableError(Exception):
    pass


class StockMovement(TenantModel):
    """Insert-only ledger row. Quantity is always positive; direction comes from the
    warehouse fields (from = stock leaves, to = stock arrives)."""

    movement_type = models.CharField(max_length=16, choices=MovementType.choices, db_index=True)
    # PROTECT everywhere: a product/warehouse/supplier/user that appears in the ledger
    # cannot be deleted (the API turns that into a 409; deactivate instead).
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="movements")
    from_warehouse = models.ForeignKey(
        Warehouse, null=True, blank=True, on_delete=models.PROTECT, related_name="outgoing"
    )
    to_warehouse = models.ForeignKey(
        Warehouse, null=True, blank=True, on_delete=models.PROTECT, related_name="incoming"
    )
    quantity = models.DecimalField(**QTY)
    # Cost per unit at the time of the movement (a snapshot: later price changes do
    # not rewrite history). Purchases supply it; outbound movements copy the avg cost.
    unit_cost = models.DecimalField(**COST, default=ZERO)
    supplier = models.ForeignKey(
        Supplier, null=True, blank=True, on_delete=models.PROTECT, related_name="movements"
    )
    # Free text, e.g. an invoice or order number.
    reference = models.CharField(max_length=100, blank=True)
    note = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [
            # Speed up the two most common queries: history by date, and filtering by type.
            models.Index(fields=["company", "created_at"]),
            models.Index(fields=["company", "movement_type"]),
        ]
        # Database-level guarantees, enforced even if application code has a bug.
        constraints = [
            models.CheckConstraint(
                condition=models.Q(quantity__gt=0), name="movement_qty_positive"
            ),
            models.CheckConstraint(
                condition=models.Q(from_warehouse__isnull=False)
                | models.Q(to_warehouse__isnull=False),
                name="movement_has_warehouse",
            ),
        ]

    # Insert-only: a row with a pk already exists, so saving it again is refused.
    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise ImmutableError("Stock movements are immutable; record a new movement instead.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ImmutableError("Stock movements cannot be deleted.")

    @property
    # quantity x unit_cost, rounded to cents (shown in history tables).
    def total_cost(self):
        return (self.quantity * self.unit_cost).quantize(Decimal("0.01"))


class StockLevel(TenantModel):
    """Denormalised current quantity + weighted average cost per product per warehouse.
    Written only by ``inventory.services.record_movement`` inside the movement's transaction."""

    # One row per (product, warehouse) pair (see the unique constraint below). It is a
    # cache of the ledger: rebuild_stock_levels can recreate it from StockMovement.
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="stock_levels")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.CASCADE, related_name="stock_levels")
    quantity = models.DecimalField(**QTY, default=ZERO)
    avg_cost = models.DecimalField(**COST, default=ZERO)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["product__name"]
        constraints = [
            models.UniqueConstraint(fields=["product", "warehouse"], name="uniq_stock_level")
        ]

    @property
    # Stock value of this slot = quantity x average cost.
    def value(self):
        return (self.quantity * self.avg_cost).quantize(Decimal("0.01"))
