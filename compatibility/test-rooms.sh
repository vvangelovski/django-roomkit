#!/usr/bin/env bash
# Run from the Roomkit root with Python 3.12. Inherit Makerroom's database settings.
set -euo pipefail
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
python -m venv "$work/env"
py="$work/env/bin/python"
# Keep the original two-package baseline available for downstream comparisons.
grep -vE '^(frontroom |django-backroom==)' examples/makerroom-integrated/requirements.txt > "$work/base.txt"
"$py" -m pip install -r "$work/base.txt" -r compatibility/rooms.txt
"$py" -m pip check
"$py" compatibility/check_rooms.py
cd examples/makerroom-integrated
"$py" manage.py test integration.tests rooms.checks --settings integration.settings_rooms
