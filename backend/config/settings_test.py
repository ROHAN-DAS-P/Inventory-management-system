"""Test settings: SQLite by default (override with DATABASE_URL to test on Postgres)."""

import os

os.environ.setdefault("SECRET_KEY", "test-only-not-secret-0123456789abcdef0123456789")
os.environ.setdefault("DATABASE_URL", "sqlite:///test.sqlite3")
os.environ.setdefault("AUTH_THROTTLE_RATE", "1000/min")

from .settings import *  # noqa: E402,F401,F403

PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
