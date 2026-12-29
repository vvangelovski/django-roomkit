#!/bin/sh
set -eu
for backend in plain engine simple; do
    echo "Fieldroom with $backend"
    BROWSER=1 LAB_BACKEND="$backend" python manage.py test jobs.test_scale.Snapshot jobs.test_scale.Handoff jobs.tests.Contract jobs.tests.Browser jobs.test_desk
done
