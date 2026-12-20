"""Routes for accounts. Auth endpoints are explicit paths; users and invitations
use a router, which generates list (/users/) and detail (/users/{id}/) URLs.
"""

from django.urls import path
from rest_framework.routers import DefaultRouter

from . import views

router = DefaultRouter()
router.register("users", views.UserViewSet, basename="user")
router.register("invitations", views.InvitationViewSet, basename="invitation")

urlpatterns = [
    path("health/", views.HealthView.as_view(), name="health"),
    path("auth/signup/", views.SignupView.as_view(), name="signup"),
    path("auth/login/", views.LoginView.as_view(), name="login"),
    path("auth/refresh/", views.RefreshView.as_view(), name="token-refresh"),
    path("auth/accept-invite/", views.AcceptInviteView.as_view(), name="accept-invite"),
    path("auth/me/", views.MeView.as_view(), name="me"),
    path("company/", views.CompanyView.as_view(), name="company"),
    *router.urls,
]
