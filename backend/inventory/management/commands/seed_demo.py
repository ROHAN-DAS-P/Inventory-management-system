"""Create a demo tenant with users, warehouses, products and a realistic movement history.

python manage.py seed_demo            # idempotent: skips if the demo company exists
python manage.py seed_demo --reset    # delete and recreate the demo tenant

Two companies are created: "Acme Retail" (the demo, 3 users, ~60 movements) and
"Globex Corp" (one product) to show that one company never sees another's data.
Docker runs this on start-up when SEED_DEMO=1 (see backend/entrypoint.sh).
"""

import random
from decimal import Decimal

from django.core.management.base import BaseCommand
from django.db import transaction

from accounts.models import Company, Role, User
from inventory import services
from inventory.models import Category, MovementType, Product, Supplier, Warehouse

DEMO_COMPANY = "Acme Retail"
# Demo-only credentials, printed in the README. Never use for real accounts.
DEMO_PASSWORD = "Demo@12345"
USERS = [
    ("admin@acme.test", Role.ADMIN, "Ada", "Admin"),
    ("manager@acme.test", Role.MANAGER, "Max", "Manager"),
    ("staff@acme.test", Role.STAFF, "Sam", "Staff"),
]
OTHER_COMPANY = "Globex Corp"
OTHER_ADMIN = "admin@globex.test"

PRODUCTS = [
    # sku, name, category, unit, cost, price, reorder
    ("ELEC-001", "USB-C Cable 1m", "Electronics", "PCS", "2.50", "7.99", 50),
    ("ELEC-002", "Wireless Mouse", "Electronics", "PCS", "8.00", "19.99", 20),
    ("ELEC-003", "Mechanical Keyboard", "Electronics", "PCS", "35.00", "79.00", 10),
    ("ELEC-004", "27in Monitor", "Electronics", "PCS", "140.00", "229.00", 5),
    ("OFF-001", "A4 Paper Ream", "Office", "BOX", "3.20", "6.50", 100),
    ("OFF-002", "Ballpoint Pens (12)", "Office", "BOX", "1.10", "3.49", 40),
    ("OFF-003", "Stapler", "Office", "PCS", "4.00", "9.99", 15),
    ("FOOD-001", "Coffee Beans", "Pantry", "KG", "12.00", "24.00", 25),
    ("FOOD-002", "Green Tea", "Pantry", "BOX", "2.00", "4.99", 30),
    ("FOOD-003", "Mineral Water 1L", "Pantry", "L", "0.30", "0.99", 200),
    ("CLN-001", "Hand Sanitiser 500ml", "Cleaning", "ML", "1.80", "4.50", 30),
    ("CLN-002", "Microfibre Cloth", "Cleaning", "PCS", "0.90", "2.99", 60),
]


