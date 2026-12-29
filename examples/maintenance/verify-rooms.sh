#!/bin/sh
set -eu
export LAB_ROOMS=1
for backend in plain engine simple; do
    echo "Photo and dispatch with $backend"
    LAB_BACKEND="$backend" BROWSER=1 python manage.py test jobs.test_rooms jobs.test_scale.Snapshot jobs.test_scale.Handoff jobs.tests.Contract jobs.test_desk
done
