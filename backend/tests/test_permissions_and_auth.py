"""Role permission checks, signup/login/refresh, invites and audit log."""

import pytest
from rest_framework.test import APIClient

from accounts.models import Invitation, Role, User
from audit.models import AuditLog

from .conftest import stock_in

pytestmark = pytest.mark.django_db


# --- role matrix ---------------------------------------------------------------------------


def test_staff_can_read_products_but_not_write(api, tenant_a):
    """Staff may list products but get 403 on creating or editing products and warehouses."""
    client = api(tenant_a["users"][Role.STAFF])
    assert client.get("/api/v1/products/").status_code == 200
    res = client.post("/api/v1/products/", {"sku": "X", "name": "x"}, format="json")
    assert res.status_code == 403
    assert res.data["error"]["code"] == "permission_denied"
    assert (
        client.patch(
            f"/api/v1/products/{tenant_a['product'].pk}/", {"name": "y"}, format="json"
        ).status_code
        == 403
    )
    assert client.post("/api/v1/warehouses/", {"name": "W", "code": "W"}).status_code == 403


def test_staff_can_record_in_and_out(api, tenant_a):
    """Staff may record a purchase and a sale (201)."""
    client = api(tenant_a["users"][Role.STAFF])
    res = client.post(
        "/api/v1/movements/",
        {
            "movement_type": "PURCHASE_IN",
            "product": tenant_a["product"].pk,
            "to_warehouse": tenant_a["wh1"].pk,
            "quantity": "5",
            "unit_cost": "2",
        },
        format="json",
    )
    assert res.status_code == 201
    res = client.post(
        "/api/v1/movements/",
        {
            "movement_type": "SALE_OUT",
            "product": tenant_a["product"].pk,
            "from_warehouse": tenant_a["wh1"].pk,
            "quantity": "2",
        },
        format="json",
    )
    assert res.status_code == 201


@pytest.mark.parametrize(
    "mtype,extra",
    [
        ("TRANSFER", {"from_warehouse": "wh1", "to_warehouse": "wh2"}),
        ("ADJUSTMENT", {"to_warehouse": "wh1"}),
    ],
)
def test_staff_cannot_transfer_or_adjust(api, tenant_a, mtype, extra):
    """Staff get 403 on transfers and adjustments (parametrised over both types)."""
    stock_in(tenant_a, 10)
    payload = {"movement_type": mtype, "product": tenant_a["product"].pk, "quantity": "1"}
    payload |= {k: tenant_a[v].pk for k, v in extra.items()}
    res = api(tenant_a["users"][Role.STAFF]).post("/api/v1/movements/", payload, format="json")
    assert res.status_code == 403


def test_staff_cannot_view_reports(api, tenant_a):
    """Staff get 403 on reports but may see the dashboard."""
    client = api(tenant_a["users"][Role.STAFF])
    assert client.get("/api/v1/reports/valuation/").status_code == 403
    assert client.get("/api/v1/reports/low-stock/").status_code == 403
    assert client.get("/api/v1/reports/dashboard/").status_code == 200


def test_manager_can_manage_catalog_but_not_users(api, tenant_a):
    """Managers may edit the catalogue and see reports, but not users, invites, company settings or
    the
    audit log (403).
    """
    client = api(tenant_a["users"][Role.MANAGER])
    assert client.post("/api/v1/products/", {"sku": "M1", "name": "m"}).status_code == 201
    assert client.get("/api/v1/reports/stock-summary/").status_code == 200
    assert client.get("/api/v1/users/").status_code == 403
    assert (
        client.post("/api/v1/invitations/", {"email": "x@example.com", "role": "STAFF"}).status_code
        == 403
    )
    assert client.patch("/api/v1/company/", {"allow_negative_stock": True}).status_code == 403
    assert client.get("/api/v1/audit-logs/").status_code == 403


def test_admin_changes_role_and_it_is_audited(api, tenant_a):
    """An Admin can promote Staff to Manager, and the audit log records ["STAFF", "MANAGER"]."""
    staff = tenant_a["users"][Role.STAFF]
    res = api(tenant_a["users"][Role.ADMIN]).patch(
        f"/api/v1/users/{staff.pk}/", {"role": "MANAGER"}, format="json"
    )
    assert res.status_code == 200
    staff.refresh_from_db()
    assert staff.role == Role.MANAGER
    log = AuditLog.objects.get(action="user.role_changed")
    assert log.changes["role"] == ["STAFF", "MANAGER"]


def test_admin_cannot_demote_self(api, tenant_a):
    """An Admin cannot demote themselves (400), so a company cannot lose its last Admin."""
    admin = tenant_a["users"][Role.ADMIN]
    res = api(admin).patch(f"/api/v1/users/{admin.pk}/", {"role": "STAFF"}, format="json")
    assert res.status_code == 400


