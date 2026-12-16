from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("categories", views.CategoryViewSet, basename="category")
router.register("products", views.ProductViewSet, basename="product")
router.register("warehouses", views.WarehouseViewSet, basename="warehouse")
router.register("suppliers", views.SupplierViewSet, basename="supplier")
router.register("stock-levels", views.StockLevelViewSet, basename="stock-level")
router.register("movements", views.StockMovementViewSet, basename="movement")
urlpatterns = router.urls
