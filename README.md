# StockPilot — Multi-Tenant Stock Management (MVP)

A multi-tenant inventory system: companies sign up independently, invite their team with
role-based access, manage products / warehouses / suppliers, and record stock through an
**immutable movement ledger** with weighted-average-cost valuation and strict per-company
data isolation.

| Layer | Tech |
|-------|------|
| Backend | Django 5 + Django REST Framework, SimpleJWT, django-filter, drf-spectacular |
| Frontend | Next.js 15 (App Router, TypeScript, Tailwind CSS) |
| Database | PostgreSQL 16 (SQLite is used only for the fast test suite) |
| Tooling | pytest, ruff (lint + format), ESLint, docker-compose |

SDLC artefacts: [`INTENT.md`](INTENT.md) → [`docs/SPEC.md`](docs/SPEC.md) → [`docs/DESIGN.md`](docs/DESIGN.md) → code → tests → this README.

---

## 1. Quick start (Docker)

```bash
cp .env.example .env          # then edit SECRET_KEY / POSTGRES_PASSWORD
docker compose up --build
```

| URL | What |
|-----|------|
| http://localhost:3000 | Web app |
| http://localhost:8000/api/docs/ | Swagger UI (OpenAPI schema at `/api/schema/`) |
| http://localhost:8000/api/v1/ | REST API |

The backend container runs migrations and (with `SEED_DEMO=1`) seeds demo data on start.
Postgres is published on host port **5433** by default (`DB_HOST_PORT`) so it doesn't clash
with a locally installed Postgres on 5432.

### Demo credentials (seeded tenant “Acme Retail”)

| Role | Email | Password |
|------|-------|----------|
| Admin | `admin@acme.test` | `Demo@12345` |
| Manager | `manager@acme.test` | `Demo@12345` |
| Staff | `staff@acme.test` | `Demo@12345` |
| Admin of a *second* tenant (“Globex Corp”, for isolation checks) | `admin@globex.test` | `Demo@12345` |

## 2. Local development (without Docker)

Backend (Python 3.10+):

```bash
cd backend
python -m venv .venv && .venv/Scripts/activate      # Windows; use .venv/bin/activate on macOS/Linux
pip install -r requirements-dev.txt
cp .env.example .env                                # point DATABASE_URL at your Postgres
python manage.py migrate
python manage.py seed_demo                          # --reset to recreate
python manage.py runserver
```

Frontend (Node 20+):

```bash
cd frontend
cp .env.example .env.local                          # NEXT_PUBLIC_API_URL=http://localhost:8000
npm install
npm run dev
```

Quality gates:

```bash
cd backend && pytest && ruff check . && ruff format --check .
cd frontend && npm run lint && npm run build
```

Tests use SQLite via `config/settings_test.py` for speed; run them against Postgres with
`DATABASE_URL=postgres://stock:<password>@localhost:5433/stock pytest` (e.g. against the
compose `db` service). The concurrency test only runs on Postgres.

---

## 3. Architecture

```
Next.js (client components) ──fetch + Bearer JWT──▶ Django/DRF /api/v1 ──▶ PostgreSQL
        │  lib/api.ts: token storage, single-flight refresh on 401, error parsing
        │  lib/auth.tsx: current user + role helpers → role-aware navigation & buttons
```

Backend apps:

| App | Responsibility |
|-----|----------------|
| `core` | Tenant plumbing: `TenantModel` + `for_company()` queryset, `TenantScopedMixin` for viewsets, `TenantPrimaryKeyRelatedField`, role permission classes, error envelope, pagination |
| `accounts` | `Company` (tenant), custom `User` (email login, `company`, `role`), `Invitation`, signup/login/refresh/invite endpoints, user management |
| `inventory` | `Category`, `Product`, `Warehouse`, `Supplier`, `StockMovement` (ledger), `StockLevel`; **`services.record_movement()` is the only code that changes stock** |
| `audit` | Append-only `AuditLog` + `record()` helper, admin-only list endpoint |
| `reports` | Dashboard, stock summary per warehouse, low stock, movement history, valuation |

### 3.1 Multi-tenancy & isolation

Shared database, shared schema, `company_id` on every tenant row. Chosen over
schema-per-tenant because it is simple to operate and migrate, and isolation can be enforced
in one small, well-tested layer. Isolation is layered (defence in depth):

1. **Queryset** — every tenant viewset inherits `TenantScopedMixin`, whose `get_queryset()`
   always applies `.for_company(request.user.company)`. Another tenant's id therefore
   produces **404**, not 403, so existence isn't leaked.
2. **Writes** — `company` is never a serializer field; it is injected from the authenticated
   user in `perform_create`.
3. **Relations in request bodies** — `TenantPrimaryKeyRelatedField` limits product /
   warehouse / category / supplier choices to the caller's tenant, so you cannot attach a
   foreign tenant's object (rejected as "does not exist").
4. **Permissions** — `IsTenantMember.has_object_permission` re-checks
   `obj.company_id == user.company_id`.
5. **Service** — `record_movement()` asserts every referenced object belongs to the
   movement's company before touching stock.
6. **Reports** — every aggregate starts from `Model.objects.for_company(...)`.