class Command(BaseCommand):
    """Purpose: `python manage.py seed_demo [--reset]`: create realistic demo data.

    Why: Reviewers can log in and try every feature straight away; a second company shows that
    tenants are isolated.

    How: Creates "Acme Retail" (3 users, warehouses, 12 products, ~60 movements) and "Globex Corp"
    (1 product). Skips if the demo exists, unless --reset is given.
    """

    help = "Seed a demo tenant with sample data."

    def add_arguments(self, parser):
        """Define the --reset flag."""
        parser.add_argument("--reset", action="store_true", help="Delete and recreate demo data")

    def handle(self, *args, reset=False, **opts):
        """Optionally delete the demo companies, then seed them in one transaction.

        How: Exits early if the demo company exists. random.seed(42) makes the generated barcodes
        the same on every run. Prints the demo logins at the end.
        """
        if reset:
            for name in (DEMO_COMPANY, OTHER_COMPANY):
                company = Company.objects.filter(name=name).first()
                if company:
                    self._delete_company(company)
        if Company.objects.filter(name=DEMO_COMPANY).exists():
            self.stdout.write(self.style.WARNING("Demo tenant exists; use --reset to recreate."))
            return
        # Fixed seed -> the same barcodes every run (reproducible demo data).
        random.seed(42)
        # All-or-nothing: a failure halfway leaves no half-seeded company behind.
        with transaction.atomic():
            self._seed_demo()
            self._seed_other()
        self.stdout.write(self.style.SUCCESS("Demo data created."))
        for email, role, *_ in USERS:
            self.stdout.write(f"  {role:<8} {email} / {DEMO_PASSWORD}")
        self.stdout.write(f"  (isolation check tenant) {OTHER_ADMIN} / {DEMO_PASSWORD}")

    @staticmethod
    def _delete_company(company):
        """Delete a demo company with all its data (used by --reset).

        Why: Movements and audit rows refuse delete() (and PROTECT blocks cascades), so they are
        removed with a raw SQL delete first. Acceptable only for throwaway demo data.
        """
        # Ledger rows are PROTECTed and refuse .delete(); remove them with a raw queryset delete.
        from audit.models import AuditLog
        from inventory.models import StockLevel, StockMovement

        # _raw_delete issues a plain SQL DELETE, skipping the model's delete() guard.
        # Acceptable only here, for throwaway demo data.
        StockMovement.objects.filter(company=company)._raw_delete(StockMovement.objects.db)
        StockLevel.objects.filter(company=company).delete()
        AuditLog.objects.filter(company=company)._raw_delete(AuditLog.objects.db)
        company.delete()

    def _seed_demo(self):
        """Create the main demo company: users, warehouses, suppliers, catalogue, history.

        How: For each product: two purchases at different costs (so average cost differs from list
        cost), a transfer to NORTH, a sale (every 4th product is sold below its reorder level), plus
        some returns and adjustments, so every movement type appears.
        """
        company = Company.objects.create(name=DEMO_COMPANY)
        users = {}
        for email, role, first, last in USERS:
            users[role] = User.objects.create_user(
                email=email,
                password=DEMO_PASSWORD,
                company=company,
                role=role,
                first_name=first,
                last_name=last,
            )
        admin, staff = users[Role.ADMIN], users[Role.STAFF]

        main = Warehouse.objects.create(
            company=company, name="Main Warehouse", code="MAIN", address="1 Depot Rd"
        )
        north = Warehouse.objects.create(
            company=company, name="North Store", code="NORTH", address="22 High St"
        )
        Warehouse.objects.create(company=company, name="Overflow", code="OVF")

        suppliers = [
            Supplier.objects.create(
                company=company, name="TechSource Ltd", email="sales@techsource.test"
            ),
            Supplier.objects.create(
                company=company, name="OfficeHub", email="orders@officehub.test"
            ),
            Supplier.objects.create(company=company, name="Fresh Pantry Co", phone="+1 555 0100"),
        ]

        cats = {}
        products = []
        for sku, name, cat, unit, cost, price, reorder in PRODUCTS:
            if cat not in cats:
                cats[cat] = Category.objects.create(company=company, name=cat)
            products.append(
                Product.objects.create(
                    company=company,
                    sku=sku,
                    name=name,
                    category=cats[cat],
                    unit=unit,
                    cost_price=Decimal(cost),
                    selling_price=Decimal(price),
                    reorder_level=Decimal(reorder),
                    barcode=f"500{random.randint(10**9, 10**10 - 1)}",
                )
            )

        def move(user, mtype, product, qty, **kw):
            """Record a movement through the real stock service.

            Why: Demo stock levels, average costs and audit entries are produced exactly as in
            production, rather than written directly.
            """
            services.record_movement(
                company=company,
                user=user,
                data=services.MovementInput(
                    movement_type=mtype, product=product, quantity=Decimal(qty), **kw
                ),
            )

        for i, p in enumerate(products):
            supplier = suppliers[
                0 if p.sku.startswith("ELEC") else 1 if p.sku.startswith("OFF") else 2
            ]
            # Per product: buy 2x reorder level, buy again at +10% cost, move a quarter to
            # NORTH, then sell. Every 4th product is sold below its reorder level (low stock).
            base = int(p.reorder_level) * 2
            # Two purchases at different costs -> weighted average differs from list cost.
            move(
                admin,
                MovementType.PURCHASE_IN,
                p,
                base,
                to_warehouse=main,
                unit_cost=p.cost_price,
                supplier=supplier,
                reference=f"PO-{1000 + i}",
            )
            move(
                admin,
                MovementType.PURCHASE_IN,
                p,
                max(base // 2, 1),
                to_warehouse=main,
                unit_cost=(p.cost_price * Decimal("1.10")).quantize(Decimal("0.01")),
                supplier=supplier,
                reference=f"PO-{2000 + i}",
            )
            move(
                admin,
                MovementType.TRANSFER,
                p,
                max(base // 4, 1),
                from_warehouse=main,
                to_warehouse=north,
                reference=f"TR-{i}",
            )
            # Sell a lot of some items so they show up as low stock.
            sell = int(base * (1.15 if i % 4 == 0 else 0.5))
            move(
                staff,
                MovementType.SALE_OUT,
                p,
                max(sell, 1),
                from_warehouse=main,
                reference=f"SO-{3000 + i}",
            )
            # Sprinkle in some returns and adjustments so every movement type appears.
            if i % 3 == 0:
                move(staff, MovementType.RETURN, p, 1, to_warehouse=main, note="Customer return")
            if i % 5 == 0:
                move(
                    admin,
                    MovementType.ADJUSTMENT,
                    p,
                    1,
                    from_warehouse=north,
                    note="Damaged in storage",
                )

    def _seed_other(self):
        """A second tenant so isolation can be demonstrated in the UI.

        How: One company, one Admin, one warehouse and one product with stock. Logging in as
        admin@globex.test must never show Acme's data (and vice versa).
        """
        company = Company.objects.create(name=OTHER_COMPANY)
        admin = User.objects.create_user(
            email=OTHER_ADMIN, password=DEMO_PASSWORD, company=company, role=Role.ADMIN
        )
        wh = Warehouse.objects.create(company=company, name="Globex HQ", code="HQ")
        p = Product.objects.create(
            company=company,
            sku="GLX-SECRET",
            name="Globex Secret Widget",
            cost_price=Decimal("999"),
            selling_price=Decimal("1999"),
            reorder_level=Decimal("1"),
        )
        services.record_movement(
            company=company,
            user=admin,
            data=services.MovementInput(
                movement_type=MovementType.PURCHASE_IN,
                product=p,
                quantity=Decimal("3"),
                to_warehouse=wh,
                unit_cost=Decimal("999"),
            ),
        )
