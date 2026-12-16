import django_filters
from django.db.models import F, Q

from .models import MovementType, Product, StockLevel, StockMovement


class ProductFilter(django_filters.FilterSet):
    low_stock = django_filters.BooleanFilter(method="filter_low_stock")

    class Meta:
        model = Product
        fields = ["category", "is_active", "unit"]

    def filter_low_stock(self, queryset, name, value):
        # Requires the `total_quantity` annotation added by ProductViewSet.
        cond = Q(total_quantity__lte=F("reorder_level"))
        return queryset.filter(cond) if value else queryset.exclude(cond)


class StockLevelFilter(django_filters.FilterSet):
    class Meta:
        model = StockLevel
        fields = ["product", "warehouse"]


class MovementFilter(django_filters.FilterSet):
    movement_type = django_filters.MultipleChoiceFilter(choices=MovementType.choices)
    date_from = django_filters.IsoDateTimeFilter(field_name="created_at", lookup_expr="gte")
    date_to = django_filters.IsoDateTimeFilter(field_name="created_at", lookup_expr="lte")
    start_date = django_filters.DateFilter(field_name="created_at", lookup_expr="date__gte")
    end_date = django_filters.DateFilter(field_name="created_at", lookup_expr="date__lte")
    warehouse = django_filters.NumberFilter(method="filter_warehouse")

    class Meta:
        model = StockMovement
        fields = ["movement_type", "product", "supplier", "created_by"]

    def filter_warehouse(self, queryset, name, value):
        return queryset.filter(Q(from_warehouse_id=value) | Q(to_warehouse_id=value))
