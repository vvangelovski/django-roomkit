#!/bin/sh
set -eu
export LAB_ROOMS=1 LAB_POSTGRES=1
for backend in plain engine simple; do
    echo "PostgreSQL with $backend"
    LAB_BACKEND="$backend" python manage.py test jobs.tests.Contract jobs.test_desk.Desk jobs.test_rooms.Integration
done
