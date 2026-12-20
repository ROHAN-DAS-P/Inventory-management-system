"""Stock domain service — the ONLY code path that changes stock.

``record_movement`` validates the movement, locks the affected ``StockLevel`` rows,
applies quantity + weighted-average-cost changes, inserts the immutable ledger row and
an audit entry, all inside one database transaction. Any failure rolls everything back,
which is what makes transfers atomic.

Who calls it: the movements API (inventory/views.py) and the seed_demo command, so demo
data obeys exactly the same rules as real requests.
"""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction

from audit.models import record
from core.exceptions import BusinessRuleError

from .models import ZERO, MovementType, Product, StockLevel, StockMovement, Supplier, Warehouse

# Average cost is rounded to 4 decimal places.
COST_Q = Decimal("0.0001")

# (needs_from, needs_to). None = "exactly one of the two" (adjustment).
WAREHOUSE_RULES = {
    MovementType.PURCHASE_IN: (False, True),
    MovementType.SALE_OUT: (True, False),
    MovementType.TRANSFER: (True, True),
    MovementType.RETURN: (False, True),
    MovementType.ADJUSTMENT: None,
}

# Staff may only record purchases, sales and returns. Transfers and adjustments are
# corrections, so they need Manager or Admin (checked in the view).
MANAGER_ONLY_TYPES = {MovementType.TRANSFER, MovementType.ADJUSTMENT}


@dataclass
class MovementInput:
    """Purpose: The input of record_movement(): what to move, where, and at what cost.

    Why: A plain dataclass keeps the service independent of DRF and HTTP. The API view and the
    seed_demo command both build one, so they follow exactly the same rules.

    How: Holds model instances (product, warehouses, supplier) already loaded and checked by the
    caller, plus quantity, optional unit cost, reference and note.
    """

    movement_type: str
    product: Product
    quantity: Decimal
    from_warehouse: Warehouse | None = None
    to_warehouse: Warehouse | None = None
    unit_cost: Decimal | None = None
    supplier: Supplier | None = None
    reference: str = ""
    note: str = ""


def weighted_average(old_qty: Decimal, old_avg: Decimal, in_qty: Decimal, in_cost: Decimal):
    """New average cost after receiving ``in_qty`` at ``in_cost``.

    A negative on-hand balance carries no cost basis, so it is treated as zero.

    Purpose: Keep each StockLevel's avg_cost up to date as stock comes in.

    Why: Weighted average cost (WAC) values stock at the average price paid, which is simple and
    accurate when items are interchangeable.

    How: (on_hand x old_avg + in_qty x in_cost) / (on_hand + in_qty), rounded to 4 places. Example:
    10 at 5.00 on hand + 10 at 7.00 received -> 6.00 per unit.
    """
    # Example: 10 units at 5.00 on hand, receive 10 at 7.00
    #   -> (10 x 5.00 + 10 x 7.00) / 20 = 6.00 per unit.
    base_qty = max(old_qty, ZERO)
    total_qty = base_qty + in_qty
    # Still nothing positive on hand afterwards: the incoming cost is the best estimate.
    if total_qty <= 0:
        return in_cost
    return ((base_qty * old_avg + in_qty * in_cost) / total_qty).quantize(COST_Q, ROUND_HALF_UP)


