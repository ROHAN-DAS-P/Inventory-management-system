"""Django settings. All environment-specific values come from environment / .env.

Nothing secret is hard-coded: SECRET_KEY, DATABASE_URL, DEBUG, hosts and CORS
origins are read from environment variables (docker-compose sets them, or a local
.env file does). See the root .env.example for the full list.
"""

from datetime import timedelta
from pathlib import Path

import environ

# The backend/ folder (this file is backend/config/settings.py).
BASE_DIR = Path(__file__).resolve().parent.parent

# Declare the type and default of optional variables. Required ones (SECRET_KEY,
# DATABASE_URL) have no default, so Django refuses to start if they are missing.
env = environ.Env(
    DEBUG=(bool, False),
    ALLOWED_HOSTS=(list, ["localhost", "127.0.0.1"]),
    CORS_ALLOWED_ORIGINS=(list, ["http://localhost:3000"]),
    FRONTEND_URL=(str, "http://localhost:3000"),
    AUTH_THROTTLE_RATE=(str, "10/min"),
)
# .env is optional (docker-compose injects variables directly).
environ.Env.read_env(BASE_DIR / ".env", overwrite=False)
environ.Env.read_env(BASE_DIR.parent / ".env", overwrite=False)

SECRET_KEY = env("SECRET_KEY")
DEBUG = env("DEBUG")
ALLOWED_HOSTS = env("ALLOWED_HOSTS")
FRONTEND_URL = env("FRONTEND_URL")

# Apps Django loads. Our own apps are split by domain:
#   core      - shared tenancy/permission/error plumbing (no models of its own)
#   accounts  - companies, users, roles, invitations, auth endpoints
#   inventory - catalogue, warehouses, the stock ledger and the stock service
#   audit     - append-only audit log
#   reports   - read-only aggregate endpoints
INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # third party
    "rest_framework",
    "django_filters",
    "drf_spectacular",
    "corsheaders",
    # local
    "core",
    "accounts",
    "inventory",
    "audit",
    "reports",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    # Must sit high up so CORS headers are added even to error responses. It lets the
    # Next.js app on another origin (localhost:3000) call this API from the browser.
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# DATABASE_URL, e.g. postgres://stock:stock@localhost:5432/stock
# Parse the URL into Django's DATABASES dict (engine, host, port, name, user, password).
DATABASES = {"default": env.db("DATABASE_URL")}
# We do NOT wrap every request in a transaction. Write paths that need atomicity
# (stock movements, signup, invite accept) open transaction.atomic() explicitly.
DATABASES["default"]["ATOMIC_REQUESTS"] = False

# Our custom user: logs in with email and carries company + role.
AUTH_USER_MODEL = "accounts.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Browser origins allowed to call the API (the frontend URL).
CORS_ALLOWED_ORIGINS = env("CORS_ALLOWED_ORIGINS")

# Defaults applied to every DRF view unless the view overrides them.
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        # Read 'Authorization: Bearer <token>' and load the user from the database.
        "rest_framework_simplejwt.authentication.JWTAuthentication",
    ],
    # Secure by default: every endpoint needs an active user who belongs to a company.
    # Public endpoints (signup, login, ...) opt out explicitly with AllowAny.
    "DEFAULT_PERMISSION_CLASSES": ["core.permissions.IsTenantMember"],
    # Enables ?field=value filters, ?search= and ?ordering= on list endpoints.
    "DEFAULT_FILTER_BACKENDS": [
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.SearchFilter",
        "rest_framework.filters.OrderingFilter",
    ],
    "DEFAULT_PAGINATION_CLASS": "core.pagination.StandardPagination",
    "PAGE_SIZE": 20,
    # Custom OpenAPI generator that groups and orders Swagger (core/openapi.py).
    "DEFAULT_SCHEMA_CLASS": "core.openapi.WorkflowAutoSchema",
    # Turns every error into {"error": {"code", "message", "details"}}.
    "EXCEPTION_HANDLER": "core.exceptions.api_exception_handler",
    # Rate for views with throttle_scope = "auth" (signup, login, refresh, accept-invite).
    "DEFAULT_THROTTLE_RATES": {"auth": env("AUTH_THROTTLE_RATE")},
    # Send decimals as strings ("12.50") so JavaScript never rounds money/quantities.
    "COERCE_DECIMAL_TO_STRING": True,
}

# JWT settings: short-lived access tokens, longer refresh tokens that rotate
# (each refresh returns a new refresh token).
SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=env.int("JWT_ACCESS_MINUTES", default=15)),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=env.int("JWT_REFRESH_DAYS", default=7)),
    "ROTATE_REFRESH_TOKENS": True,
    "UPDATE_LAST_LOGIN": True,
    "AUTH_HEADER_TYPES": ("Bearer",),
}

# OpenAPI / Swagger UI configuration (served at /api/docs/).
SPECTACULAR_SETTINGS = {
    "TITLE": "Stock Management API",
    "DESCRIPTION": (
        "Multi-tenant inventory management. Every endpoint is scoped to the caller's "
        "company: another company's ids return 404.\n\n"
        "**How to try it**\n"
        "1. `1. Authentication` -> `POST /api/v1/auth/login/` -> *Try it out* with "
        "`admin@acme.test` / `Demo@12345`.\n"
        "2. Copy the `access` value, click **Authorize** (top right), paste it, *Authorize*.\n"
        "3. Work down the groups in order: company -> catalogue -> warehouses -> "
        "movements -> reports.\n\n"
        "Errors always look like "
        '`{"error": {"code", "message", "details"}}`. '
        "Access tokens last 15 minutes; use `/auth/refresh/` for a new pair."
    ),
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    # Separate request and response schemas, so read-only fields are not shown as inputs.
    "COMPONENT_SPLIT_REQUEST": True,
    # Workflow-ordered groups and operations (see core/openapi.py).
    "SORT_OPERATIONS": "core.openapi.operation_sorter",
    "POSTPROCESSING_HOOKS": [
        "drf_spectacular.hooks.postprocess_schema_enums",
        "core.openapi.add_tag_descriptions",
        "core.openapi.strip_developer_notes",
    ],
    "SWAGGER_UI_SETTINGS": {
        "persistAuthorization": True,  # keep the token across page reloads
        "docExpansion": "list",  # show groups with operations collapsed
        "filter": True,  # search box for operations
        "displayRequestDuration": True,
        "defaultModelsExpandDepth": -1,  # hide the long "Schemas" section
    },
}

# In-memory cache, used by the rate limiter. Per process: with several gunicorn
# workers each keeps its own counters (Redis would share them in production).
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}

# How long an invitation link stays valid.
INVITE_TTL_HOURS = 72

# Print INFO logs from our apps to the console (e.g. the invite link for the admin).
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {
        "accounts": {"handlers": ["console"], "level": "INFO"},
        "inventory": {"handlers": ["console"], "level": "INFO"},
    },
}
