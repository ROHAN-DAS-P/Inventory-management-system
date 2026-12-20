"""Inventory API: catalogue CRUD, stock levels and the stock movement ledger.

Endpoints (all under /api/v1/, all scoped to the caller's company):
  categories/, products/, warehouses/, suppliers/  CRUD; any member reads, Manager+ writes
  warehouses/{id}/stock/                            stock held in one warehouse
  stock-levels/                                     read-only stock per product/warehouse
  movements/                                        list, retrieve, create (no edit/delete)

Views stay thin: they check roles and validate input, and leave every stock change
to services.record_movement().
"""

from decimal import Decimal

from django.db.models import BooleanField, Case, DecimalField, F, Sum, Value, When
from django.db.models.functions import Coalesce
from django.shortcuts import get_object_or_404
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from core.permissions import ReadAnyWriteManager, has_min_role
from core.views import TenantModelViewSet, TenantReadOnlyViewSet, TenantScopedMixin

from . import services
from .filters import MovementFilter, ProductFilter, StockLevelFilter
from .models import Category, Product, StockLevel, StockMovement, Supplier, Warehouse
from .serializers import (
    CategorySerializer,
    ProductSerializer,
    StockLevelSerializer,
    StockMovementSerializer,
    SupplierSerializer,
    WarehouseSerializer,
)

# Output type for summed quantities (wider than the column, since it is a total).
QTY_OUT = DecimalField(max_digits=18, decimal_places=4)


def annotate_stock(qs):
    """Add total_quantity (across warehouses) and is_low_stock to a Product queryset.

    Purpose: Shared by the products API, the dashboard and the low-stock report.

    Why: Computing these in SQL (one GROUP BY) is far faster than one query per product, and it lets
    clients filter and sort by them.

    How: SUM of the product's StockLevel quantities (COALESCE turns "no rows" into 0), then CASE
    WHEN total <= reorder_level THEN true ELSE false.
    """
    return qs.annotate(
        # SUM over the product's StockLevel rows; COALESCE turns "no rows" (NULL) into 0.
        # Done in SQL with one GROUP BY instead of one query per product.
        total_quantity=Coalesce(
            Sum("stock_levels__quantity"), Value(Decimal("0")), output_field=QTY_OUT
        )
    ).annotate(
        # CASE WHEN total <= reorder_level THEN true ELSE false (also computed in SQL).
        is_low_stock=Case(
            When(total_quantity__lte=F("reorder_level"), then=Value(True)),
            default=Value(False),
            output_field=BooleanField(),
        )
    )


class CategoryViewSet(TenantModelViewSet):
    """Purpose: /categories/: CRUD for product categories (read any member, write Manager+).

    How: TenantModelViewSet; not paginated because the list is small and feeds dropdowns.
    """

    queryset = Category.objects.all()
    serializer_class = CategorySerializer
    permission_classes = [ReadAnyWriteManager]
    search_fields = ["name"]
    ordering_fields = ["name", "created_at"]
    pagination_class = None  # flat, small list used by dropdowns


class ProductViewSet(TenantModelViewSet):
    """Purpose: /products/: CRUD for the catalogue, with stock totals.

    How: Filters in ProductFilter (?category, ?is_active, ?unit, ?low_stock), search on
    SKU/name/barcode/category, ordering including total_quantity.
    """

    queryset = Product.objects.select_related("category")
    serializer_class = ProductSerializer
    permission_classes = [ReadAnyWriteManager]
    filterset_class = ProductFilter
    search_fields = ["sku", "name", "barcode", "category__name"]
    ordering_fields = ["name", "sku", "created_at", "total_quantity", "cost_price", "selling_price"]

    def get_queryset(self):
        """Tenant-scoped products with stock totals, in a stable order for pagination."""
        # super() = tenant-scoped queryset; add stock totals; stable order for pagination.
        return annotate_stock(super().get_queryset()).order_by("name", "id")

    def perform_create(self, serializer):
        """Create the product, then re-read it with annotations.

        Why: The response should include total_quantity and is_low_stock like the list does.
        """
        # Re-read with annotations so the response includes stock fields.
        super().perform_create(serializer)
        serializer.instance = self.get_queryset().get(pk=serializer.instance.pk)

    def perform_update(self, serializer):
        """Update the product, then re-read it so the response has fresh stock totals."""
        super().perform_update(serializer)
        serializer.instance = self.get_queryset().get(pk=serializer.instance.pk)


