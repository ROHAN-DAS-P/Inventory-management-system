"""Read-only aggregate reports. All queries start from tenant-scoped querysets.

Endpoints (under /api/v1/reports/):
  dashboard/      any member  headline numbers + last 10 movements
  stock-summary/  Manager+    per-warehouse product count, units and value
  low-stock/      Manager+    products at or below their reorder level
  movements/      Manager+    filtered, paginated history + totals per type
  valuation/      Manager+    value per product at weighted average cost

Sums are calculated by the database (SUM/COUNT with GROUP BY), not in Python loops.
Money and quantities are returned as strings so JavaScript never rounds them.
"""

from decimal import Decimal

from django.db.models import Count, DecimalField, ExpressionWrapper, F, Q, Sum, Value
from django.db.models.functions import Coalesce
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics
from rest_framework.response import Response
from rest_framework.views import APIView

from core.permissions import IsManagerOrAbove, IsTenantMember
from inventory.filters import MovementFilter
from inventory.models import Product, StockLevel, StockMovement, Warehouse
from inventory.serializers import StockMovementSerializer
from inventory.views import annotate_stock

MONEY = DecimalField(max_digits=20, decimal_places=2)
QTY = DecimalField(max_digits=18, decimal_places=4)
ZERO = Value(Decimal("0"))
# Value of one StockLevel row in SQL: quantity * avg_cost.
LINE_VALUE = ExpressionWrapper(F("quantity") * F("avg_cost"), output_field=MONEY)


def _money(v):
    """Format a decimal as money with 2 places, as a string ("12.50"); None -> "0.00"."""
    return str(Decimal(v or 0).quantize(Decimal("0.01")))


def _qty(v):
    """Format a quantity without trailing zeros, as a string ("12" not "12.0000")."""
    return str(Decimal(v or 0).normalize()) if v else "0"


def total_value(company):
    """Return the company's total stock value: SUM(quantity x avg_cost) over its levels.

    How: One aggregate query; COALESCE gives 0 when there is no stock.
    """
    agg = StockLevel.objects.for_company(company).aggregate(
        v=Coalesce(Sum(LINE_VALUE), ZERO, output_field=MONEY)
    )
    return agg["v"]


class DashboardView(APIView):
    """Purpose: GET /reports/dashboard/: headline numbers for the home page.

    Why: The only report Staff can see: active SKUs, total value, low-stock count, warehouse count
    and the last 10 movements.
    """

    permission_classes = [IsTenantMember]

    @extend_schema(responses=dict)
    def get(self, request):
        """Build the dashboard response from a few aggregate queries."""
        company = request.user.company
        products = annotate_stock(Product.objects.for_company(company).filter(is_active=True))
        recent = StockMovement.objects.for_company(company).select_related(
            "product", "from_warehouse", "to_warehouse", "supplier", "created_by"
        )[:10]
        return Response(
            {
                "total_skus": products.count(),
                "total_stock_value": _money(total_value(company)),
                "low_stock_count": products.filter(is_low_stock=True).count(),
                "warehouse_count": Warehouse.objects.for_company(company)
                .filter(is_active=True)
                .count(),
                "recent_movements": StockMovementSerializer(recent, many=True).data,
            }
        )


class StockSummaryView(APIView):
    """Per-warehouse totals: distinct products in stock, total units, total value.

    Purpose: GET /reports/stock-summary/ (Manager+).

    How: Annotates each warehouse with COUNT of products in stock and SUMs of quantity and quantity
    x avg_cost, plus the company's grand total.
    """

    permission_classes = [IsManagerOrAbove]

    @extend_schema(responses=dict)
    def get(self, request):
        """Return per-warehouse rows and the grand total value."""
        company = request.user.company
        rows = (
            Warehouse.objects.for_company(company)
            .annotate(
                # Only count products actually in stock (quantity > 0).
                product_count=Count("stock_levels", filter=Q(stock_levels__quantity__gt=0)),
                total_quantity=Coalesce(Sum("stock_levels__quantity"), ZERO, output_field=QTY),
                total_value=Coalesce(
                    Sum(
                        F("stock_levels__quantity") * F("stock_levels__avg_cost"),
                        output_field=MONEY,
                    ),
                    ZERO,
                    output_field=MONEY,
                ),
            )
            .order_by("name")
        )
        results = [
            {
                "warehouse": w.id,
                "code": w.code,
                "name": w.name,
                "is_active": w.is_active,
                "product_count": w.product_count,
                "total_quantity": _qty(w.total_quantity),
                "total_value": _money(w.total_value),
            }
            for w in rows
        ]
        return Response({"results": results, "grand_total_value": _money(total_value(company))})


