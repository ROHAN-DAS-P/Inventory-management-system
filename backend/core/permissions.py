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


def has_min_role(user, role: str) -> bool:
    """Return True if the user's role is `role` or higher.

    Purpose: Shared helper for every role check (permission classes and the movement view).

    Why: Roles are ordered (ADMIN > MANAGER > STAFF), so "at least MANAGER" should be one comparison
    rather than a list of allowed roles repeated everywhere.

    How: Looks both roles up in ROLE_RANK and compares the numbers; a missing or unknown role ranks
    0, so it never passes.
    """
    return ROLE_RANK.get(getattr(user, "role", None), 0) >= ROLE_RANK[role]


class IsTenantMember(BasePermission):
    """Authenticated, active user attached to a company. Object must belong to that company.

    Purpose: The project-wide default permission (REST_FRAMEWORK in settings.py), and the base of
    all other permission classes here.

    Why: Secure by default: an endpoint that forgets to set permissions still requires a logged-in,
    active company member.

    How: has_permission() checks the user; has_object_permission() checks the object.
    """

    message = "You must be an active member of a company."

    def has_permission(self, request, view):
        """Allow the request only for an authenticated, active user who has a company.

        Purpose: Runs before the view, for every request.

        Why: Deactivated users and company-less accounts (e.g. a platform superuser) must not use
        the API even with a valid token.

        How: Checks is_authenticated, is_active and company_id on request.user.
        """
        user = request.user
        return bool(
            user and user.is_authenticated and user.is_active and user.company_id is not None
        )

    def has_object_permission(self, request, view, obj):
        """Allow access to `obj` only if it belongs to the user's company.

        Purpose: Second line of defence after queryset scoping, run when one object is loaded.

        Why: If a view ever loaded an object without the scoped queryset, this still blocks it.

        How: Compares obj.company_id with the user's company_id. The Company object itself has no
        company_id, so its own pk is compared instead.
        """
        company_id = getattr(obj, "company_id", None)
        # The Company object itself has no company_id; compare its own pk instead.
        if company_id is None and obj.__class__.__name__ == "Company":
            company_id = obj.pk
        return company_id == request.user.company_id


class _MinRole(IsTenantMember):
    """Purpose: Base class for "tenant member AND at least <role>" permissions.

    Why: IsAdmin and IsManagerOrAbove differ only in the role, so the logic lives here once.

    How: Subclasses set `role`; has_permission() adds has_min_role() to the member check.
    """

    role = "ADMIN"

    def has_permission(self, request, view):
        """Allow only tenant members whose role is at least self.role."""
        return super().has_permission(request, view) and has_min_role(request.user, self.role)


class IsAdmin(_MinRole):
    """Purpose: Only Admins may call the endpoint (users, invitations, audit log).

    Why/How: _MinRole with role = "ADMIN"; `message` is the 403 text the client sees.
    """

    role = "ADMIN"
    message = "Admin role required."


class IsManagerOrAbove(_MinRole):
    """Purpose: Managers and Admins may call the endpoint (reports).

    Why/How: _MinRole with role = "MANAGER"; `message` is the 403 text the client sees.
    """

    role = "MANAGER"
    message = "Manager or Admin role required."


class ReadAnyWriteManager(IsTenantMember):
    """All members can read; only Manager+ can create/update/delete.

    Purpose: Permission for the catalogue: categories, products, warehouses, suppliers.

    Why: Staff need to look things up to record stock movements, but changing the catalogue is a
    management task.

    How: SAFE_METHODS (GET, HEAD, OPTIONS) pass for any member; other methods need MANAGER.
    """

    message = "Manager or Admin role required to modify this resource."

    def has_permission(self, request, view):
        """Allow reads for any member and writes for Manager or Admin."""
        if not super().has_permission(request, view):
            return False
        if request.method in SAFE_METHODS:
            return True
        return has_min_role(request.user, "MANAGER")


class ReadAnyWriteAdmin(IsTenantMember):
    """Purpose: All members can read, only Admins can modify (company settings).

    Why: Everyone needs the company name and policy, but only Admins may change them.

    How: Same as ReadAnyWriteManager, with ADMIN as the write role.
    """

    message = "Admin role required to modify this resource."

    def has_permission(self, request, view):
        """Allow reads for any member and writes for Admins only."""
        if not super().has_permission(request, view):
            return False
        if request.method in SAFE_METHODS:
            return True
        return has_min_role(request.user, "ADMIN")
