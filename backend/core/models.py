from django.db import models


class TenantQuerySet(models.QuerySet):
    def for_company(self, company):
        """The only sanctioned way to read tenant data: always filter by company."""
        if company is None:
            return self.none()
        return self.filter(company=company)


class TenantModel(models.Model):
    """Abstract base for every row that belongs to a tenant (company)."""

    company = models.ForeignKey(
        "accounts.Company", on_delete=models.CASCADE, related_name="+", db_index=True
    )
    created_at = models.DateTimeField(auto_now_add=True)

    objects = TenantQuerySet.as_manager()

    class Meta:
        abstract = True
