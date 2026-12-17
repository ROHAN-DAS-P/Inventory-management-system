# Specification — Multi-Tenant Stock Management MVP

SDLC stage 2 (Specification), derived from [`INTENT.md`](../INTENT.md).
Time box: 2 days. Guiding rule from the intent: *a correct, secure core over feature count.*

## 1. Scope

### In scope (MVP — must work end to end)

| ID | Requirement | Acceptance criteria |
|----|-------------|---------------------|
| R1 | Company signup | `POST /api/v1/auth/signup/` creates a `Company` and its first `ADMIN` user atomically and returns JWT pair. Duplicate email → 400. |
| R2 | JWT auth | Login returns access (15 min) + refresh (7 days, rotating). `POST /auth/refresh/` issues a new pair. Inactive users cannot log in or refresh. |
| R3 | Roles | `ADMIN`, `MANAGER`, `STAFF` with the permission matrix in §2. Enforced by DRF permission classes, not only the UI. |
| R4 | Invites | Admin creates invite (email + role) → token link is logged to the console and returned in the API response. `POST /auth/accept-invite/` with token + password creates the user in the inviter's company. Tokens expire after 72 h and are single use. |
| R5 | Tenant isolation | Every tenant-owned row has a `company` FK. All querysets go through a tenant-scoped base; foreign keys in request bodies are validated against the caller's tenant. Cross-tenant access → 404. |
| R6 | Products | CRUD; SKU unique per tenant (DB constraint); category (flat), UoM, cost/selling price, reorder level, optional barcode, active flag. |
| R7 | Warehouses | CRUD; per-warehouse stock view. |
| R8 | Suppliers | CRUD; optional link from `PURCHASE_IN` movements. |
| R9 | Stock movements | Immutable ledger (no update/delete via API or ORM `save()` on an existing row). Types `PURCHASE_IN`, `SALE_OUT`, `TRANSFER`, `ADJUSTMENT`, `RETURN` with type-specific warehouse rules (§3). |
| R10 | Atomic transfers | A transfer deducts and adds inside one DB transaction with row locks; any failure leaves both levels unchanged. |
| R11 | Negative stock | Tenant setting `allow_negative_stock` (default **false**). When false, a movement that would make any level < 0 is rejected with 400. |
| R12 | Stock levels | Denormalised `StockLevel(product, warehouse, quantity, avg_cost)` updated in the same transaction as the movement. |
| R13 | Valuation | Weighted average cost per product per warehouse; valuation = Σ quantity × avg_cost. |
| R14 | Low stock | Product is low when total quantity across warehouses ≤ reorder level. |
| R15 | Audit log | Rows for every movement, user invite/role change/deactivation, company settings change. Read-only endpoint for admins. |
| R16 | API quality | `/api/v1/` prefix, pagination, `django-filter` filtering, search, ordering, OpenAPI at `/api/docs/`, consistent error envelope, throttled auth endpoints. |
| R17 | Reports | Stock summary per warehouse, low-stock products, movement history (date range + type), inventory valuation. |
| R18 | Frontend | Next.js pages: signup/login, dashboard, products, warehouses (+stock view), movements, users (admin), reports; role-aware UI; transparent token refresh; loading/empty/error states; tablet-friendly. |
| R19 | Engineering | `.env` config, docker-compose (db + backend + frontend), committed migrations, `seed_demo` command, ruff + ESLint, tests listed in §5. |

### Out of scope (deliberate trade-offs — see README)

Bonus items (CSV import/export, real-time notifications, barcode scanning, subscription tiers, Celery snapshots), real email delivery, password reset, httpOnly-cookie token storage, per-tenant custom roles, multi-currency, product variants/lots/serials.

## 2. Permission matrix

| Resource | Admin | Manager | Staff |
|----------|-------|---------|-------|
| Products, categories, warehouses, suppliers — read | ✅ | ✅ | ✅ |
| Products, categories, warehouses, suppliers — write | ✅ | ✅ | ❌ |
| Movements — read | ✅ | ✅ | ✅ |
| Movements — create `PURCHASE_IN`, `SALE_OUT`, `RETURN` | ✅ | ✅ | ✅ |
| Movements — create `TRANSFER`, `ADJUSTMENT` | ✅ | ✅ | ❌ |
| Stock levels — read | ✅ | ✅ | ✅ |
| Reports | ✅ | ✅ | ❌ |
| Users & invites, company settings, audit log | ✅ | ❌ | ❌ |

Interpretation note: the intent says Staff may “record stock in/out only”. Transfers and adjustments are stock *corrections/re-allocations* rather than in/out, so they are restricted to Manager+.

## 3. Movement rules

| Type | from_warehouse | to_warehouse | unit_cost | Effect |
|------|---------------|--------------|-----------|--------|
| `PURCHASE_IN` | — | required | required | +qty at `to`, re-average cost. Optional `supplier`. |
| `SALE_OUT` | required | — | ignored (snapshot of avg cost stored) | −qty at `from` |
| `TRANSFER` | required | required (≠ from) | ignored (source avg cost stored) | −qty at `from`, +qty at `to` at source avg cost |
| `ADJUSTMENT` | exactly one of from/to | | optional for increases (defaults to current avg) | ± qty |
| `RETURN` | — | required | optional (defaults to current avg) | +qty at `to` (customer return) |

`quantity` is always a positive decimal; direction comes from the warehouse fields.

## 4. Non-functional

- Security: no cross-tenant data leakage; passwords hashed by Django; secrets from `.env` only; auth endpoints throttled.
- Concurrency: `SELECT … FOR UPDATE` on affected `StockLevel` rows, locked in a deterministic order to avoid deadlocks.
- Consistency: every movement + stock level update + audit row commits together or not at all.

## 5. Required tests

1. Tenant isolation — user from tenant B gets 404 on tenant A's product/warehouse/movement detail, and cannot reference tenant A's product in a movement.
2. Transfer atomicity — a failing transfer leaves source and destination quantities unchanged.
3. Negative stock rejection — disallowed by default; allowed when the tenant setting is on.
4. Role permission checks — staff cannot create products, transfers, or invites; manager cannot manage users.
5. Plus: weighted average cost math, ledger immutability, invite flow, signup.
6. Added after the initial spec — concurrency on Postgres: parallel sales of the last unit
   cannot oversell (exactly one succeeds), and parallel first receipts into an empty
   product/warehouse create a single `StockLevel` row. Skipped on SQLite, which has no row locks.
