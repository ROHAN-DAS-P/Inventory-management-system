"""Ledger, transfer atomicity, negative-stock policy, weighted average cost."""

from decimal import Decimal
from unittest import mock

import pytest

from accounts.models import Role
from core.exceptions import BusinessRuleError
from inventory import services
from inventory.models import ImmutableError, MovementType, StockLevel, StockMovement

from .conftest import stock_in

pytestmark = pytest.mark.django_db


def level(tenant, wh="wh1"):
    """Helper: the tenant's current quantity of its product in a warehouse (0 if none)."""
    lv = StockLevel.objects.filter(product=tenant["product"], warehouse=tenant[wh]).first()
    return lv.quantity if lv else Decimal("0")


def transfer_payload(tenant, qty):
    """Helper: the POST /movements/ body for a transfer of `qty` from wh1 to wh2."""
    return {
        "movement_type": "TRANSFER",
        "product": tenant["product"].pk,
        "from_warehouse": tenant["wh1"].pk,
        "to_warehouse": tenant["wh2"].pk,
        "quantity": qty,
    }


# --- transfers -----------------------------------------------------------------------------


def test_transfer_moves_stock_between_warehouses(api, tenant_a):
    """A transfer of 4 from 10 leaves 6 in the source and 4 in the destination."""
    stock_in(tenant_a, 10)
    res = api(tenant_a["users"][Role.MANAGER]).post(
        "/api/v1/movements/", transfer_payload(tenant_a, "4"), format="json"
    )
    assert res.status_code == 201, res.data
    assert level(tenant_a, "wh1") == 6
    assert level(tenant_a, "wh2") == 4


def test_transfer_is_atomic_when_destination_write_fails(tenant_a):
    """If anything fails after the source is debited, the whole movement rolls back.

    How: mock.patch makes the ledger insert raise *after* the source level was reduced. Both levels
    must still show their original quantities and no transfer row may exist, which proves the
    transaction rolled everything back.
    """
    stock_in(tenant_a, 10)
    with (
        mock.patch.object(
            services.StockMovement.objects, "create", side_effect=RuntimeError("db exploded")
        ),
        pytest.raises(RuntimeError),
    ):
        services.record_movement(
            company=tenant_a["company"],
            user=tenant_a["users"][Role.ADMIN],
            data=services.MovementInput(
                movement_type=MovementType.TRANSFER,
                product=tenant_a["product"],
                quantity=Decimal("4"),
                from_warehouse=tenant_a["wh1"],
                to_warehouse=tenant_a["wh2"],
            ),
        )
    assert level(tenant_a, "wh1") == 10
    assert level(tenant_a, "wh2") == 0
    assert StockMovement.objects.filter(movement_type=MovementType.TRANSFER).count() == 0


def test_transfer_rejected_when_insufficient_leaves_both_untouched(api, tenant_a):
    """Transferring 5 with only 3 on hand: 400 insufficient_stock and both levels unchanged."""
    stock_in(tenant_a, 3)
    res = api(tenant_a["users"][Role.ADMIN]).post(
        "/api/v1/movements/", transfer_payload(tenant_a, "5"), format="json"
    )
    assert res.status_code == 400
    assert res.data["error"]["code"] == "insufficient_stock"
    assert level(tenant_a, "wh1") == 3
    assert level(tenant_a, "wh2") == 0


def test_transfer_same_warehouse_rejected(api, tenant_a):
    """A transfer whose source and destination are the same warehouse is rejected (400)."""
    stock_in(tenant_a, 3)
    payload = transfer_payload(tenant_a, "1") | {"to_warehouse": tenant_a["wh1"].pk}
    res = api(tenant_a["users"][Role.ADMIN]).post("/api/v1/movements/", payload, format="json")
    assert res.status_code == 400


# --- negative stock ------------------------------------------------------------------------


def test_sale_that_would_go_negative_is_rejected_by_default(api, tenant_a):
    """Selling 3 with 2 on hand fails with insufficient_stock; nothing is recorded."""
    stock_in(tenant_a, 2)
    res = api(tenant_a["users"][Role.STAFF]).post(
        "/api/v1/movements/",
        {
            "movement_type": "SALE_OUT",
            "product": tenant_a["product"].pk,
            "from_warehouse": tenant_a["wh1"].pk,
            "quantity": "3",
        },
        format="json",
    )
    assert res.status_code == 400
    assert res.data["error"]["code"] == "insufficient_stock"
    assert level(tenant_a) == 2
    assert StockMovement.objects.filter(movement_type="SALE_OUT").count() == 0