def validate_shape(data: MovementInput):
    """Type-specific warehouse/cost rules. Raises BusinessRuleError.

    Purpose: Check a movement makes sense before touching the database.

    Why: Each type has its own rules (a sale needs a source, a purchase needs a cost, ...), and the
    client should see every problem at once.

    How: Collects errors per field from WAREHOUSE_RULES and the cost/supplier/active checks, then
    raises one BusinessRuleError (400) with all of them.
    """
    # Collect every problem first so the client sees all field errors at once.
    errors = {}
    rule = WAREHOUSE_RULES.get(data.movement_type)
    has_from, has_to = data.from_warehouse is not None, data.to_warehouse is not None

    if data.movement_type not in WAREHOUSE_RULES:
        errors["movement_type"] = ["Unknown movement type."]
    # ADJUSTMENT: from_warehouse = decrease, to_warehouse = increase, never both.
    elif rule is None:
        if has_from == has_to:
            errors["non_field_errors"] = [
                "Adjustment needs exactly one of from_warehouse (decrease) or to_warehouse "
                "(increase)."
            ]
    else:
        # Other types: each warehouse field is either required or forbidden.
        need_from, need_to = rule
        if need_from and not has_from:
            errors["from_warehouse"] = ["Required for this movement type."]
        if not need_from and has_from:
            errors["from_warehouse"] = ["Not allowed for this movement type."]
        if need_to and not has_to:
            errors["to_warehouse"] = ["Required for this movement type."]
        if not need_to and has_to:
            errors["to_warehouse"] = ["Not allowed for this movement type."]

    if has_from and has_to and data.from_warehouse.pk == data.to_warehouse.pk:
        errors["to_warehouse"] = ["Source and destination must differ."]
    if data.quantity is None or data.quantity <= 0:
        errors["quantity"] = ["Must be greater than zero."]
    if data.movement_type == MovementType.PURCHASE_IN and data.unit_cost is None:
        errors["unit_cost"] = ["Required for purchases."]
    if data.unit_cost is not None and data.unit_cost < 0:
        errors["unit_cost"] = ["Cannot be negative."]
    # A supplier only makes sense on purchases.
    if data.supplier is not None and data.movement_type != MovementType.PURCHASE_IN:
        errors["supplier"] = ["Only purchases can reference a supplier."]
    if not data.product.is_active:
        errors["product"] = ["Product is inactive."]
    for field in ("from_warehouse", "to_warehouse"):
        wh = getattr(data, field)
        if wh is not None and not wh.is_active:
            errors[field] = ["Warehouse is inactive."]

    if errors:
        raise BusinessRuleError(errors)


def _assert_same_tenant(company, data: MovementInput):
    """Raise if the product, a warehouse or the supplier belongs to another company.

    Purpose / Why: Defence in depth: serializers already scope these ids, but the service must never
    trust its caller with cross-tenant objects (e.g. future scripts or imports).
    """
    # Defence in depth: serializers already scope these, but the service must never
    # trust its caller with cross-tenant objects.
    for obj in (data.product, data.from_warehouse, data.to_warehouse, data.supplier):
        if obj is not None and obj.company_id != company.pk:
            raise BusinessRuleError("Referenced object does not belong to your company.")


def _lock_levels(company, product, warehouses):
    """get_or_create + SELECT FOR UPDATE, always in warehouse-id order to avoid deadlocks.

    Concurrent first receipts into an empty (product, warehouse) slot are safe: the unique
    constraint makes the losing INSERT wait for the winner's commit and raise IntegrityError, which
    get_or_create catches (inside a savepoint) before re-reading the now-committed row. Covered by
    tests/test_concurrency.py on Postgres.

    Purpose: Return the StockLevel rows a movement will change, locked for this transaction.

    Why: While we hold the lock, no other request can change these rows, so the stock check and
    update cannot be interleaved with another sale. Two transfers A->B and B->A at the same time
    would deadlock if each locked its own source first; locking in ascending id order makes both
    lock the same row first.
    """
    levels = {}
    # Two transfers A->B and B->A at the same time would deadlock if each locked its
    # source first. Locking in ascending id order means both lock the same row first.
    for wh in sorted(warehouses, key=lambda w: w.pk):
        # Make sure the row exists (the first movement into a slot creates it)...
        StockLevel.objects.get_or_create(company=company, product=product, warehouse=wh)
        # ...then lock it: other transactions touching this row wait until we commit.
        levels[wh.pk] = StockLevel.objects.select_for_update().get(product=product, warehouse=wh)
    return levels


