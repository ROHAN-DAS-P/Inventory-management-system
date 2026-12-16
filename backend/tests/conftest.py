from decimal import Decimal

import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

from accounts.models import Company, Role, User
from inventory import services
from inventory.models import MovementType, Product, Warehouse


@pytest.fixture(autouse=True)
def _clear_cache():
    cache.clear()  # throttle counters live in the cache
    yield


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
def tenant_a(db):
    return make_tenant("Alpha", "a")


@pytest.fixture
def tenant_b(db):
    return make_tenant("Beta", "b")


def client_for(user):
    client = APIClient()
    client.force_authenticate(user)
    return client


@pytest.fixture
def api():
    return client_for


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
