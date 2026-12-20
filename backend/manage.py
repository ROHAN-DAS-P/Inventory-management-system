#!/usr/bin/env python
"""Django's command-line entry point.

Run any management command through it, e.g. ``python manage.py migrate``,
``python manage.py seed_demo`` or ``python manage.py runserver``.
"""

import os
import sys


def main():
    """Run a Django management command from the command line.

    Purpose: Entry point for `python manage.py <command>` (migrate, runserver, seed_demo, ...).

    Why: Django needs to know which settings module to load before any command runs.

    How: Sets DJANGO_SETTINGS_MODULE to config.settings unless the caller already chose another
    module (pytest uses config.settings_test), then hands sys.argv to Django's command dispatcher.
    """
    # Use the real settings unless the caller already chose another module
    # (pytest.ini points tests at config.settings_test).
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    from django.core.management import execute_from_command_line

    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
