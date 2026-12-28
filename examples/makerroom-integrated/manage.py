#!/usr/bin/env python
import os
import sys
from pathlib import Path

# Makerroom itself, unchanged: its models, its forms and the one service.
sys.path.append(str(Path(__file__).resolve().parent.parent / "makerroom"))

if __name__ == "__main__":
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "integration.settings")
    from django.core.management import execute_from_command_line

    execute_from_command_line(sys.argv)
