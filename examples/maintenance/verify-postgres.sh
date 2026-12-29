#!/bin/sh
set -eu
export LAB_ROOMS=1 LAB_POSTGRES=1
for backend in plain engine simple; do
    echo "PostgreSQL with $backend"
    LAB_BACKEND="$backend" python manage.py test jobs.test_scale.Snapshot jobs.test_scale.Handoff jobs.tests.Contract jobs.test_desk.Desk jobs.test_rooms.Integration
done
LAB_BACKEND=simple python manage.py test jobs.test_scale.Scale
