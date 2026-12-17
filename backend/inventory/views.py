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

QTY_OUT = DecimalField(max_digits=18, decimal_places=4)


def annotate_stock(qs):
    """Add total_quantity (across warehouses) and is_low_stock to a Product queryset."""
    return qs.annotate(
        total_quantity=Coalesce(
            Sum("stock_levels__quantity"), Value(Decimal("0")), output_field=QTY_OUT
        )
    ).annotate(
        is_low_stock=Case(
            When(total_quantity__lte=F("reorder_level"), then=Value(True)),
            default=Value(False),
            output_field=BooleanField(),
        )
    )


class CategoryViewSet(TenantModelViewSet):
    queryset = Category.objects.all()
    serializer_class = CategorySerializer
    permission_classes = [ReadAnyWriteManager]
    search_fields = ["name"]
    ordering_fields = ["name", "created_at"]
    pagination_class = None  # flat, small list used by dropdowns


class ProductViewSet(TenantModelViewSet):
    queryset = Product.objects.select_related("category")
    serializer_class = ProductSerializer
    permission_classes = [ReadAnyWriteManager]
    filterset_class = ProductFilter
    search_fields = ["sku", "name", "barcode", "category__name"]
    ordering_fields = ["name", "sku", "created_at", "total_quantity", "cost_price", "selling_price"]

    def get_queryset(self):
        return annotate_stock(super().get_queryset()).order_by("name", "id")

    def perform_create(self, serializer):
        # Re-read with annotations so the response includes stock fields.
        super().perform_create(serializer)
        serializer.instance = self.get_queryset().get(pk=serializer.instance.pk)

    def perform_update(self, serializer):
        super().perform_update(serializer)
        serializer.instance = self.get_queryset().get(pk=serializer.instance.pk)


class WarehouseViewSet(TenantModelViewSet):
    queryset = Warehouse.objects.all()
    serializer_class = WarehouseSerializer
    permission_classes = [ReadAnyWriteManager]
    filterset_fields = ["is_active"]
    search_fields = ["name", "code", "address"]
    ordering_fields = ["name", "code", "created_at"]

    @action(detail=True, methods=["get"])
    def stock(self, request, pk=None):
        """Per-warehouse stock view (paginated, searchable by product)."""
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
        search = request.query_params.get("search")
        if search:
            from django.db.models import Q

            qs = qs.filter(Q(product__sku__icontains=search) | Q(product__name__icontains=search))
        qs = qs.order_by("product__name")
        page = self.paginate_queryset(qs)
        return self.get_paginated_response(StockLevelSerializer(page, many=True).data)


class SupplierViewSet(TenantModelViewSet):
    queryset = Supplier.objects.all()
    serializer_class = SupplierSerializer
    permission_classes = [ReadAnyWriteManager]
    search_fields = ["name", "email", "phone"]
    ordering_fields = ["name", "created_at"]


class StockLevelViewSet(TenantReadOnlyViewSet):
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
    """

    queryset = StockMovement.objects.select_related(
        "product", "from_warehouse", "to_warehouse", "supplier", "created_by"
    )
    serializer_class = StockMovementSerializer
    filterset_class = MovementFilter
    search_fields = ["reference", "note", "product__sku", "product__name"]
    ordering_fields = ["created_at", "quantity", "movement_type"]

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        if data["movement_type"] in services.MANAGER_ONLY_TYPES and not has_min_role(
            request.user, "MANAGER"
        ):
            raise PermissionDenied("Only managers and admins can record transfers and adjustments.")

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
        out = self.get_serializer(movement)
        return Response(out.data, status=status.HTTP_201_CREATED)
