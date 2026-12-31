#!/bin/sh
# Run only with disposable local fixtures. No service, credentials or delivery.
set -eu
cd "$(dirname "$0")"
export PYTHONDONTWRITEBYTECODE=1
python -c 'if not __debug__: raise SystemExit("Enable assertions")'
ruff check .
ruff format --check .
mypy --strict --follow-imports=skip --ignore-missing-imports upgrade_rehearsal.py upgrade_paths.py lifetime_migration_v1.py quality_lab/oracle.py quality_lab/replay.py binding.py restart.py p1_restart.py
for profile in old new; do
  ./run upgrade_paths.py "$profile" -m pytest -q -p no:cacheprovider --tb=short test_lab.py test_recovery.py test_bridges.py test_binding.py test_upgrade.py
  ./run upgrade_paths.py "$profile" -m quality_lab test
  ./run upgrade_paths.py "$profile" -m quality_lab.replay
  ./run upgrade_paths.py "$profile" p1_restart.py
  ./run upgrade_paths.py "$profile" -m django makemigrations maintenance quality_lab --check --dry-run
done
./run upgrade_rehearsal.py
