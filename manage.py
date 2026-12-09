#!/usr/bin/env python
"""Django's command-line utility for administrative tasks."""

import os
import sys


def _load_env():
    base = os.path.dirname(os.path.abspath(__file__))
    env = os.path.join(base, ".env")
    if not os.path.exists(env) and os.path.exists(env + ".txt"):
        env += ".txt"  # Блокнот в Windows любит дописывать .txt
    if os.path.exists(env):
        raw = open(env, "rb").read()
        text = raw.decode("utf-16") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else raw.decode("utf-8-sig", "replace")
        for line in text.splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def main():
    _load_env()
    """Run administrative tasks."""
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        raise ImportError(
            "Couldn't import Django. Are you sure it's installed and "
            "available on your PYTHONPATH environment variable? Did you "
            "forget to activate a virtual environment?"
        ) from exc
    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
