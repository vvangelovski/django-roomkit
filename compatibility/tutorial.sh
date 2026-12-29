#!/usr/bin/env bash
# Run from the Roomkit root with Python 3.12. Inherit Makerroom's database settings.
set -euo pipefail
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
py="$work/env/bin/python"
# Keep the original two-package baseline available for downstream comparisons.
grep -vE '^(frontroom |django-backroom==)' examples/makerroom-integrated/requirements.txt > "$work/base.txt"
requirements=(-r "$work/base.txt" -r compatibility/rooms.txt -r compatibility/extensions.txt)
if command -v uv >/dev/null; then
    uv venv --python "$(command -v python)" "$work/env"
    uv pip install --python "$py" "${requirements[@]}"
    uv pip check --python "$py"
else
    python -m venv "$work/env"
    "$py" -m pip install "${requirements[@]}"
    "$py" -m pip check
fi
"$py" compatibility/check_rooms.py --extensions
cd examples/makerroom-integrated
"$py" manage.py test rooms.tutorial --settings integration.settings_tutorial
