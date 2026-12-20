"""Serializers for the inventory API: validate request bodies and shape responses.

Every foreign key a client can send (category, product, warehouse, supplier) uses
TenantPrimaryKeyRelatedField, so ids from another company are rejected.
Read-only *_code / *_name / *_email fields save the frontend extra lookups.
"""

from rest_framework import serializers

from core.fields import TenantPrimaryKeyRelatedField

from .models import Category, Product, StockLevel, StockMovement, Supplier, Warehouse


class TenantUniqueMixin:
    """Per-tenant uniqueness check (company isn't a serializer field, so DRF can't do it).

    Purpose: Reject a duplicate SKU, warehouse code or category name within one company with a clear
    400 error.

    Why: Without it the database unique constraint would raise IntegrityError (a 500).

    How: Subclasses list tenant_unique_fields; validate() looks for another row in the caller's
    company with the same value (case-insensitive).
    """

    tenant_unique_fields: tuple[str, ...] = ()

    def validate(self, attrs):
        """Run normal validation, then check each tenant-unique field for duplicates.

        How: Excludes the instance being edited, so saving a product without changing its SKU does
        not clash with itself.
        """
        attrs = super().validate(attrs)
        company = self.context["request"].user.company
        model = self.Meta.model
        for field in self.tenant_unique_fields:
            if field not in attrs:
                continue
            # Case-insensitive: "elec-001" clashes with "ELEC-001".
            qs = model.objects.for_company(company).filter(**{f"{field}__iexact": attrs[field]})
            # On update, do not compare the record with itself.
            if self.instance is not None:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError({field: [f"This {field} is already in use."]})
        return attrs


class CategorySerializer(TenantUniqueMixin, serializers.ModelSerializer):
    """Purpose: JSON shape of a category; the name must be unique in the company."""

    tenant_unique_fields = ("name",)

    class Meta:
        """Model and fields; id and created_at are read-only."""

        model = Category
        fields = ["id", "name", "created_at"]
        read_only_fields = ["id", "created_at"]


class ProductSerializer(TenantUniqueMixin, serializers.ModelSerializer):
    """Purpose: JSON shape of a product, including its stock totals.

    Why: The product list shows total quantity and a low-stock flag without extra calls.

    How: total_quantity and is_low_stock are read-only values annotated by ProductViewSet (default
    None when absent). category only accepts ids from the caller's company.
    """

    tenant_unique_fields = ("sku",)
    category = TenantPrimaryKeyRelatedField(
        queryset=Category.objects.all(), allow_null=True, required=False
    )
    category_name = serializers.CharField(source="category.name", read_only=True, default=None)
    # Not model fields: ProductViewSet annotates total_quantity and is_low_stock on the
    # queryset. default=None keeps the serializer usable without the annotation.
    total_quantity = serializers.DecimalField(
        max_digits=18, decimal_places=4, read_only=True, default=None
    )
    is_low_stock = serializers.BooleanField(read_only=True, default=None)

    class Meta:
        """Model and fields; id and timestamps are read-only."""

        model = Product
        fields = [
            "id",
            "sku",
            "name",
            "category",
            "category_name",
            "unit",
            "cost_price",
            "selling_price",
            "reorder_level",
            "barcode",
            "is_active",
            "total_quantity",
            "is_low_stock",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "created_at", "updated_at"]

    def validate_sku(self, value):
        """Normalise the SKU: trim spaces and upper-case (" elec-001 " -> "ELEC-001")."""
        return value.strip().upper()


class WarehouseSerializer(TenantUniqueMixin, serializers.ModelSerializer):
    """Purpose: JSON shape of a warehouse; the code must be unique in the company."""

    tenant_unique_fields = ("code",)

    class Meta:
        """Model and fields; id and created_at are read-only."""

        model = Warehouse
        fields = ["id", "name", "code", "address", "is_active", "created_at"]
        read_only_fields = ["id", "created_at"]

    def validate_code(self, value):
        """Normalise the code: trim spaces and upper-case."""
        return value.strip().upper()


