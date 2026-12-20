"""Shared pytest fixtures and helpers, available to every test file automatically.

Fixtures are set-up functions pytest runs when a test names them as an argument,
e.g. ``def test_x(api, tenant_a): ...``. The ``db`` fixture (from pytest-django) gives
each test a database that is rolled back afterwards, so tests never affect each other.
"""

from decimal import Decimal

import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

from accounts.models import Company, Role, User
from inventory import services
from inventory.models import MovementType, Product, Warehouse


@pytest.fixture(autouse=True)
def _clear_cache():
    """Fixture (autouse): empty the cache before every test.

    Why: The login rate limiter keeps its counters in the cache; without clearing it, one test's
    logins could make a later test fail with 429.

    How: autouse=True runs it for every test without the test asking for it.
    """
    cache.clear()  # throttle counters live in the cache
    yield


def make_tenant(name, prefix):
    """Build a complete company for a test and return its parts in a dict.

    Purpose: The standard test tenant: one user per role, two warehouses (MAIN, SEC) and one product
    (SKU "<PREFIX>-1", reorder level 5).

    Why: Two of these (tenant_a, tenant_b) make isolation tests possible: everything tenant B does
    must never touch tenant A.

    How: Creates the rows directly in the database; returns {"company", "users", "wh1", "wh2",
    "product"}, where users is keyed by role.
    """
    company = Company.objects.create(name=name)
    users = {
        role: User.objects.create_user(
            email=f"{prefix}-{role.lower()}@example.com",
            password="pw-Strong-123",
            company=company,
            role=role,
        )
        for role in Role.values
    }
    wh1 = Warehouse.objects.create(company=company, name="Main", code="MAIN")
    wh2 = Warehouse.objects.create(company=company, name="Second", code="SEC")
    product = Product.objects.create(
        company=company,
        sku=f"{prefix.upper()}-1",
        name=f"{name} widget",
        cost_price=Decimal("10"),
        reorder_level=Decimal("5"),
    )
    return {"company": company, "users": users, "wh1": wh1, "wh2": wh2, "product": product}


@pytest.fixture
# Requesting `db` gives this fixture database access.
def tenant_a(db):
    """Fixture: company "Alpha" (prefix "a"). Asking for `db` gives database access."""
    return make_tenant("Alpha", "a")


@pytest.fixture
def tenant_b(db):
    """Fixture: company "Beta" (prefix "b"), the "other company" in isolation tests."""
    return make_tenant("Beta", "b")


def client_for(user):
    """Return an API client already logged in as `user`.

    Why: force_authenticate skips the JWT step, so tests focus on behaviour; auth itself is tested
    end to end in test_permissions_and_auth.py.
    """
    client = APIClient()
    client.force_authenticate(user)
    return client


@pytest.fixture
# Usage: client = api(tenant_a["users"][Role.STAFF]); client.get("/api/v1/products/")
def api():
    """Fixture: gives tests the client_for function.

    Usage: client = api(tenant_a["users"][Role.STAFF]); client.get("/api/v1/products/")
    """
    return client_for


def stock_in(tenant, qty, cost="10", wh="wh1"):
    """Put `qty` units into a tenant's warehouse as a purchase at `cost`.

    Why: Uses the real stock service, so tests start from realistic levels and costs.
    """
    return services.record_movement(
        company=tenant["company"],
        user=tenant["users"][Role.ADMIN],
        data=services.MovementInput(
            movement_type=MovementType.PURCHASE_IN,
            product=tenant["product"],
            quantity=Decimal(qty),
            to_warehouse=tenant[wh],
            unit_cost=Decimal(cost),
        ),
    )
