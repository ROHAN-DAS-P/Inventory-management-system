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


# autouse: runs before every test without being requested.
@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()  # throttle counters live in the cache
    yield


# Build a complete company: one user per role, two warehouses and one product.
# Two of these (tenant_a, tenant_b) are what make the isolation tests possible.
def make_tenant(name, prefix):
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
    return make_tenant("Alpha", "a")


@pytest.fixture
def tenant_b(db):
    return make_tenant("Beta", "b")


# An API client already logged in as `user`. force_authenticate skips the JWT step,
# so tests focus on behaviour (auth itself is tested in test_permissions_and_auth.py).
def client_for(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


@pytest.fixture
# Usage: client = api(tenant_a["users"][Role.STAFF]); client.get("/api/v1/products/")
def api():
    return client_for


# Put stock into a tenant's warehouse through the real service (a purchase).
def stock_in(tenant, qty, cost="10", wh="wh1"):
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