def test_deactivated_user_is_locked_out(tenant_a):
    """Deactivating a user blocks both their current access token and refreshing.

    How: Log in for real, deactivate, then the old access token gets 401 and the refresh token is
    refused.
    """
    staff = tenant_a["users"][Role.STAFF]
    client = APIClient()
    tokens = client.post(
        "/api/v1/auth/login/", {"email": staff.email, "password": "pw-Strong-123"}
    ).data
    staff.is_active = False
    staff.save()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {tokens['access']}")
    assert client.get("/api/v1/products/").status_code == 401
    res = APIClient().post("/api/v1/auth/refresh/", {"refresh": tokens["refresh"]})
    assert res.status_code in (400, 401)


def test_unauthenticated_gets_401_with_error_envelope():
    """No token -> 401 with the standard {"code", "message", "details"} envelope."""
    res = APIClient().get("/api/v1/products/")
    assert res.status_code == 401
    assert set(res.data["error"]) == {"code", "message", "details"}


# --- auth flow -----------------------------------------------------------------------------


def test_signup_creates_company_and_admin_then_login_and_refresh(db):
    """The full public auth flow.

    How: Signup creates company + Admin (201); login works with the email in any case; refresh
    returns a new access token; signing up again with the same email fails (400).
    """
    client = APIClient()
    res = client.post(
        "/api/v1/auth/signup/",
        {
            "company_name": "Newco",
            "email": "Owner@Newco.com",
            "password": "S3cure-pass!",
        },
        format="json",
    )
    assert res.status_code == 201, res.data
    assert res.data["user"]["role"] == "ADMIN"
    assert res.data["user"]["company"]["name"] == "Newco"

    res = client.post(
        "/api/v1/auth/login/", {"email": "owner@newco.com", "password": "S3cure-pass!"}
    )
    assert res.status_code == 200
    refreshed = client.post("/api/v1/auth/refresh/", {"refresh": res.data["refresh"]})
    assert refreshed.status_code == 200
    assert "access" in refreshed.data

    dup = client.post(
        "/api/v1/auth/signup/",
        {
            "company_name": "Other",
            "email": "owner@newco.com",
            "password": "S3cure-pass!",
        },
    )
    assert dup.status_code == 400


def test_login_is_rate_limited(db, settings):
    """Repeated logins are throttled: the 5th attempt at 3/min returns 429.

    How: Temporarily lowers the "auth" rate, then restores it in `finally` so other tests are
    unaffected.
    """
    settings.REST_FRAMEWORK = {
        **settings.REST_FRAMEWORK,
        "DEFAULT_THROTTLE_RATES": {"auth": "3/min"},
    }
    from rest_framework.throttling import ScopedRateThrottle

    ScopedRateThrottle.THROTTLE_RATES = {"auth": "3/min"}
    try:
        client = APIClient()
        codes = [
            client.post("/api/v1/auth/login/", {"email": "a@b.c", "password": "x"}).status_code
            for _ in range(5)
        ]
        assert codes[-1] == 429
    finally:
        from rest_framework.settings import api_settings

        ScopedRateThrottle.THROTTLE_RATES = api_settings.DEFAULT_THROTTLE_RATES


def test_invite_flow(api, tenant_a):
    """Invite -> accept -> user joins the right company with the right role; single use.

    How: The Admin invites a Manager; accepting creates the user in tenant A as MANAGER; using the
    same token again fails (400).
    """
    admin = tenant_a["users"][Role.ADMIN]
    res = api(admin).post(
        "/api/v1/invitations/", {"email": "new@example.com", "role": "MANAGER"}, format="json"
    )
    assert res.status_code == 201
    assert "accept-invite?token=" in res.data["accept_url"]
    token = Invitation.objects.get(email="new@example.com").token

    res = APIClient().post(
        "/api/v1/auth/accept-invite/",
        {
            "token": token,
            "password": "An0ther-pass!",
            "first_name": "New",
        },
        format="json",
    )
    assert res.status_code == 201, res.data
    user = User.objects.get(email="new@example.com")
    assert user.company == tenant_a["company"]
    assert user.role == Role.MANAGER

    # single use
    again = APIClient().post(
        "/api/v1/auth/accept-invite/",
        {
            "token": token,
            "password": "An0ther-pass!",
        },
    )
    assert again.status_code == 400


def test_movement_creates_audit_entry(api, tenant_a):
    """Recording a movement writes an audit entry with the actor and quantity."""
    stock_in(tenant_a, 5)
    log = AuditLog.objects.filter(action="movement.created").first()
    assert log is not None
    assert log.actor == tenant_a["users"][Role.ADMIN]
    assert log.changes["quantity"] == "5"
