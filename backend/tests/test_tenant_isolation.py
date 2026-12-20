"""A user from tenant B must never see or modify tenant A's data."""

import pytest

from accounts.models import Role
from inventory.models import StockLevel

from .conftest import stock_in

pytestmark = pytest.mark.django_db


def test_list_endpoints_only_return_own_tenant(api, tenant_a, tenant_b):
    """Every list endpoint shows only the caller's company's rows.

    How: Both companies have stock; tenant B's Admin lists products, warehouses, movements, stock
    levels, users and audit logs, and must see none of tenant A's rows.
    """
    stock_in(tenant_a, 10)
    stock_in(tenant_b, 7)
    client = api(tenant_b["users"][Role.ADMIN])

    for url in [
        "/api/v1/products/",
        "/api/v1/warehouses/",
        "/api/v1/movements/",
        "/api/v1/stock-levels/",
        "/api/v1/users/",
        "/api/v1/audit-logs/",
    ]:
        res = client.get(url)
        assert res.status_code == 200, url
        for row in res.data["results"]:
            assert "a-" not in str(row.get("email", "")), url
            assert row.get("sku", "B").startswith("B"), url
    skus = {p["sku"] for p in client.get("/api/v1/products/").data["results"]}
    assert skus == {"B-1"}


@pytest.mark.parametrize(
    "url_tpl",
    [
        "/api/v1/products/{product}/",
        "/api/v1/warehouses/{wh1}/",
        "/api/v1/movements/{movement}/",
        "/api/v1/warehouses/{wh1}/stock/",
        "/api/v1/users/{admin}/",
    ],
)
def test_cross_tenant_detail_returns_404(api, tenant_a, tenant_b, url_tpl):
    """Opening another company's object by id returns 404 (not 403).

    Why: 404 reveals nothing, not even that the id exists. Parametrised over product, warehouse,
    movement, warehouse stock and user detail URLs.
    """
    movement = stock_in(tenant_a, 10)
    url = url_tpl.format(
        product=tenant_a["product"].pk,
        wh1=tenant_a["wh1"].pk,
        movement=movement.pk,
        admin=tenant_a["users"][Role.ADMIN].pk,
    )
    res = api(tenant_b["users"][Role.ADMIN]).get(url)
    assert res.status_code == 404
    assert res.data["error"]["code"] == "not_found"


def test_cannot_update_or_delete_other_tenant_product(api, tenant_a, tenant_b):
    """PATCH and DELETE on another company's product return 404 and change nothing."""
    client = api(tenant_b["users"][Role.ADMIN])
    url = f"/api/v1/products/{tenant_a['product'].pk}/"
    assert client.patch(url, {"name": "hacked"}, format="json").status_code == 404
    assert client.delete(url).status_code == 404
    tenant_a["product"].refresh_from_db()
    assert tenant_a["product"].name == "Alpha widget"


def test_cannot_reference_other_tenant_objects_in_movement(api, tenant_a, tenant_b):
    """Foreign product / warehouse ids in a request body are rejected and stock is untouched.

    How: Tenant B posts a purchase with A's product, then with A's warehouse; both get 400 on that
    field and no StockLevel appears in A's warehouse.
    """
    client = api(tenant_b["users"][Role.ADMIN])
    res = client.post(
        "/api/v1/movements/",
        {
            "movement_type": "PURCHASE_IN",
            "product": tenant_a["product"].pk,
            "to_warehouse": tenant_b["wh1"].pk,
            "quantity": "5",
            "unit_cost": "1",
        },
        format="json",
    )
    assert res.status_code == 400
    assert "product" in res.data["error"]["details"]

    res = client.post(
        "/api/v1/movements/",
        {
            "movement_type": "PURCHASE_IN",
            "product": tenant_b["product"].pk,
            "to_warehouse": tenant_a["wh1"].pk,
            "quantity": "5",
            "unit_cost": "1",
        },
        format="json",
    )
    assert res.status_code == 400
    assert "to_warehouse" in res.data["error"]["details"]
    assert not StockLevel.objects.filter(warehouse=tenant_a["wh1"]).exists()


def test_cannot_assign_other_tenant_category(api, tenant_a, tenant_b):
    """A product cannot be created in another company's category (400 on "category")."""
    from inventory.models import Category

    cat_a = Category.objects.create(company=tenant_a["company"], name="Secret")
    res = api(tenant_b["users"][Role.ADMIN]).post(
        "/api/v1/products/",
        {
            "sku": "NEW",
            "name": "x",
            "category": cat_a.pk,
        },
        format="json",
    )
    assert res.status_code == 400
    assert "category" in res.data["error"]["details"]


def test_reports_are_tenant_scoped(api, tenant_a, tenant_b):
    """The valuation report only counts the caller's stock (A's 5000 is not in B's 3.00)."""
    stock_in(tenant_a, 100, cost="50")  # 5000 value in A
    stock_in(tenant_b, 1, cost="3")
    res = api(tenant_b["users"][Role.ADMIN]).get("/api/v1/reports/valuation/")
    assert res.data["total_value"] == "3.00"
    assert [r["sku"] for r in res.data["results"]] == ["B-1"]


def test_same_sku_allowed_in_different_tenants(api, tenant_a, tenant_b):
    """SKU uniqueness is per company: B can create "A-1" even though A has it."""
    res = api(tenant_b["users"][Role.ADMIN]).post(
        "/api/v1/products/", {"sku": "A-1", "name": "Same SKU as tenant A"}, format="json"
    )
    assert res.status_code == 201


def test_sku_unique_within_tenant(api, tenant_a):
    """Within one company, a duplicate SKU (any letter case) is rejected with 400."""
    res = api(tenant_a["users"][Role.ADMIN]).post(
        "/api/v1/products/", {"sku": "a-1", "name": "dup"}, format="json"
    )
    assert res.status_code == 400
    assert "sku" in res.data["error"]["details"]