def test_negative_stock_allowed_when_tenant_setting_on(api, tenant_a):
    """After the Admin enables allow_negative_stock, the same sale succeeds and stock is -3."""
    admin = tenant_a["users"][Role.ADMIN]
    res = api(admin).patch("/api/v1/company/", {"allow_negative_stock": True}, format="json")
    assert res.status_code == 200
    res = api(admin).post(
        "/api/v1/movements/",
        {
            "movement_type": "SALE_OUT",
            "product": tenant_a["product"].pk,
            "from_warehouse": tenant_a["wh1"].pk,
            "quantity": "3",
        },
        format="json",
    )
    assert res.status_code == 201
    assert level(tenant_a) == -3


def test_negative_adjustment_rejected(tenant_a):
    """A downward adjustment with no stock on hand is refused by the service."""
    with pytest.raises(BusinessRuleError):
        services.record_movement(
            company=tenant_a["company"],
            user=tenant_a["users"][Role.ADMIN],
            data=services.MovementInput(
                movement_type=MovementType.ADJUSTMENT,
                product=tenant_a["product"],
                quantity=Decimal("1"),
                from_warehouse=tenant_a["wh1"],
            ),
        )


# --- shape validation ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "payload_extra,field",
    [
        ({"movement_type": "PURCHASE_IN"}, "to_warehouse"),  # missing destination
        ({"movement_type": "SALE_OUT"}, "from_warehouse"),  # missing source
        ({"movement_type": "ADJUSTMENT"}, "non_field_errors"),  # neither side
    ],
)
def test_type_aware_validation(api, tenant_a, payload_extra, field):
    """Each movement type demands its own warehouse fields.

    How: Parametrised: a purchase without a destination, a sale without a source and an adjustment
    with neither each fail with an error on the expected field.
    """
    payload = {"product": tenant_a["product"].pk, "quantity": "1", "unit_cost": "1"} | payload_extra
    res = api(tenant_a["users"][Role.ADMIN]).post("/api/v1/movements/", payload, format="json")
    assert res.status_code == 400
    assert field in res.data["error"]["details"]


def test_quantity_must_be_positive(api, tenant_a):
    """A negative quantity is rejected (400)."""
    res = api(tenant_a["users"][Role.ADMIN]).post(
        "/api/v1/movements/",
        {
            "movement_type": "PURCHASE_IN",
            "product": tenant_a["product"].pk,
            "to_warehouse": tenant_a["wh1"].pk,
            "quantity": "-5",
            "unit_cost": "1",
        },
        format="json",
    )
    assert res.status_code == 400


# --- ledger immutability -------------------------------------------------------------------


def test_movements_cannot_be_edited_or_deleted(api, tenant_a):
    """The ledger is immutable at both levels.

    How: PATCH and DELETE on /movements/{id}/ return 405 (no such routes), and calling save() or
    delete() on the model raises ImmutableError.
    """
    movement = stock_in(tenant_a, 5)
    client = api(tenant_a["users"][Role.ADMIN])
    url = f"/api/v1/movements/{movement.pk}/"
    assert client.patch(url, {"quantity": "500"}, format="json").status_code == 405
    assert client.delete(url).status_code == 405
    movement.quantity = Decimal("500")
    with pytest.raises(ImmutableError):
        movement.save()
    with pytest.raises(ImmutableError):
        movement.delete()


# --- weighted average cost -----------------------------------------------------------------


