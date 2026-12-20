"""Routes for reports, mounted at /api/v1/reports/ by config/urls.py."""

from django.urls import path

from . import views

urlpatterns = [
    path("dashboard/", views.DashboardView.as_view(), name="report-dashboard"),
    path("stock-summary/", views.StockSummaryView.as_view(), name="report-stock-summary"),
    path("low-stock/", views.LowStockView.as_view(), name="report-low-stock"),
    path("movements/", views.MovementHistoryView.as_view(), name="report-movements"),
    path("valuation/", views.ValuationView.as_view(), name="report-valuation"),
]
