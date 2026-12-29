#!/bin/sh
set -eu
export LAB_ROOMS=1 LAB_LEDGER=1
for backend in plain engine simple; do
    LAB_BACKEND="$backend" python manage.py test jobs.test_ledger.History jobs.test_scale.Handoff jobs.tests.Contract
done
