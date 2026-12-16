from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models

from core.models import TenantModel

QTY = {"max_digits": 14, "decimal_places": 4}
MONEY = {"max_digits": 14, "decimal_places": 2}
COST = {"max_digits": 16, "decimal_places": 4}
ZERO = Decimal("0")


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


class Product(TenantModel):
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
    cost_price = models.DecimalField(**MONEY, default=ZERO, validators=[MinValueValidator(ZERO)])
    selling_price = models.DecimalField(**MONEY, default=ZERO, validators=[MinValueValidator(ZERO)])
    reorder_level = models.DecimalField(**QTY, default=ZERO, validators=[MinValueValidator(ZERO)])
    barcode = models.CharField(max_length=64, blank=True)
    is_active = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["company", "sku"], name="uniq_sku_per_company")
        ]

    def __str__(self):
        return f"{self.sku} — {self.name}"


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


class Supplier(TenantModel):
    name = models.CharField(max_length=200)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=40, blank=True)
    address = models.TextField(blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class MovementType(models.TextChoices):
    PURCHASE_IN = "PURCHASE_IN", "Purchase in"
    SALE_OUT = "SALE_OUT", "Sale out"
    TRANSFER = "TRANSFER", "Transfer"
    ADJUSTMENT = "ADJUSTMENT", "Adjustment"
    RETURN = "RETURN", "Customer return"


class ImmutableError(Exception):
    pass


class StockMovement(TenantModel):
    """Insert-only ledger row. Quantity is always positive; direction comes from the
    warehouse fields (from = stock leaves, to = stock arrives)."""

    movement_type = models.CharField(max_length=16, choices=MovementType.choices, db_index=True)
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="movements")
    from_warehouse = models.ForeignKey(
        Warehouse, null=True, blank=True, on_delete=models.PROTECT, related_name="outgoing"
    )
    to_warehouse = models.ForeignKey(
        Warehouse, null=True, blank=True, on_delete=models.PROTECT, related_name="incoming"
    )
    quantity = models.DecimalField(**QTY)
    unit_cost = models.DecimalField(**COST, default=ZERO)
    supplier = models.ForeignKey(
        Supplier, null=True, blank=True, on_delete=models.PROTECT, related_name="movements"
    )
    reference = models.CharField(max_length=100, blank=True)
    note = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["company", "created_at"]),
            models.Index(fields=["company", "movement_type"]),
        ]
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

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise ImmutableError("Stock movements are immutable; record a new movement instead.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ImmutableError("Stock movements cannot be deleted.")

    @property
    def total_cost(self):
        return (self.quantity * self.unit_cost).quantize(Decimal("0.01"))


class StockLevel(TenantModel):
    """Denormalised current quantity + weighted average cost per product per warehouse.
    Written only by ``inventory.services.record_movement`` inside the movement's transaction."""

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
    def value(self):
        return (self.quantity * self.avg_cost).quantize(Decimal("0.01"))
