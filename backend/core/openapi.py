"""OpenAPI / Swagger organisation.

Swagger UI groups operations by tag. Without this module every endpoint lands in one
"v1" group (the shared /api/v1/ prefix), in alphabetical order. Here we:

* put endpoints into numbered groups that follow the natural workflow
  (authenticate -> set up company -> catalogue -> stock -> reports -> audit),
* sort operations inside a group in a logical order (list, create, get, update, delete),
* generate a one-line summary for every operation and append who may call it.
"""

import inspect

from drf_spectacular.openapi import AutoSchema

API_PREFIX = "/api/v1/"

# (tag, description, path keys in display order). A path key is the first path segment
# after /api/v1/, or the first two for the multi-endpoint "auth" and "reports" areas.
GROUPS = [
    (
        "1. Authentication",
        "Start here. Sign up a company or log in to get a JWT pair, then click "
        "**Authorize** (top right) and paste the `access` token.",
        ["auth/signup", "auth/login", "auth/refresh", "auth/me", "auth/accept-invite"],
    ),
    (
        "2. Company settings",
        "The caller's own company (tenant), including the negative-stock policy.",
        ["company"],
    ),
    (
        "3. Users & invitations",
        "Admin only. Invite teammates, change roles, deactivate users.",
        ["invitations", "users"],
    ),
    ("4. Categories", "Flat product categories.", ["categories"]),
    (
        "5. Products",
        "Product catalogue. SKU is unique per company. List responses include "
        "`total_quantity` across warehouses and `is_low_stock`.",
        ["products"],
    ),
    (
        "6. Warehouses & stock levels",
        "Locations and the current quantity / weighted average cost per product per "
        "warehouse (read-only: stock only changes through movements).",
        ["warehouses", "stock-levels"],
    ),
    ("7. Suppliers", "Suppliers, referenced by PURCHASE_IN movements.", ["suppliers"]),
    (
        "8. Stock movements",
        "Immutable ledger: list, get and create only. Every stock change is a movement.",
        ["movements"],
    ),
    (
        "9. Reports",
        "Aggregates computed in the database. Manager/Admin, except the dashboard.",
        [
            "reports/dashboard",
            "reports/low-stock",
            "reports/valuation",
            "reports/stock-summary",
            "reports/movements",
        ],
    ),
    ("10. Audit log", "Admin only. Append-only record of who did what and when.", ["audit-logs"]),
]

TAGS = [{"name": name, "description": desc} for name, desc, _ in GROUPS]
_POSITION = {key: (g, k) for g, (_, _, keys) in enumerate(GROUPS) for k, key in enumerate(keys)}
_TAG_FOR = {key: GROUPS[g][0] for key, (g, _) in _POSITION.items()}

SUMMARIES = {
    ("POST", "auth/signup"): "Sign up a new company (creates company + first admin)",
    ("POST", "auth/login"): "Log in with email and password (returns access + refresh)",
    ("POST", "auth/refresh"): "Exchange a refresh token for a new token pair",
    ("GET", "auth/me"): "Get the logged-in user and their company",
    ("POST", "auth/accept-invite"): "Accept an invitation and create the account",
    ("GET", "company"): "Get my company",
    ("PATCH", "company"): "Update my company (name, allow_negative_stock)",
    ("POST", "invitations"): "Invite a user by email (returns the accept link)",
    ("DELETE", "invitations"): "Revoke a pending invitation",
    ("PATCH", "users"): "Change a user's role or activate/deactivate them",
    ("GET", "warehouses/stock"): "List stock held in one warehouse",
    ("POST", "movements"): "Record a stock movement (purchase, sale, transfer, ...)",
    ("GET", "reports/dashboard"): "Dashboard totals and recent movements",
    ("GET", "reports/low-stock"): "Products at or below their reorder level",
    ("GET", "reports/valuation"): "Inventory valuation at weighted average cost",
    ("GET", "reports/stock-summary"): "Stock quantity and value per warehouse",
    ("GET", "reports/movements"): "Movement history with date range / type filters",
}

ACCESS = {
    "AllowAny": "Public (no token). Rate limited.",
    "IsTenantMember": "Any member of the company.",
    "ReadAnyWriteManager": "Read: any member. Write: Manager or Admin.",
    "ReadAnyWriteAdmin": "Read: any member. Write: Admin.",
    "IsManagerOrAbove": "Manager or Admin.",
    "IsAdmin": "Admin only.",
}

METHOD_ORDER = {"GET": 0, "POST": 1, "PUT": 2, "PATCH": 3, "DELETE": 4}


def _path_key(path: str) -> str:
    parts = [p for p in path.removeprefix(API_PREFIX).split("/") if p]
    if parts and parts[0] in ("auth", "reports") and len(parts) > 1:
        return "/".join(parts[:2])
    return parts[0] if parts else ""


def operation_sorter(endpoint):
    """SORT_OPERATIONS key: workflow group, then resource, then list -> detail, then method."""
    path, _regex, method, _callback = endpoint
    group, idx = _POSITION.get(_path_key(path), (len(GROUPS), 0))
    depth = path.count("{")  # collection before /{id}/ before /{id}/stock/
    return (group, idx, depth, len(path), METHOD_ORDER.get(method, 9), path)


class WorkflowAutoSchema(AutoSchema):
    """AutoSchema with workflow tags, generated summaries and an access note."""

    def _key(self):
        return _path_key(self.path)

    def get_tags(self):
        return [_TAG_FOR.get(self._key(), "Other")]

    def get_summary(self):
        key = self._key()
        if key == "warehouses" and self.path.rstrip("/").endswith("/stock"):
            key = "warehouses/stock"
        if (self.method, key) in SUMMARIES:
            return SUMMARIES[(self.method, key)]
        return self._generic_summary()

    def get_description(self):
        # Only docstrings written on the view itself (or its action), never ones inherited
        # from internal base classes such as TenantScopedMixin.
        action = getattr(self.view, getattr(self.view, "action", None) or "", None)
        own = self.view.__class__.__dict__.get("__doc__")
        doc = (
            (
                action.__doc__
                if action is not None
                and action.__qualname__.startswith(self.view.__class__.__name__)
                else None
            )
            or own
            or ""
        )
        desc = inspect.cleandoc(doc) if doc else ""
        perms = [p.__name__ for p in getattr(self.view, "permission_classes", [])]
        access = next((ACCESS[p] for p in perms if p in ACCESS), None)
        if access:
            desc = f"{desc}\n\n**Access:** {access}".strip()
        return desc

    def _generic_summary(self):
        model = getattr(getattr(self.view, "queryset", None), "model", None)
        one = str(model._meta.verbose_name) if model else "item"
        many = str(model._meta.verbose_name_plural) if model else "items"
        detail = "{" in self.path
        return {
            ("GET", False): f"List {many}",
            ("GET", True): f"Get one {one}",
            ("POST", False): f"Create a {one}",
            ("PUT", True): f"Replace a {one} (all fields)",
            ("PATCH", True): f"Update a {one} (some fields)",
            ("DELETE", True): f"Delete a {one}",
        }.get((self.method, detail), f"{self.method} {self.path}")


def add_tag_descriptions(result, generator, request, public):
    """Postprocessing hook: ordered tag list with descriptions (Swagger keeps this order)."""
    result["tags"] = TAGS
    return result
