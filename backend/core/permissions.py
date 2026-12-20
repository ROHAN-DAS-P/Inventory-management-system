"""Tenant + role permission classes.

Role hierarchy: ADMIN > MANAGER > STAFF. ``min_role`` checks are therefore ordered.

DRF runs ``has_permission`` before the view (is this user allowed to call this
endpoint at all?) and ``has_object_permission`` when a single object is loaded
(may this user touch *this* object?). Views pick one of these classes in
``permission_classes``; IsTenantMember is the project-wide default.
"""

from rest_framework.permissions import SAFE_METHODS, BasePermission

# Numeric rank so "at least MANAGER" becomes a simple >= comparison.
ROLE_RANK = {"STAFF": 1, "MANAGER": 2, "ADMIN": 3}


# True if the user's role is the given role or higher. Unknown/missing role ranks 0.
def has_min_role(user, role: str) -> bool:
    return ROLE_RANK.get(getattr(user, "role", None), 0) >= ROLE_RANK[role]


class IsTenantMember(BasePermission):
    """Authenticated, active user attached to a company. Object must belong to that company."""

    message = "You must be an active member of a company."

    def has_permission(self, request, view):
        user = request.user
        return bool(
            user and user.is_authenticated and user.is_active and user.company_id is not None
        )

    # Second line of defence after queryset scoping: the object must be in my company.
    def has_object_permission(self, request, view, obj):
        company_id = getattr(obj, "company_id", None)
        # The Company object itself has no company_id; compare its own pk instead.
        if company_id is None and obj.__class__.__name__ == "Company":
            company_id = obj.pk
        return company_id == request.user.company_id


# Base for "tenant member AND at least <role>" checks; subclasses only set role.
class _MinRole(IsTenantMember):
    role = "ADMIN"

    def has_permission(self, request, view):
        return super().has_permission(request, view) and has_min_role(request.user, self.role)


class IsAdmin(_MinRole):
    role = "ADMIN"
    message = "Admin role required."


class IsManagerOrAbove(_MinRole):
    role = "MANAGER"
    message = "Manager or Admin role required."


# Used by catalogue endpoints. SAFE_METHODS = GET, HEAD, OPTIONS (read-only).
class ReadAnyWriteManager(IsTenantMember):
    """All members can read; only Manager+ can create/update/delete."""

    message = "Manager or Admin role required to modify this resource."

    def has_permission(self, request, view):
        if not super().has_permission(request, view):
            return False
        if request.method in SAFE_METHODS:
            return True
        return has_min_role(request.user, "MANAGER")


# All members can read; only Admin can modify (used for company settings).
class ReadAnyWriteAdmin(IsTenantMember):
    message = "Admin role required to modify this resource."

    def has_permission(self, request, view):
        if not super().has_permission(request, view):
            return False
        if request.method in SAFE_METHODS:
            return True
        return has_min_role(request.user, "ADMIN")
