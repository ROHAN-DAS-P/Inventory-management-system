"""Base classes every tenant-owned model inherits from.

"Tenant" = a company. Every row that belongs to a company gets a ``company``
foreign key from ``TenantModel``, and is read through ``for_company()``. Keeping
this in one place is what makes isolation consistent across all tables.
"""

from django.db import models


class TenantQuerySet(models.QuerySet):
    """QuerySet that knows how to restrict rows to one company.

    Purpose: Adds .for_company(company) to every tenant model (Model.objects.for_company(...)).

    Why: Tenant isolation must be applied the same way everywhere. One named method is easy to use,
    easy to search for and easy to test, instead of ad-hoc filters.

    How: TenantModel uses TenantQuerySet.as_manager() as its default manager, so every subclass
    inherits the method.
    """

    def for_company(self, company):
        """The only sanctioned way to read tenant data: always filter by company.

        Purpose: Return only the rows that belong to `company`.

        Why: A missing company (for example a superuser without one) must mean "see nothing", never
        "see everything", so the safe default is an empty queryset.

        How: Returns .none() when company is None, otherwise filter(company=company).
        """
        # No company (e.g. a superuser without one) -> see nothing rather than everything.
        if company is None:
            return self.none()
        return self.filter(company=company)


class TenantModel(models.Model):
    """Abstract base for every row that belongs to a tenant (company).

    Purpose: Give every tenant-owned model a `company` foreign key, a `created_at` timestamp and the
    for_company() manager.

    Why: Shared database + shared schema multi-tenancy relies on every row carrying its company.
    Putting it in one base class means no model can forget it.

    How: abstract=True (see Meta) means no table of its own: Django copies these fields into each
    subclass's table. on_delete=CASCADE removes a company's data with it, and related_name="+"
    avoids adding dozens of reverse accessors to Company.
    """

    # Deleting a company deletes its data. related_name="+" means no reverse accessor
    # (company.product_set etc.), which keeps Company free of dozens of attributes.
    company = models.ForeignKey(
        "accounts.Company", on_delete=models.CASCADE, related_name="+", db_index=True
    )
    created_at = models.DateTimeField(auto_now_add=True)

    # Model.objects.for_company(company) is available on every tenant model.
    objects = TenantQuerySet.as_manager()

    class Meta:
        """Django model options: abstract=True, so TenantModel has no table of its own."""

        abstract = True
