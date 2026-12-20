"""Test settings: SQLite by default (override with DATABASE_URL to test on Postgres).

pytest.ini selects this module. It sets safe defaults *before* importing the real
settings, so tests run without a .env file.
"""

import os

# setdefault: a value already in the environment (e.g. DATABASE_URL for Postgres) wins.
os.environ.setdefault("SECRET_KEY", "test-only-not-secret-0123456789abcdef0123456789")
os.environ.setdefault("DATABASE_URL", "sqlite:///test.sqlite3")
# Raise the login rate limit so tests that log in many times are not blocked (429).
os.environ.setdefault("AUTH_THROTTLE_RATE", "1000/min")

# Import everything from the real settings, then override below.
from .settings import *  # noqa: E402,F401,F403

# MD5 is insecure but very fast; fine for throwaway test users and keeps tests quick.
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
