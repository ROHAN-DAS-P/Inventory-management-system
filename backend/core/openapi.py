"""OpenAPI / Swagger organisation.

Swagger UI groups operations by tag. Without this module every endpoint lands in one
"v1" group (the shared /api/v1/ prefix), in alphabetical order. Here we:

* put endpoints into numbered groups that follow the natural workflow
  (authenticate -> set up company -> catalogue -> stock -> reports -> audit),
* sort operations inside a group in a logical order (list, create, get, update, delete),
* generate a one-line summary for every operation and append who may call it.
"""

import inspect
import re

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
    """Map an API path to its group key, e.g. /api/v1/products/{id}/ -> "products".

    Purpose: Decide which Swagger group (and summary) an endpoint belongs to.

    Why: Most areas are identified by their first path segment, but auth/ and reports/ hold several
    distinct endpoints, so they use two segments ("auth/login").

    How: Strips the /api/v1/ prefix, splits on "/" and keeps one or two segments.
    """
    parts = [p for p in path.removeprefix(API_PREFIX).split("/") if p]
    if parts and parts[0] in ("auth", "reports") and len(parts) > 1:
        return "/".join(parts[:2])
    return parts[0] if parts else ""


def operation_sorter(endpoint):
    """SORT_OPERATIONS key: workflow group, then resource, then list -> detail, then method.

    Purpose: Tells drf-spectacular in which order to list operations in Swagger.

    Why: The default alphabetical order hides the workflow (log in, set up, record stock).

    How: Returns a tuple that Python sorts element by element: group number, position in the group,
    path depth ({id} count), path length, then GET/POST/PUT/PATCH/DELETE.
    """
    path, _regex, method, _callback = endpoint
    group, idx = _POSITION.get(_path_key(path), (len(GROUPS), 0))
    depth = path.count("{")  # collection before /{id}/ before /{id}/stock/
    return (group, idx, depth, len(path), METHOD_ORDER.get(method, 9), path)


class WorkflowAutoSchema(AutoSchema):
    """AutoSchema with workflow tags, generated summaries and an access note.

    Purpose: The project's OpenAPI generator (DEFAULT_SCHEMA_CLASS in settings.py).

    Why: Readable, ordered API documentation without decorating every view by hand.

    How: Overrides drf-spectacular's get_tags, get_summary and get_description hooks.
    """

    def _key(self):
        """Group key of the operation being documented (see _path_key)."""
        return _path_key(self.path)

    def get_tags(self):
        """Return the numbered group (tag) for this operation, e.g. "5. Products"."""
        return [_TAG_FOR.get(self._key(), "Other")]

    def get_summary(self):
        """Return the one-line summary shown next to the operation in Swagger.

        Purpose / Why: Hand-written summaries (SUMMARIES) for special endpoints, a generated one
        ("List products", "Delete a warehouse") for plain CRUD.

        How: Looks up (method, key) in SUMMARIES, else falls back to _generic_summary().
        """
        key = self._key()
        if key == "warehouses" and self.path.rstrip("/").endswith("/stock"):
            key = "warehouses/stock"
        if (self.method, key) in SUMMARIES:
            return SUMMARIES[(self.method, key)]
        return self._generic_summary()

    def get_description(self):
        """Return the operation's description: the view's docstring plus who may call it.

        Purpose: Fill the description shown when an operation is expanded in Swagger.

        Why: Only API-facing text belongs there: docstrings inherited from internal base classes,
        and the developer notes (Purpose/Why/How), are left out.

        How: Uses the docstring of the action method if the view defines one itself, else the view
        class's own docstring, trimmed by api_text(); then appends an "Access:" line looked up from
        the view's permission classes.
        """
        # Only docstrings written on the view itself (or its action), never ones inherited
        # from internal base classes such as TenantScopedMixin.
        action = getattr(self.view, getattr(self.view, "action", None) or "", None)
        own = self.view.__class__.__dict__.get("__doc__")
        action_doc = (
            action.__doc__
            if action is not None and action.__qualname__.startswith(self.view.__class__.__name__)
            else None
        )
        desc = api_text(action_doc) or api_text(own)
        perms = [p.__name__ for p in getattr(self.view, "permission_classes", [])]
        access = next((ACCESS[p] for p in perms if p in ACCESS), None)
        if access:
            desc = f"{desc}\n\n**Access:** {access}".strip()
        return desc

    def _generic_summary(self):
        """Build a summary such as "List products" from the HTTP method and model name.

        How: Uses the model's verbose_name(_plural) and whether the path has an {id}.
        """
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


# Docstrings in this project end with "Purpose: / Why: / How:" notes for developers.
# Only the text before the first "Purpose:" line belongs in the public API docs.
_DEV_NOTES = re.compile(r"^Purpose:", re.MULTILINE)


def api_text(doc):
    """Return the part of a docstring meant for API users (before the first "Purpose:").

    Purpose: Keep developer notes in docstrings out of the public Swagger page.

    Why: Docstrings here explain purpose/why/how for people reading the code; API users only need
    the short description at the top (often there is none).

    How: cleandoc() removes indentation, then the regex splits at a line starting with "Purpose:"
    and the first part is returned.
    """
    return _DEV_NOTES.split(inspect.cleandoc(doc), maxsplit=1)[0].strip() if doc else ""


def strip_developer_notes(result, generator, request, public):
    """Postprocessing hook: remove developer notes from schema component descriptions.

    Purpose: drf-spectacular copies serializer and property docstrings into the schema; this trims
    them the same way api_text() trims operation descriptions.

    Why: So adding Purpose/Why/How docstrings never changes the published API docs.

    How: Walks result["components"] recursively; any description containing a "Purpose:" line is cut
    there, and dropped if nothing is left.
    """

    def walk(node):
        """Visit every dict and list in the schema and trim description fields."""
        if isinstance(node, dict):
            desc = node.get("description")
            if isinstance(desc, str) and _DEV_NOTES.search(desc):
                trimmed = api_text(desc)
                if trimmed:
                    node["description"] = trimmed
                else:
                    del node["description"]
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(result.get("components", {}))
    return result


def add_tag_descriptions(result, generator, request, public):
    """Postprocessing hook: ordered tag list with descriptions (Swagger keeps this order).

    Purpose: Show the numbered groups in workflow order, each with a short explanation.

    How: Replaces the schema's "tags" list with TAGS, built from GROUPS above.
    """
    result["tags"] = TAGS
    return result
