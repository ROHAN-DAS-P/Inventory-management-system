"""Row locking under real concurrency. Needs Postgres (SQLite has no SELECT FOR UPDATE).

DATABASE_URL=postgres://... pytest tests/test_concurrency.py
"""

import threading
from decimal import Decimal

import pytest
from django.db import connection, connections

from accounts.models import Role
from core.exceptions import BusinessRuleError
from inventory import services
from inventory.models import MovementType, StockLevel, StockMovement

from .conftest import make_tenant, stock_in

pytestmark = [
    pytest.mark.django_db(transaction=True),
    pytest.mark.skipif(connection.vendor != "postgresql", reason="needs Postgres row locks"),
]


def test_concurrent_sales_cannot_oversell():
    tenant = make_tenant("Concurrent", "c")
    stock_in(tenant, 1)  # exactly one unit on hand
    workers = 8
    barrier = threading.Barrier(workers)
    results: list[str] = []
    lock = threading.Lock()

    def sell():
        try:
            barrier.wait()
            services.record_movement(
                company=tenant["company"],
                user=tenant["users"][Role.STAFF],
                data=services.MovementInput(
                    movement_type=MovementType.SALE_OUT,
                    product=tenant["product"],
                    quantity=Decimal("1"),
                    from_warehouse=tenant["wh1"],
                ),
            )
            outcome = "ok"
        except BusinessRuleError:
            outcome = "rejected"
        finally:
            connections.close_all()
        with lock:
            results.append(outcome)

    threads = [threading.Thread(target=sell) for _ in range(workers)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert results.count("ok") == 1
    assert results.count("rejected") == workers - 1
    level = StockLevel.objects.get(product=tenant["product"], warehouse=tenant["wh1"])
    assert level.quantity == 0
    assert StockMovement.objects.filter(movement_type="SALE_OUT").count() == 1
