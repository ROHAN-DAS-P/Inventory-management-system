from rest_framework import serializers


class TenantPrimaryKeyRelatedField(serializers.PrimaryKeyRelatedField):
    """PK field whose choices are limited to the requesting user's company.

    Passing another tenant's id fails validation with "object does not exist",
    so a user can never attach a foreign tenant's product/warehouse/etc.
    """

    def get_queryset(self):
        qs = super().get_queryset()
        request = self.context.get("request")
        if request is None or not request.user.is_authenticated:
            return qs.none()
        return qs.for_company(request.user.company)