@transaction.atomic
def record_movement(*, company, user, data: MovementInput) -> StockMovement:
    """Record one stock movement and update stock, atomically.

    Purpose: The ONLY function that changes stock (used by the API and seed_demo).

    Why: One code path for every stock change means the rules (tenant checks, negative stock,
    average cost, audit) are written, tested and locked down in one place.

    How (all inside @transaction.atomic, so any error undoes everything):
      1. Check tenant ownership and the movement's shape.
      2. Lock the company row (its negative-stock policy cannot change mid-way) and
         the affected StockLevel rows.
      3. Outbound side: refuse if stock would go negative (unless allowed), take the
         current average cost as the movement's cost, subtract the quantity.
      4. Inbound side: work out the cost if none was given, update the weighted
         average, add the quantity.
      5. Insert the immutable StockMovement row and 6. its audit entry.
    Raises BusinessRuleError (400), e.g. code "insufficient_stock".
    """
    # 1. Validate before touching the database.
    _assert_same_tenant(company, data)
    validate_shape(data)

    # Lock the company row too so the negative-stock policy can't flip mid-movement.
    # 2. Lock the rows we will read and change.
    company = type(company).objects.select_for_update().get(pk=company.pk)

    warehouses = [w for w in (data.from_warehouse, data.to_warehouse) if w is not None]
    levels = _lock_levels(company, data.product, warehouses)
    qty = data.quantity
    unit_cost = data.unit_cost

    # 3. Outbound side (sale, transfer source, negative adjustment).
    if data.from_warehouse is not None:
        src = levels[data.from_warehouse.pk]
        # We hold the row lock, so no other request can sell the same units in between:
        # this check and the update below are safe under concurrency.
        if not company.allow_negative_stock and src.quantity - qty < 0:
            raise BusinessRuleError(
                {
                    "quantity": [
                        f"Insufficient stock in {data.from_warehouse.code}: "
                        f"available {src.quantity.normalize():f}, requested {qty.normalize():f}."
                    ]
                },
                code="insufficient_stock",
            )
        # Outbound movements leave at the current average cost (cost snapshot on the ledger).
        unit_cost = src.avg_cost
        src.quantity -= qty
        src.save(update_fields=["quantity", "updated_at"])

    # 4. Inbound side (purchase, return, transfer destination, positive adjustment).
    if data.to_warehouse is not None:
        dst = levels[data.to_warehouse.pk]
        if unit_cost is None:  # return / positive adjustment without explicit cost
            unit_cost = dst.avg_cost if dst.avg_cost > 0 else data.product.cost_price
        # A transfer arrives at the source's average cost, so value moves with the stock.
        dst.avg_cost = weighted_average(dst.quantity, dst.avg_cost, qty, unit_cost)
        dst.quantity += qty
        dst.save(update_fields=["quantity", "avg_cost", "updated_at"])

    # 5. Append the ledger row, then 6. the audit entry, in the same transaction.
    movement = StockMovement.objects.create(
        company=company,
        movement_type=data.movement_type,
        product=data.product,
        from_warehouse=data.from_warehouse,
        to_warehouse=data.to_warehouse,
        quantity=qty,
        unit_cost=unit_cost or ZERO,
        supplier=data.supplier,
        reference=data.reference,
        note=data.note,
        created_by=user,
    )
    record(
        company=company,
        actor=user,
        action="movement.created",
        entity=movement,
        changes={
            "type": movement.movement_type,
            "sku": data.product.sku,
            "quantity": str(qty),
            "from": data.from_warehouse.code if data.from_warehouse else None,
            "to": data.to_warehouse.code if data.to_warehouse else None,
            "unit_cost": str(movement.unit_cost),
        },
    )
    return movement


def rebuild_stock_levels(company):
    """Recompute StockLevel rows from the ledger (drift repair / verification).

    Purpose: Prove or restore that StockLevel matches the movement history.

    Why: StockLevel is a cache; if it ever drifted (e.g. a manual database edit), it can be rebuilt
    from the source of truth. A test checks rebuilt == incrementally kept values.

    How: In one transaction, delete the company's levels, replay every movement in order with the
    same weighted-average maths, then bulk-create the resulting rows.
    """
    with transaction.atomic():
        StockLevel.objects.for_company(company).delete()
        # (product_id, warehouse_id) -> [quantity, avg_cost]
        state: dict[tuple[int, int], list[Decimal]] = {}
        for m in StockMovement.objects.for_company(company).order_by("created_at", "id"):
            if m.from_warehouse_id:
                s = state.setdefault((m.product_id, m.from_warehouse_id), [ZERO, ZERO])
                s[0] -= m.quantity
            if m.to_warehouse_id:
                s = state.setdefault((m.product_id, m.to_warehouse_id), [ZERO, ZERO])
                s[1] = weighted_average(s[0], s[1], m.quantity, m.unit_cost)
                s[0] += m.quantity
        StockLevel.objects.bulk_create(
            StockLevel(company=company, product_id=p, warehouse_id=w, quantity=q, avg_cost=a)
            for (p, w), (q, a) in state.items()
        )