Users belong to exactly one company (email is globally unique). Role and active flag are
read from the DB on every request, so role changes / deactivation take effect immediately
(deactivated users also cannot refresh tokens).

### 3.2 Roles

| | Admin | Manager | Staff |
|---|---|---|---|
| Read products, warehouses, suppliers, stock, movements | ✅ | ✅ | ✅ |
| Create/edit products, categories, warehouses, suppliers | ✅ | ✅ | ❌ |
| Record `PURCHASE_IN`, `SALE_OUT`, `RETURN` | ✅ | ✅ | ✅ |
| Record `TRANSFER`, `ADJUSTMENT` | ✅ | ✅ | ❌ |
| Reports | ✅ | ✅ | ❌ (dashboard only) |
| Users, invites, company settings, audit log | ✅ | ❌ | ❌ |

Staff "record stock in/out only" was interpreted as purchases, sales and returns; transfers
and adjustments are corrections/re-allocations, so they need Manager+.

### 3.3 Stock ledger & `StockLevel` (the required design choice)

`StockMovement` is **insert-only** (no update/delete routes; the model's `save()` on an
existing row and `delete()` raise). Quantity is always positive; direction comes from
`from_warehouse` (stock leaves) / `to_warehouse` (stock arrives):

| Type | from | to | cost |
|------|------|----|------|
| `PURCHASE_IN` | – | ✔ | required (optional supplier) |
| `SALE_OUT` | ✔ | – | snapshot of current avg cost |
| `TRANSFER` | ✔ | ✔ (≠ from) | source avg cost carried to destination |
| `ADJUSTMENT` | exactly one | | decrease at avg cost / increase at given or avg cost |
| `RETURN` | – | ✔ | given or current avg cost |

**I chose a denormalised `StockLevel(product, warehouse, quantity, avg_cost)` table updated
in the same transaction as the movement**, rather than computing stock from the ledger on
every read:

- Reads (lists, dashboard, reports, low-stock) are O(1) per product/warehouse instead of
  aggregating the whole history.
- The negative-stock check needs a row to lock anyway: `SELECT … FOR UPDATE` on the
  `StockLevel` rows serialises concurrent movements on the same product/warehouse.
- Weighted average cost is path-dependent; maintaining it incrementally avoids replaying the
  ledger on every valuation.
- Drift risk is controlled: only `record_movement()` writes `StockLevel`, always inside the
  movement's transaction, and the ledger remains the source of truth —
  `python manage.py rebuild_stock_levels` recomputes levels from it (a test asserts the
  rebuilt result equals the incremental one).