def test_weighted_average_cost_and_valuation(api, tenant_a):
    """Weighted average cost end to end: receipts, sale, transfer and valuation.

    How: 10 @ 10 + 10 @ 20 -> average 15. A sale leaves at 15; a transfer carries 15 into the
    destination; the remaining 15 units are valued at 15 x 15 = 225.00.
    """
    stock_in(tenant_a, 10, cost="10")  # 10 @ 10
    stock_in(tenant_a, 10, cost="20")  # 10 @ 20  -> avg 15
    lv = StockLevel.objects.get(product=tenant_a["product"], warehouse=tenant_a["wh1"])
    assert lv.avg_cost == Decimal("15.0000")

    # Sale leaves at average cost; average unchanged.
    sale = services.record_movement(
        company=tenant_a["company"],
        user=tenant_a["users"][Role.STAFF],
        data=services.MovementInput(
            movement_type=MovementType.SALE_OUT,
            product=tenant_a["product"],
            quantity=Decimal("5"),
            from_warehouse=tenant_a["wh1"],
        ),
    )
    assert sale.unit_cost == Decimal("15.0000")

    # Transfer carries source average cost into destination.
    services.record_movement(
        company=tenant_a["company"],
        user=tenant_a["users"][Role.ADMIN],
        data=services.MovementInput(
            movement_type=MovementType.TRANSFER,
            product=tenant_a["product"],
            quantity=Decimal("5"),
            from_warehouse=tenant_a["wh1"],
            to_warehouse=tenant_a["wh2"],
        ),
    )
    dst = StockLevel.objects.get(product=tenant_a["product"], warehouse=tenant_a["wh2"])
    assert dst.avg_cost == Decimal("15.0000")

    res = api(tenant_a["users"][Role.MANAGER]).get("/api/v1/reports/valuation/")
    assert res.data["total_value"] == "225.00"  # 15 units * 15


def test_weighted_average_helper():
    """Unit test of the formula, including that a negative balance has no cost basis."""
    assert services.weighted_average(Decimal("0"), Decimal("0"), Decimal("5"), Decimal("4")) == 4
    assert services.weighted_average(
        Decimal("3"), Decimal("10"), Decimal("1"), Decimal("2")
    ) == Decimal("8.0000")
    # negative on-hand has no cost basis
    assert services.weighted_average(
        Decimal("-2"), Decimal("10"), Decimal("4"), Decimal("6")
    ) == Decimal("6.0000")


def test_rebuild_matches_incremental_levels(tenant_a):
    """Rebuilding levels from the ledger gives exactly the incrementally kept values."""
    stock_in(tenant_a, 10, cost="10")
    stock_in(tenant_a, 4, cost="13", wh="wh2")
    stock_in(tenant_a, 10, cost="20")
    before = {(lv.warehouse_id, lv.quantity, lv.avg_cost) for lv in StockLevel.objects.all()}
    services.rebuild_stock_levels(tenant_a["company"])
    after = {(lv.warehouse_id, lv.quantity, lv.avg_cost) for lv in StockLevel.objects.all()}
    assert before == after


def test_low_stock_detection(api, tenant_a):
    """Low stock uses the total across warehouses.

    How: 3 units (reorder level 5) -> listed as low; 3 more in another warehouse (total 6)
    -> no longer low, both in the report and in ?low_stock=true.
    """
    stock_in(tenant_a, 3)  # reorder level 5 -> low
    client = api(tenant_a["users"][Role.MANAGER])
    res = client.get("/api/v1/reports/low-stock/")
    assert [r["sku"] for r in res.data["results"]] == ["A-1"]
    stock_in(tenant_a, 3, wh="wh2")  # total 6 across warehouses -> not low
    assert client.get("/api/v1/reports/low-stock/").data["count"] == 0
    assert client.get("/api/v1/products/?low_stock=true").data["count"] == 0


def test_warehouse_stock_search_filters_products_not_the_warehouse(api, tenant_a):
    """?search on /warehouses/{id}/stock/ must search products; it previously also filtered the
    warehouse lookup itself, so a term not matching the warehouse returned 404.

    How: A product-name search returns that product (200); an unknown term returns an empty page
    (200), not 404.
    """
    stock_in(tenant_a, 3)
    client = api(tenant_a["users"][Role.STAFF])
    url = f"/api/v1/warehouses/{tenant_a['wh1'].pk}/stock/"

    res = client.get(url, {"search": "widget"})  # product name, not in warehouse name/code
    assert res.status_code == 200
    assert [r["product_sku"] for r in res.data["results"]] == ["A-1"]

    res = client.get(url, {"search": "no-such-product"})
    assert res.status_code == 200
    assert res.data["count"] == 0
