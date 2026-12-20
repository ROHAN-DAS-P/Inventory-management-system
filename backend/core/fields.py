"""Serializer field that only accepts ids from the caller's own company."""

from rest_framework import serializers


class TenantPrimaryKeyRelatedField(serializers.PrimaryKeyRelatedField):
    """PK field whose choices are limited to the requesting user's company.

    Passing another tenant's id fails validation with "object does not exist",
    so a user can never attach a foreign tenant's product/warehouse/etc.
    """

    def get_queryset(self):
        # The model's full queryset (e.g. Product.objects.all()) given in the serializer...
        qs = super().get_queryset()
        request = self.context.get("request")
        # No request in the context (e.g. schema generation) -> accept nothing.
        if request is None or not request.user.is_authenticated:
            return qs.none()
        # ...narrowed to the caller's company. DRF validates the submitted id against this,
        # so another company's id is rejected exactly like a non-existent id.
        return qs.for_company(request.user.company)
