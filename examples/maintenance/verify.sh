#!/bin/sh
set -eu
for backend in plain engine; do
    echo "Fieldroom with $backend"
    BROWSER=1 LAB_BACKEND="$backend" python manage.py test jobs.tests.Contract jobs.tests.Browser
done