class SupplierSerializer(serializers.ModelSerializer):
    """Purpose: JSON shape of a supplier."""

    class Meta:
        """Model and fields; id and created_at are read-only."""

        model = Supplier
        fields = ["id", "name", "email", "phone", "address", "created_at"]
        read_only_fields = ["id", "created_at"]


class StockLevelSerializer(serializers.ModelSerializer):
    """Purpose: Read-only view of one stock slot (product x warehouse).

    How: Flattens product and warehouse details (SKU, name, unit, code) next to quantity, average
    cost and value, so tables need no extra lookups.
    """

    product_sku = serializers.CharField(source="product.sku", read_only=True)
    product_name = serializers.CharField(source="product.name", read_only=True)
    product_unit = serializers.CharField(source="product.unit", read_only=True)
    reorder_level = serializers.DecimalField(
        source="product.reorder_level", max_digits=14, decimal_places=4, read_only=True
    )
    warehouse_code = serializers.CharField(source="warehouse.code", read_only=True)
    warehouse_name = serializers.CharField(source="warehouse.name", read_only=True)
    value = serializers.DecimalField(max_digits=20, decimal_places=2, read_only=True)

    class Meta:
        """Model and fields (all read-only through the read-only viewset)."""

        model = StockLevel
        fields = [
            "id",
            "product",
            "product_sku",
            "product_name",
            "product_unit",
            "reorder_level",
            "warehouse",
            "warehouse_code",
            "warehouse_name",
            "quantity",
            "avg_cost",
            "value",
            "updated_at",
        ]


class StockMovementSerializer(serializers.ModelSerializer):
    """Purpose: Validates POST /movements/ input and shapes movement responses.

    Why: It checks only the input's form; the business rules (warehouse rules, available stock,
    costs) live in services.record_movement, which the view calls.

    How: Every foreign key is a TenantPrimaryKeyRelatedField (ids from other companies are
    rejected). Read-only *_code / *_name / *_email fields are added for display.
    """

    product = TenantPrimaryKeyRelatedField(queryset=Product.objects.all())
    from_warehouse = TenantPrimaryKeyRelatedField(
        queryset=Warehouse.objects.all(), allow_null=True, required=False
    )
    to_warehouse = TenantPrimaryKeyRelatedField(
        queryset=Warehouse.objects.all(), allow_null=True, required=False
    )
    supplier = TenantPrimaryKeyRelatedField(
        queryset=Supplier.objects.all(), allow_null=True, required=False
    )
    unit_cost = serializers.DecimalField(
        max_digits=16, decimal_places=4, required=False, allow_null=True
    )
    # Positive check happens in the service, which returns a clear field error.
    quantity = serializers.DecimalField(max_digits=14, decimal_places=4)

    product_sku = serializers.CharField(source="product.sku", read_only=True)
    product_name = serializers.CharField(source="product.name", read_only=True)
    from_warehouse_code = serializers.CharField(
        source="from_warehouse.code", read_only=True, default=None
    )
    to_warehouse_code = serializers.CharField(
        source="to_warehouse.code", read_only=True, default=None
    )
    supplier_name = serializers.CharField(source="supplier.name", read_only=True, default=None)
    created_by_email = serializers.EmailField(source="created_by.email", read_only=True)
    total_cost = serializers.DecimalField(max_digits=20, decimal_places=2, read_only=True)

    class Meta:
        """Model and fields; id, created_by and created_at are set by the server."""

        model = StockMovement
        fields = [
            "id",
            "movement_type",
            "product",
            "product_sku",
            "product_name",
            "from_warehouse",
            "from_warehouse_code",
            "to_warehouse",
            "to_warehouse_code",
            "quantity",
            "unit_cost",
            "total_cost",
            "supplier",
            "supplier_name",
            "reference",
            "note",
            "created_by",
            "created_by_email",
            "created_at",
        ]
        read_only_fields = ["id", "created_by", "created_at"]
