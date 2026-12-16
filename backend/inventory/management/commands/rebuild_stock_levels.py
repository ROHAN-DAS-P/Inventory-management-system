from django.core.management.base import BaseCommand

from accounts.models import Company
from inventory.services import rebuild_stock_levels


class Command(BaseCommand):
    help = "Recompute StockLevel rows from the immutable movement ledger."

    def add_arguments(self, parser):
        parser.add_argument("--company", type=int, help="Company id (default: all)")

    def handle(self, *args, company=None, **opts):
        qs = Company.objects.all()
        if company:
            qs = qs.filter(pk=company)
        for c in qs:
            rebuild_stock_levels(c)
            self.stdout.write(f"Rebuilt stock levels for {c.name}")
