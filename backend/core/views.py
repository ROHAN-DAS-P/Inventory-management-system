from rest_framework import viewsets


class TenantScopedMixin:
    """Scopes every queryset to the requesting user's company and stamps it on create.

    Subclasses set ``queryset`` as usual; it is *always* narrowed here, so a detail
    lookup for another tenant's id yields 404 rather than 403 (no existence leak).
    """

    def get_company(self):
        return self.request.user.company

    def get_queryset(self):
        qs = super().get_queryset()
        if getattr(self, "swagger_fake_view", False):  # OpenAPI schema generation
            return qs.none()
        return qs.for_company(self.get_company())

    def perform_create(self, serializer):
        serializer.save(company=self.get_company())


class TenantModelViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    pass


class TenantReadOnlyViewSet(TenantScopedMixin, viewsets.ReadOnlyModelViewSet):
    pass