class WarehouseViewSet(TenantModelViewSet):
    """Purpose: /warehouses/: CRUD for stock locations, plus /warehouses/{id}/stock/."""

    queryset = Warehouse.objects.all()
    serializer_class = WarehouseSerializer
    permission_classes = [ReadAnyWriteManager]
    filterset_fields = ["is_active"]
    search_fields = ["name", "code", "address"]
    ordering_fields = ["name", "code", "created_at"]

    @action(detail=True, methods=["get"])
    def stock(self, request, pk=None):
        """Per-warehouse stock view (paginated, searchable by product).

        Purpose: GET /warehouses/{id}/stock/?search=: the stock held in one warehouse.

        Why not get_object(): it applies this viewset's list filters, so ?search= (meant for
        products here) would also filter the warehouse lookup and give a false 404. The queryset is
        still tenant-scoped, so other companies' ids stay 404.

        How: @action(detail=True) adds this extra route under one warehouse. Load the warehouse,
        filter its StockLevel rows by SKU or name, paginate.
        """
        # Not self.get_object(): that applies this viewset's list filters, so ?search=
        # (meant for products here) would also filter the warehouse lookup -> false 404.
        # get_queryset() is still tenant-scoped, so other companies' ids stay 404.
        warehouse = get_object_or_404(self.get_queryset(), pk=pk)
        self.check_object_permissions(request, warehouse)
        qs = (
            StockLevel.objects.for_company(request.user.company)
            .filter(warehouse=warehouse)
            .select_related("product", "warehouse")
        )
        # ?search= matches product SKU or name (case-insensitive).
        search = request.query_params.get("search")
        if search:
            from django.db.models import Q

            qs = qs.filter(Q(product__sku__icontains=search) | Q(product__name__icontains=search))
        qs = qs.order_by("product__name")
        # Use the standard pagination so the response shape matches other list endpoints.
        page = self.paginate_queryset(qs)
        return self.get_paginated_response(StockLevelSerializer(page, many=True).data)


class SupplierViewSet(TenantModelViewSet):
    """Purpose: /suppliers/: CRUD for suppliers.

    How: Deleting a supplier that a movement references raises ProtectedError, returned as 409
    Conflict by the exception handler.
    """

    queryset = Supplier.objects.all()
    serializer_class = SupplierSerializer
    permission_classes = [ReadAnyWriteManager]
    search_fields = ["name", "email", "phone"]
    ordering_fields = ["name", "created_at"]


class StockLevelViewSet(TenantReadOnlyViewSet):
    """Purpose: /stock-levels/: read-only stock per product and warehouse.

    Why: Stock may change only through movements, so there are no write routes. The movement form
    uses ?product=&warehouse= to show "Available: N".
    """

    queryset = StockLevel.objects.select_related("product", "warehouse")
    serializer_class = StockLevelSerializer
    filterset_class = StockLevelFilter
    search_fields = ["product__sku", "product__name", "warehouse__code"]
    ordering_fields = ["quantity", "avg_cost", "product__name", "warehouse__name"]


class StockMovementViewSet(
    TenantScopedMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    viewsets.GenericViewSet,
):
    """Immutable ledger: list / retrieve / create only. No update or delete routes exist.

    Staff may record PURCHASE_IN, SALE_OUT and RETURN; TRANSFER and ADJUSTMENT need a
    Manager or Admin. Quantity is always positive: `from_warehouse` = stock leaves,
    `to_warehouse` = stock arrives. Rejected with 400 `insufficient_stock` if a warehouse
    would go negative (unless the company allows negative stock).

    Purpose: /movements/: the API for the stock ledger.

    How: Only the List, Retrieve and Create mixins are included, so PUT/PATCH/DELETE return 405.
    create() hands the write to services.record_movement().
    """

    queryset = StockMovement.objects.select_related(
        "product", "from_warehouse", "to_warehouse", "supplier", "created_by"
    )
    serializer_class = StockMovementSerializer
    filterset_class = MovementFilter
    search_fields = ["reference", "note", "product__sku", "product__name"]
    ordering_fields = ["created_at", "quantity", "movement_type"]

    def create(self, request, *args, **kwargs):
        """Purpose: POST /movements/: record a movement through the stock service.

        Why: Overridden so the write goes through record_movement() (locks, stock checks, average
        cost, audit) instead of a plain serializer.save().

        How:
          1. Validate the body (shape and tenant-owned ids) -> 400.
          2. Staff may not record transfers or adjustments -> 403.
          3. record_movement() does the atomic update -> 400 insufficient_stock if refused.
          4. Return the saved movement (201).
        """
        serializer = self.get_serializer(data=request.data)
        # 1. Shape and tenant checks (ids must belong to my company) -> 400 on failure.
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        # 2. Role check that depends on the body: Staff cannot transfer or adjust -> 403.
        if data["movement_type"] in services.MANAGER_ONLY_TYPES and not has_min_role(
            request.user, "MANAGER"
        ):
            raise PermissionDenied("Only managers and admins can record transfers and adjustments.")

        # 3. The atomic stock update (may raise 400 insufficient_stock).
        movement = services.record_movement(
            company=request.user.company,
            user=request.user,
            data=services.MovementInput(
                movement_type=data["movement_type"],
                product=data["product"],
                quantity=data["quantity"],
                from_warehouse=data.get("from_warehouse"),
                to_warehouse=data.get("to_warehouse"),
                unit_cost=data.get("unit_cost"),
                supplier=data.get("supplier"),
                reference=data.get("reference", ""),
                note=data.get("note", ""),
            ),
        )
        # 4. Return the saved movement, with codes and names filled in.
        out = self.get_serializer(movement)
        return Response(out.data, status=status.HTTP_201_CREATED)