`record_movement()` in one `transaction.atomic()`:
validate type rules + tenant ownership → lock company row (policy can't change mid-flight)
→ `get_or_create` + `select_for_update` the affected levels **in warehouse-id order**
(deadlock avoidance) → negative-stock check (unless the tenant allows it) → debit source /
credit destination with new weighted average → insert ledger row → insert audit row.
Any exception rolls back everything, which is what makes transfers atomic.

**Weighted average cost**: on receipt, `new_avg = (max(q,0)·avg + in_qty·in_cost) / (max(q,0) + in_qty)`;
outbound movements leave at the current average (unchanged). A negative on-hand balance
carries no cost basis. **Valuation** = Σ `quantity × avg_cost`.

**Low stock**: product total across all warehouses ≤ `reorder_level`.

### 3.4 API

- Versioned under `/api/v1/`; Swagger at `/api/docs/`, organised into numbered groups that
  follow the workflow (1. Authentication → … → 10. Audit log), each operation with a one-line
  summary and an **Access** note (see `core/openapi.py`). Log in via `1. Authentication`,
  then click **Authorize** and paste the `access` token.
- List endpoints: page-number pagination (`?page=`, `?page_size=` ≤ 200), `django-filter`
  filters, `?search=` and `?ordering=`.
- Consistent error envelope:
  `{"error": {"code": "validation_error", "message": "sku: This sku is already in use.", "details": {...}}}`
  — 400 validation / business rule (`insufficient_stock`), 401, 403, 404, 405, 409
  (deleting something referenced by the ledger), 429.
- Auth endpoints (`signup`, `login`, `refresh`, `accept-invite`) are throttled
  (`AUTH_THROTTLE_RATE`, default 10/min per IP).

Main endpoints:

```
POST   /api/v1/auth/signup/ | login/ | refresh/ | accept-invite/      GET /api/v1/auth/me/
GET    PATCH /api/v1/company/                                          (PATCH: admin)
GET    PATCH /api/v1/users/{id}/          GET POST DELETE /api/v1/invitations/   (admin)
CRUD   /api/v1/categories/ products/ warehouses/ suppliers/            (write: manager+)
GET    /api/v1/warehouses/{id}/stock/     GET /api/v1/stock-levels/
GET    POST /api/v1/movements/            (no PUT/PATCH/DELETE — immutable ledger)
GET    /api/v1/reports/dashboard/ | stock-summary/ | low-stock/ | movements/ | valuation/
GET    /api/v1/audit-logs/                (admin)
```

Example — record a transfer:

```bash
curl -X POST http://localhost:8000/api/v1/movements/ \
  -H "Authorization: Bearer $ACCESS" -H "Content-Type: application/json" \
  -d '{"movement_type":"TRANSFER","product":1,"from_warehouse":1,"to_warehouse":2,"quantity":"5","reference":"TR-42"}'
```

### 3.5 Frontend

- `lib/api.ts` wraps `fetch`: adds the bearer token, on a 401 performs **one shared
  (single-flight) refresh** for all concurrent requests, retries the original request, and
  logs out if refresh fails — token refresh is transparent to pages.
- `lib/auth.tsx` holds the current user; navigation items and action buttons are hidden or
  disabled based on role (the backend still enforces every rule).
- Each data view has loading, empty and error states; layouts collapse for tablet widths.
- Pages: Login, Signup, Accept invite, Dashboard, Products, Warehouses (+ per-warehouse stock),
  Movements (type-aware form + history), Suppliers, Users (admin), Reports, Settings & audit log (admin).

---

## 4. Tests

`backend/tests/` (pytest, 45 tests; 43 run on SQLite, all 45 on Postgres):

| Area | Examples |
|------|----------|
| Tenant isolation | list endpoints only show own data; cross-tenant detail/update/delete → 404; foreign product/warehouse/category ids rejected in bodies; reports scoped; SKU unique per tenant only |
| Transfer atomicity | failure injected after the source is debited → both levels unchanged, no ledger row |
| Negative stock | rejected by default (400 `insufficient_stock`), allowed after tenant toggles the setting |
| Roles | staff can't write catalog / transfer / adjust / see reports; manager can't manage users or settings; admin can't demote self |
| Stock logic | weighted average maths, sale/transfer cost snapshots, valuation, low-stock, rebuild == incremental, immutability |
| Auth | signup → login → refresh; deactivated user locked out; invite accept is single-use; login throttled (429) |
| API behaviour | product search on a warehouse's stock view filters products (regression test for a 404 bug) |
| Concurrency (Postgres only) | 8 threads sell the last unit simultaneously → exactly one succeeds, stock ends at 0 (proves `SELECT … FOR UPDATE` locking); 8 simultaneous *first* receipts into an empty product/warehouse all succeed and create exactly one `StockLevel` |

---

## 5. Trade-offs, what I skipped, and what I'd do with more time

**Deliberate trade-offs**

| Decision | Why | Cost / mitigation |
|---|---|---|
| Shared schema + `company_id` | Fast to build, one migration path, easy cross-tenant admin | Isolation is application-enforced → mitigated by the layered approach + tests. Postgres Row-Level Security would add a DB-level backstop. |
| Denormalised `StockLevel` | O(1) reads, natural lock target, incremental WAC | Possible drift → single write path + `rebuild_stock_levels`. |
| WAC per product **per warehouse** | Transfers carry the source cost, valuation is exact per location | Company-wide average differs slightly from a "global pool" model. |
| JWT in `localStorage` | Simplest for a decoupled SPA in the time box | XSS-exposed. Production: httpOnly secure refresh cookie + in-memory access token. |
| Email = global unique, 1 user ↔ 1 company | Simpler auth & token claims | Same person can't belong to two companies. |
| Invite link logged + returned to admin | Spec allows it; no SMTP setup needed | Admin copies the link from the UI. |
| Locmem cache for throttling | No Redis dependency | Per-process counters; use Redis in production. |
| Staff can't transfer/adjust | Interpretation of "stock in/out only" | Easy to change in `services.MANAGER_ONLY_TYPES`. |
| SQLite for default test runs | Fast feedback | `select_for_update` is a no-op there; the 2 concurrency tests are skipped. The full suite (45 tests) also passes on Postgres via `DATABASE_URL`. |

**Skipped (bonus items)**: CSV import/export, real-time low-stock notifications
(Channels/SSE), barcode scanning, subscription tiers, Celery nightly valuation snapshots.
The core (isolation + stock correctness) was prioritised as the intent asks.

**With more time**

- Postgres Row-Level Security policies keyed on a per-request `app.company_id` setting.
- httpOnly cookie refresh tokens + token blacklist on logout / deactivation.
- CI (GitHub Actions) running the suite against a Postgres service container.
- Valuation snapshots (Celery beat) for historical "value as of date" reports.
- CSV import/export, barcode scan input, SSE low-stock alerts.
- E2E tests (Playwright) for the main flows; GitHub Actions running pytest, ruff, ESLint and build.
- Units of measure conversions, product variants, lot/expiry tracking.

---

## 6. Project layout

```
backend/
  config/            settings (env-driven), urls, settings_test
  core/              tenancy base classes, permissions, errors, pagination
  accounts/          company, user, invitation, auth views
  inventory/         models, services.py (stock engine), views, filters, management commands
  audit/             audit log
  reports/           report endpoints
  tests/             pytest suite
frontend/
  src/lib/           api client (refresh), auth context, types, formatting
  src/components/    app shell, UI primitives, states
  src/app/           routes (login, signup, accept-invite, dashboard, products, ...)
docs/                SPEC.md, DESIGN.md
docker-compose.yml   db + backend + frontend
```
