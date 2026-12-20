"""Base viewsets that make every API endpoint tenant-scoped.

All tenant endpoints inherit one of these instead of DRF's plain viewsets, so
scoping to the caller's company cannot be forgotten in an individual view.
"""

from rest_framework import viewsets


class TenantScopedMixin:
    """Scopes every queryset to the requesting user's company and stamps it on create.

    Subclasses set ``queryset`` as usual; it is *always* narrowed here, so a detail lookup for
    another tenant's id yields 404 rather than 403 (no existence leak).

    Purpose: The main tenant-isolation layer for the API.

    Why: DRF builds list, retrieve, update and delete on get_queryset(), so filtering there protects
    all of them at once, and individual views cannot forget it.

    How: get_queryset() narrows super().get_queryset() with for_company(); perform_create() saves
    new objects with the caller's company. Combine it with a DRF viewset or mixins.
    """

    def get_company(self):
        """Return the company of the logged-in user.

        Purpose: The single source of "which tenant is this request for".

        Why: The company must never come from the request body or URL, where a client could change
        it; it comes from the authenticated user only.

        How: request.user.company (the user was loaded by JWT authentication).
        """
        return self.request.user.company

    def get_queryset(self):
        """Return the view's queryset restricted to the caller's company.

        Purpose: Make every read, and the object lookup for every write, tenant-scoped.

        Why: Another company's id is then simply "not found" (404), which reveals nothing.

        How: Takes the view's normal queryset and applies for_company(). During OpenAPI schema
        generation (swagger_fake_view) there is no real user, so it returns none().
        """
        # DRF calls get_queryset() for lists AND for detail lookups (get_object), so this
        # one filter protects list, retrieve, update and delete.
        qs = super().get_queryset()
        # When drf-spectacular builds the schema there is no real user; return nothing.
        if getattr(self, "swagger_fake_view", False):  # OpenAPI schema generation
            return qs.none()
        return qs.for_company(self.get_company())

    def perform_create(self, serializer):
        """Save a new object inside the caller's company.

        Purpose: Called by DRF's CreateModelMixin after the request body is validated.

        Why: `company` is not a serializer input, so the client cannot pick a company.

        How: serializer.save(company=...) passes the company in as an extra field.
        """
        # Stamp the company on new rows. 'company' is not a serializer input, so a client
        # cannot create data inside another company.
        serializer.save(company=self.get_company())


class TenantModelViewSet(TenantScopedMixin, viewsets.ModelViewSet):
    """Purpose: Full CRUD viewset (list, create, retrieve, update, delete), tenant-scoped.

    Why: Most catalogue endpoints need exactly this; inheriting it keeps them short.

    How: TenantScopedMixin first (so its get_queryset/perform_create win) + ModelViewSet.
    """

    pass


class TenantReadOnlyViewSet(TenantScopedMixin, viewsets.ReadOnlyModelViewSet):
    """Purpose: Read-only viewset (list and retrieve), tenant-scoped.

    Why: Used where clients must never write, such as the audit log and stock levels.

    How: TenantScopedMixin + DRF's ReadOnlyModelViewSet.
    """

    pass
