"""Base viewsets that make every API endpoint tenant-scoped.

All tenant endpoints inherit one of these instead of DRF's plain viewsets, so
scoping to the caller's company cannot be forgotten in an individual view.
"""

from rest_framework import viewsets


class TenantScopedMixin:
    """Scopes every queryset to the requesting user's company and stamps it on create.

    Subclasses set ``queryset`` as usual; it is *always* narrowed here, so a detail
    lookup for another tenant's id yields 404 rather than 403 (no existence leak).
    """

    # The company comes from the logged-in user, never from the request body or URL.
    def get_company(self):
        return self.request.user.company

    def get_queryset(self):
        # DRF calls get_queryset() for lists AND for detail lookups (get_object), so this
        # one filter protects list, retrieve, update and delete.
        qs = super().get_queryset()
        # When drf-spectacular builds the schema there is no real user; return nothing.
        if getattr(self, "swagger_fake_view", False):  # OpenAPI schema generation
            return qs.none()
        return qs.for_company(self.get_company())

    def perform_create(self, serializer):
        # Stamp the company on new rows. 'company' is not a serializer input, so a client
        # cannot create data inside another company.
        serializer.save(company=self.get_company())


# Full CRUD (list, create, retrieve, update, partial_update, destroy), tenant-scoped.
class TenantModelViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    pass


# Only list and retrieve, tenant-scoped (e.g. audit log, stock levels).
class TenantReadOnlyViewSet(TenantScopedMixin, viewsets.ReadOnlyModelViewSet):
    pass
