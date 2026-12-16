# Multi-Tenant Stock Management System

| Stack                                             | Deliverables      |
| ------------------------------------------------- | ----------------- |
| **Backend:** Django + Django REST Framework       | Git repo + README |
| **Frontend:** Next.js (preferred) or React (Vite) |                   |
| **Database:** PostgreSQL                          |                   |

## Objective

Build a working multi-tenant stock (inventory) management system. Multiple companies sign up independently, each with their own users, warehouses, products, and stock. Data must be strictly isolated per company.

This is a time-boxed task. We are evaluating architecture decisions, code quality, and how you scope under pressure, not pixel-perfect UI.

## 01. Multi-Tenancy and Auth

- Company (tenant) signup creates the company and the first admin user.
- JWT auth (SimpleJWT or equivalent) with refresh tokens.
- Roles per company, as defined below:

| Role        | Permissions                                                |
| ----------- | ---------------------------------------------------------- |
| **Admin**   | Full access, manage users, settings                        |
| **Manager** | Manage products, warehouses, stock movements, view reports |
| **Staff**   | Record stock in/out only, read products                    |

- Admin can invite users by email via an invite token flow. Sending a real email is optional; logging the link is fine.
- All API queries must be tenant-scoped. A user from Company A must never see or modify Company B data. Enforce at queryset and permission level, not just in views.

## 02. Core Domain

### Products

SKU (unique per tenant), name, category, unit of measure, cost price, selling price, reorder level, barcode (optional), active flag. Categories can be flat.

### Warehouses / Locations

Multiple warehouses per tenant; stock levels tracked per product per warehouse.

### Stock Movements

Immutable ledger: never edit stock quantity directly.

- Movement types: `PURCHASE_IN`, `SALE_OUT`, `TRANSFER`, `ADJUSTMENT`, `RETURN`.
- Each movement has product, from/to warehouse (as applicable), quantity, unit cost, reference number, note, `created_by`, and timestamp.
- Transfers must be atomic: deduct from source, add to destination, or fail entirely.
- Reject movements that would take stock negative (configurable per tenant: allow or disallow negative stock).

### Suppliers

Basic CRUD, linked to `PURCHASE_IN` movements.

## 03. Business Logic

- Current stock per product per warehouse is computed from the ledger, or maintained via a denormalised `StockLevel` table updated inside the same transaction. This is your choice, to be justified in the README.
- Low-stock detection: product total across warehouses is less than or equal to the reorder level.
- Stock valuation using weighted average cost.
- Audit log: who did what and when, at minimum for movements and user/role changes.

## 04. API Requirements

- RESTful, versioned endpoints under `/api/v1/`.
- Pagination, filtering, search, and ordering on list endpoints (`django-filter`).
- OpenAPI schema (`drf-spectacular`) served at `/api/docs/`.
- Proper HTTP status codes and a consistent error format.
- Rate limiting on auth endpoints.
- Report endpoints:
  - Stock summary per warehouse
  - Low-stock products
  - Movement history with date range and type filters
  - Inventory valuation

## 05. Frontend

### Required Pages

| #   | Page            | Scope                                                            |
| --- | --------------- | ---------------------------------------------------------------- |
| 1   | Signup / Login  | Company signup and user login                                    |
| 2   | Dashboard       | Total SKUs, total stock value, low-stock count, recent movements |
| 3   | Products        | List with search, filter, pagination; create/edit                |
| 4   | Warehouses      | List, create/edit, per-warehouse stock view                      |
| 5   | Stock movements | Type-aware record form, history table                            |
| 6   | Users           | Invite, change role, deactivate (Admin only)                     |
| 7   | Reports         | At least low-stock and valuation                                 |

### Requirements

- Role-based UI: hide or disable what the user can't do; the backend still enforces.
- Transparent token refresh.
- Loading, empty, and error states.
- Responsive enough for a tablet.

## 06. Engineering Standards

- Environment config via `.env` (never commit secrets).
- `docker-compose` that brings up Postgres, backend, and frontend.
- Clean, committed migrations.
- A seed command that creates a demo tenant with sample data.
- Minimum tests:
  - Tenant isolation (cross-tenant access returns 404/403)
  - Transfer atomicity
  - Negative stock rejection
  - Role permission checks
- Linting (`ruff`/`black` for Python, ESLint for JS).
- Meaningful commit history; we will read it.

## 07. Bonus

Only if the core is done.

- CSV import/export for products and stock levels.
- Real-time low-stock notifications (Channels/SSE).
- Barcode scanning input on the movement form.
- Subscription tiers (Free: 1 warehouse and 50 SKUs; Pro: unlimited) with plan enforcement.
- Celery background job for a nightly valuation snapshot.

## 08. Technical Walkthrough and Ownership

> **IMPORTANT:** You must fully understand and be able to explain everything you submit.

You are free to use AI tools while building. However, in the follow-up interview you will be asked to walk through the project end to end, including:

- What the project does and how it works
- The overall architecture and why you chose this structure
- How each endpoint and API works and how it is called
- How the frontend communicates with the backend
- The data model, auth flow, and tenant isolation approach
- The trade-offs you made

Submissions that the candidate cannot explain will not move forward.

## 09. Submission

- Public or private Git repo (grant access if private).
- README covering setup, architecture decisions, what you would do differently with more time, and what you skipped and why.
- Demo credentials for a seeded tenant.

## 10. Evaluation Criteria

| Criterion                              | Weight   |
| -------------------------------------- | -------- |
| Tenant isolation and security          | 25%      |
| Data model and stock logic correctness | 25%      |
| API design and code quality            | 20%      |
| Frontend usability and completeness    | 15%      |
| Tests, tooling, README                 | 15%      |
| **Total**                              | **100%** |

---

_Prioritise a correct, secure core over feature count. Clearly document trade-offs._
