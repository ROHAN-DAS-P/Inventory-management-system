"""Query-string filters for list endpoints (django-filter).

A FilterSet turns ?name=value parameters into queryset filters. Fields listed in
Meta.fields get exact-match filters automatically; the others are custom.
"""

import django_filters
from django.db.models import F, Q

from .models import MovementType, Product, StockLevel, StockMovement


class ProductFilter(django_filters.FilterSet):
    """Purpose: Query filters for /products/: ?category, ?is_active, ?unit, ?low_stock."""

    # ?low_stock=true -> only low-stock products; false -> only healthy ones.
    low_stock = django_filters.BooleanFilter(method="filter_low_stock")

    class Meta:
        """Fields that get automatic exact-match filters."""

        model = Product
        fields = ["category", "is_active", "unit"]

    def filter_low_stock(self, queryset, name, value):
        """?low_stock=true keeps low-stock products; false keeps the healthy ones.

        How: Relies on the total_quantity annotation that ProductViewSet adds.
        """
        # Requires the `total_quantity` annotation added by ProductViewSet.
        cond = Q(total_quantity__lte=F("reorder_level"))
        return queryset.filter(cond) if value else queryset.exclude(cond)


class StockLevelFilter(django_filters.FilterSet):
    """Purpose: Query filters for /stock-levels/: ?product=<id>&warehouse=<id>."""

    class Meta:
        """Fields that get automatic exact-match filters."""

        model = StockLevel
        fields = ["product", "warehouse"]


class MovementFilter(django_filters.FilterSet):
    """Purpose: Query filters for /movements/ and /reports/movements/.

    How: ?movement_type= can repeat (any of several types); date ranges by timestamp
    (date_from/date_to) or by whole day (start_date/end_date, inclusive); ?warehouse= matches either
    side of the movement; product, supplier and created_by are exact.
    """

    # ?movement_type=SALE_OUT&movement_type=RETURN -> either type.
    movement_type = django_filters.MultipleChoiceFilter(choices=MovementType.choices)
    # Exact timestamps (ISO 8601) ...
    date_from = django_filters.IsoDateTimeFilter(field_name="created_at", lookup_expr="gte")
    date_to = django_filters.IsoDateTimeFilter(field_name="created_at", lookup_expr="lte")
    # ... or whole days (YYYY-MM-DD, inclusive), used by the reports page.
    start_date = django_filters.DateFilter(field_name="created_at", lookup_expr="date__gte")
    end_date = django_filters.DateFilter(field_name="created_at", lookup_expr="date__lte")
    # ?warehouse=<id> matches movements leaving OR arriving at that warehouse.
    warehouse = django_filters.NumberFilter(method="filter_warehouse")

    class Meta:
        """Fields that get automatic exact-match filters."""

        model = StockMovement
        fields = ["movement_type", "product", "supplier", "created_by"]

    def filter_warehouse(self, queryset, name, value):
        """Match movements leaving OR arriving at the given warehouse."""
        return queryset.filter(Q(from_warehouse_id=value) | Q(to_warehouse_id=value))
