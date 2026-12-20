"""Base classes every tenant-owned model inherits from.

"Tenant" = a company. Every row that belongs to a company gets a ``company``
foreign key from ``TenantModel``, and is read through ``for_company()``. Keeping
this in one place is what makes isolation consistent across all tables.
"""

from django.db import models


# Custom queryset so every tenant model gets .for_company(...).
class TenantQuerySet(models.QuerySet):
    def for_company(self, company):
        """The only sanctioned way to read tenant data: always filter by company."""
        # No company (e.g. a superuser without one) -> see nothing rather than everything.
        if company is None:
            return self.none()
        return self.filter(company=company)


# abstract=True (see Meta): no table of its own; its fields are copied into each subclass.
class TenantModel(models.Model):
    """Abstract base for every row that belongs to a tenant (company)."""

    # Deleting a company deletes its data. related_name="+" means no reverse accessor
    # (company.product_set etc.), which keeps Company free of dozens of attributes.
    company = models.ForeignKey(
        "accounts.Company", on_delete=models.CASCADE, related_name="+", db_index=True
    )
    created_at = models.DateTimeField(auto_now_add=True)

    # Model.objects.for_company(company) is available on every tenant model.
    objects = TenantQuerySet.as_manager()

    class Meta:
        abstract = True
