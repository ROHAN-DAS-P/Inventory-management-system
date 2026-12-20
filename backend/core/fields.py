"""Serializer field that only accepts ids from the caller's own company."""

from rest_framework import serializers


class TenantPrimaryKeyRelatedField(serializers.PrimaryKeyRelatedField):
    """PK field whose choices are limited to the requesting user's company.

    Passing another tenant's id fails validation with "object does not exist", so a user can never
    attach a foreign tenant's product/warehouse/etc.

    Purpose: Used for every foreign key a client can send (product, warehouse, category, supplier)
    in a request body.

    Why: Scoping the *view* is not enough: a client could still send another company's id inside the
    body of an allowed request (e.g. a movement for someone else's product).

    How: Overrides get_queryset(); DRF looks the submitted id up in that queryset.
    """

    def get_queryset(self):
        """Return the allowed choices: the field's queryset, narrowed to the caller's company.

        Purpose: DRF calls this when validating the submitted id.

        Why: An id outside this queryset is rejected exactly like a non-existent id.

        How: Reads the request from the serializer context; with no request or an anonymous user
        (e.g. schema generation) it returns none() so nothing is accepted.
        """
        # The model's full queryset (e.g. Product.objects.all()) given in the serializer...
        qs = super().get_queryset()
        request = self.context.get("request")
        # No request in the context (e.g. schema generation) -> accept nothing.
        if request is None or not request.user.is_authenticated:
            return qs.none()
        # ...narrowed to the caller's company. DRF validates the submitted id against this,
        # so another company's id is rejected exactly like a non-existent id.
        return qs.for_company(request.user.company)