class LowStockView(APIView):
    """Purpose: GET /reports/low-stock/ (Manager+): what needs reordering.

    How: Active products whose total stock <= reorder level, most urgent (lowest stock) first, with
    the shortfall to reach the reorder level.
    """

    permission_classes = [IsManagerOrAbove]

    @extend_schema(responses=dict)
    def get(self, request):
        """Return low-stock products with their shortfall."""
        qs = (
            annotate_stock(Product.objects.for_company(request.user.company))
            .filter(is_active=True, is_low_stock=True)
            .select_related("category")
            .order_by("total_quantity", "name")
        )
        results = [
            {
                "id": p.id,
                "sku": p.sku,
                "name": p.name,
                "category": p.category.name if p.category else None,
                "unit": p.unit,
                "total_quantity": _qty(p.total_quantity),
                "reorder_level": _qty(p.reorder_level),
                # How many units are needed to get back to the reorder level.
                "shortfall": _qty(max(p.reorder_level - p.total_quantity, Decimal("0"))),
            }
            for p in qs
        ]
        return Response({"count": len(results), "results": results})


@extend_schema(
    parameters=[
        OpenApiParameter("start_date", str, description="YYYY-MM-DD (inclusive)"),
        OpenApiParameter("end_date", str, description="YYYY-MM-DD (inclusive)"),
        OpenApiParameter("movement_type", str, many=True),
    ]
)
# GET /reports/movements/: the same filters as /movements/ (reused MovementFilter).
class MovementHistoryView(generics.ListAPIView):
    """Movement history with date range + type filters, plus per-type totals.

    Purpose: GET /reports/movements/ (Manager+).

    How: Reuses MovementFilter, so filters match /movements/; adds totals_by_type for all filtered
    rows (not just the current page).
    """

    permission_classes = [IsManagerOrAbove]
    serializer_class = StockMovementSerializer
    filterset_class = MovementFilter
    search_fields = ["reference", "note", "product__sku", "product__name"]
    ordering_fields = ["created_at", "quantity"]

    def get_queryset(self):
        """Tenant-scoped movements with related rows loaded in the same query.

        How: Returns an empty queryset during schema generation (no real user).
        """
        if getattr(self, "swagger_fake_view", False):
            return StockMovement.objects.none()
        return StockMovement.objects.for_company(self.request.user.company).select_related(
            "product", "from_warehouse", "to_warehouse", "supplier", "created_by"
        )

    def list(self, request, *args, **kwargs):
        """Return one page of movements plus totals per movement type.

        How: Filters once, then (1) groups by type for count, quantity and value, and (2) paginates.
        order_by() with no fields clears the default ordering, which would otherwise be added to the
        GROUP BY and split the totals.
        """
        # Apply the filters once, then use the result twice: totals and the page.
        qs = self.filter_queryset(self.get_queryset())
        totals = {
            row["movement_type"]: {
                "count": row["n"],
                "quantity": _qty(row["q"]),
                "value": _money(row["v"]),
            }
            # order_by() with no fields clears the default ordering, which would otherwise be
            # added to the GROUP BY and split the totals.
            for row in qs.order_by()
            .values("movement_type")
            .annotate(
                n=Count("id"),
                q=Sum("quantity"),
                v=Sum(F("quantity") * F("unit_cost"), output_field=MONEY),
            )
        }
        page = self.paginate_queryset(qs)
        response = self.get_paginated_response(self.get_serializer(page, many=True).data)
        # Add totals for ALL filtered rows (not just this page) to the paginated response.
        response.data["totals_by_type"] = totals
        return response


class ValuationView(APIView):
    """Inventory valuation at weighted average cost, per product (optionally per warehouse).

    Purpose: GET /reports/valuation/?warehouse=<id> (Manager+).

    How: Groups stock levels by product (combining warehouses), sums quantity and value, and derives
    each product's company-wide average cost = value / quantity.
    """

    permission_classes = [IsManagerOrAbove]

    @extend_schema(
        parameters=[OpenApiParameter("warehouse", int, description="Restrict to one warehouse")],
        responses=dict,
    )
    def get(self, request):
        """Return value per product and the total; 400 if ?warehouse= is not a number."""
        company = request.user.company
        levels = StockLevel.objects.for_company(company)
        wh = request.query_params.get("warehouse")
        if wh:
            # Reject a non-numeric id with the standard error envelope.
            if not wh.isdigit():
                return Response(
                    {
                        "error": {
                            "code": "validation_error",
                            "message": "warehouse must be an id",
                            "details": None,
                        }
                    },
                    status=400,
                )
            levels = levels.filter(warehouse_id=int(wh))
        rows = (
            # values(...) + annotate = GROUP BY product: combine a product's warehouses.
            levels.values("product_id", "product__sku", "product__name", "product__unit")
            .annotate(
                total_qty=Coalesce(Sum("quantity"), ZERO, output_field=QTY),
                total_value=Coalesce(Sum(LINE_VALUE), ZERO, output_field=MONEY),
            )
            .order_by("-total_value", "product__name")
        )
        results, grand = [], Decimal("0")
        for r in rows:
            qty, value = r["total_qty"] or Decimal("0"), r["total_value"] or Decimal("0")
            grand += value
            results.append(
                {
                    "product": r["product_id"],
                    "sku": r["product__sku"],
                    "name": r["product__name"],
                    "unit": r["product__unit"],
                    "quantity": _qty(qty),
                    # Company-wide average for the product = total value / total quantity.
                    "avg_cost": str((value / qty).quantize(Decimal("0.0001"))) if qty else "0",
                    "value": _money(value),
                }
            )
        return Response({"results": results, "total_value": _money(grand)})
