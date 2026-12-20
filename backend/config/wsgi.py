"""WSGI entry point: gunicorn loads ``config.wsgi:application`` in Docker."""

import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
application = get_wsgi_application()
