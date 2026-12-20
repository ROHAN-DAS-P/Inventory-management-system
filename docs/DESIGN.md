# Design — Multi-Tenant Stock Management MVP

SDLC stage 3 (Design). Implements [`SPEC.md`](SPEC.md).

## 1. Architecture

```
┌──────────────┐  fetch + Bearer JWT   ┌────────────────────────────┐      ┌────────────┐
│  Next.js     │ ────────────────────▶ │ Django + DRF  /api/v1/     │ ───▶ │ PostgreSQL │
│  (App Router,│ ◀──────────────────── │  accounts  inventory       │      └────────────┘
│  client-side)│   JSON / error env.   │  audit     reports         │
└──────────────┘                       └────────────────────────────┘
```

- **Multi-tenancy model: shared database, shared schema, `company_id` column.** Simplest to operate, migrations run once, and isolation is enforced in one well-tested layer. Schema-per-tenant (django-tenants) was rejected for the time box and operational cost.
- **Backend apps**
  - `core` — tenant base classes (`TenantModel` + `for_company()`, `TenantScopedMixin` / `TenantModelViewSet`, `TenantPrimaryKeyRelatedField`), permissions, exception handler, pagination, and `openapi.py` (Swagger grouping, ordering and summaries).
  - `accounts` — `Company`, `User` (custom, email login, `company` + `role`), `Invitation`, auth endpoints.
  - `inventory` — `Category`, `Product`, `Warehouse`, `Supplier`, `StockMovement`, `StockLevel`, and `services.py` (the only code that writes stock).
  - `audit` — `AuditLog` + `record()` helper.
  - `reports` — read-only aggregate endpoints.
- **Frontend**: Next.js (TypeScript, App Router) rendered client-side; a single `api.ts` wrapper adds the bearer token, refreshes once on 401 (single-flight promise shared by concurrent requests), then retries.

## 2. Data model

```
Company(id, name, slug, allow_negative_stock, created_at)
User(id, email*, first_name, last_name, company→Company, role{ADMIN,MANAGER,STAFF}, is_active)
Invitation(id, company, email, role, token*, invited_by→User, expires_at, accepted_at)

Category(id, company, name)                          unique(company, name)
Product(id, company, sku, name, category?, unit, cost_price, selling_price,
        reorder_level, barcode?, is_active)          unique(company, sku)
Warehouse(id, company, name, code, address, is_active) unique(company, code)
Supplier(id, company, name, email, phone, address)

StockMovement(id, company, movement_type, product, from_warehouse?, to_warehouse?,
              quantity>0, unit_cost, supplier?, reference, note, created_by, created_at)
              -- insert-only
StockLevel(id, company, product, warehouse, quantity, avg_cost, updated_at)
              unique(product, warehouse)
AuditLog(id, company, actor?, action, entity_type, entity_id, changes JSON, created_at)
```

All money/quantity fields are `Decimal` (`max_digits=14, decimal_places=4` for qty, 2 for prices, 4 for avg cost).

### Why a denormalised `StockLevel` (spec choice)

| | Compute from ledger | Denormalised `StockLevel` (**chosen**) |
|---|---|---|
| Read cost | O(movements) aggregate every read | O(1) row read |
| Negative-stock check | needs aggregate + lock on something anyway | `SELECT … FOR UPDATE` on the level row |
| Weighted avg cost | must replay full history in order | maintained incrementally |
| Drift risk | none | mitigated: only `services.record_movement()` writes it, inside the same transaction; ledger is source of truth and a `rebuild_stock_levels` command can recompute it |

## 3. Tenant isolation — defence in depth

1. **Queryset level** — `TenantModel.objects.for_company(company)`; `TenantScopedMixin.get_queryset()` always filters by `request.user.company`. Detail lookups on another tenant's id therefore return **404** (no existence leak).
2. **Write level** — `perform_create` injects `company` from the authenticated user; `company` is never a writable serializer field.
3. **Relation level** — `TenantPrimaryKeyRelatedField` restricts the selectable queryset for every FK in a request body (product, warehouse, category, supplier) to the caller's tenant → foreign ids are rejected as “object does not exist”.
4. **Permission level** — `IsTenantMember` (authenticated, active, has company) + role permissions; `has_object_permission` double-checks `obj.company_id == user.company_id`.
5. **Service level** — `record_movement()` asserts that product/warehouses/supplier belong to the movement's company before touching stock.

