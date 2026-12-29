"""Single-user, ephemeral demo for loopback use only."""

import os
import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "settings")
django.setup()

from django.core.management import call_command
from django.conf import settings
from django.contrib.auth.models import User
from jobs.models import Job

if os.getenv("LAB_POSTGRES"):
    raise SystemExit("Demo requires the disposable SQLite database")
settings.LAB_DELIVER = settings.LAB_ROOMS
call_command("migrate", run_syncdb=True, verbosity=0)
Job.objects.create(
    shop="north",
    asset="Press 7",
    tech=User.objects.create(username="tech").pk,
    manager=User.objects.create(username="lead").pk,
)
User.objects.create(username="other")
call_command("runserver", "127.0.0.1:8027", use_reloader=False, use_threading=False)
