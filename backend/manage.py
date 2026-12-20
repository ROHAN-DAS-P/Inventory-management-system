#!/usr/bin/env python
"""Django's command-line entry point.

Run any management command through it, e.g. ``python manage.py migrate``,
``python manage.py seed_demo`` or ``python manage.py runserver``.
"""

import os
import sys


def main():
    # Use the real settings unless the caller already chose another module
    # (pytest.ini points tests at config.settings_test).
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    from django.core.management import execute_from_command_line

    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