## 4. Stock movement algorithm (`inventory/services.py`)

```
with transaction.atomic():
    validate type rules + tenant ownership
    levels = lock StockLevel rows for (product, wh) in sorted(wh ids)   # get_or_create + select_for_update
    if from_wh: check negative (unless company.allow_negative_stock); level.quantity -= qty
                unit_cost snapshot = from_level.avg_cost
    if to_wh:   new_avg = (max(q,0)*avg + qty*cost) / (max(q,0)+qty); level.quantity += qty
    save levels; insert StockMovement; insert AuditLog
```

Any exception rolls back everything → transfer atomicity by construction.

## 5. API surface (`/api/v1/`)

| Endpoint | Methods | Role |
|---|---|---|
| `auth/signup/`, `auth/login/`, `auth/refresh/`, `auth/accept-invite/` | POST | public, throttled |
| `auth/me/` | GET | any |
| `company/` | GET, PATCH | GET any / PATCH admin |
| `users/` | GET, PATCH (role, is_active) | admin |
| `invitations/` | GET, POST, DELETE | admin |
| `categories/`, `products/`, `warehouses/`, `suppliers/` | CRUD | read all / write manager+ |
| `warehouses/{id}/stock/` | GET | all |
| `stock-levels/` | GET | all |
| `movements/` | GET, POST | all (type-gated) |
| `reports/stock-summary/`, `reports/low-stock/`, `reports/movements/`, `reports/valuation/`, `reports/dashboard/` | GET | manager+ (dashboard: all) |
| `audit-logs/` | GET | admin |
| `/api/schema/`, `/api/docs/` | GET | public |

Swagger UI (`/api/docs/`) is organised by `core/openapi.py` into numbered groups that follow
the workflow — 1. Authentication, 2. Company settings, 3. Users & invitations, 4. Categories,
5. Products, 6. Warehouses & stock levels, 7. Suppliers, 8. Stock movements, 9. Reports,
10. Audit log. Within a group operations run list → create → get → update → delete; each has
a one-line summary and an **Access** note generated from its permission class.

Every backend class and function has a docstring: an optional API-facing first part,
then **Purpose / Why / How** notes for developers. Swagger shows only the text before the
first `Purpose:` line (`api_text()` and the `strip_developer_notes` hook in `core/openapi.py`),
so the developer notes never leak into the public API docs.

Error envelope (all 4xx/5xx from DRF):

```json
{ "error": { "code": "validation_error", "message": "Invalid input.", "details": { "sku": ["..."] } } }
```

## 6. Frontend structure

```
src/lib/api.ts                   fetch wrapper, token storage, single-flight refresh, error parsing
src/lib/auth.tsx                 AuthProvider / useAuth (current user, can(role), login, signup, logout)
src/lib/hooks.ts                 useFetch (loading / error / reload), useDebounced (search boxes)
src/lib/types.ts                 TypeScript types mirroring the API responses
src/lib/format.ts                money / quantity / date formatting, movement labels and colours
src/components/AppShell.tsx      session guard, sidebar nav filtered by role, header, per-page role check
src/components/ui.tsx            Button, Field, Modal, Pagination, StatCard, Badge, Alert and the
                                 DataState wrapper (loading / empty / error states)
src/components/MovementTable.tsx movement history table (dashboard, movements, reports)
src/app/(auth)/                  login, signup, accept-invite
src/app/(app)/                   dashboard, products, warehouses, warehouses/[id], movements,
                                 suppliers, users, reports, settings (company + audit log)
```

`(auth)` and `(app)` are Next.js route groups: they share a layout (the centred card, or the
authenticated `AppShell`) without adding a segment to the URL.
