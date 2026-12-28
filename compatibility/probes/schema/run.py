"""Goes from Wagtail 7.4.5 to 8.1.1 and back, with one database that's thrown away.

    MAKERROOM_DATABASE=postgres PGHOST=localhost PGUSER=postgres \\
      python3.12 compatibility/probes/schema/run.py

Installing the old package again doesn't bring the old tables back. This shows three things apart from each other: the old code
with the new tables, the tables taken back by the new code, and what's lost then. The new table is that of API tokens.
It exits with 0 only if every step did what it says.
"""

import argparse
import os
import re
import subprocess
import sys
import tempfile
import uuid
import venv
from pathlib import Path

DJANGO, BEFORE, AFTER = "5.2.20", "7.4.5", "8.1.1"
SETTINGS = '''
import os
SECRET_KEY = "only-for-this-probe"
INSTALLED_APPS = [
    "wagtail.users", "wagtail.images", "wagtail.documents", "wagtail.search", "wagtail.admin", "wagtail", "modelcluster",
    "taggit", "django.contrib.auth", "django.contrib.contenttypes", "django.contrib.sessions", "django.contrib.messages",
    "django.contrib.postgres",
]
DATABASES = {"default": {"ENGINE": "django.db.backends.postgresql", "NAME": os.environ["PROBE_DATABASE"]}}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
USE_TZ = True
STATIC_URL = "/static/"
WAGTAILADMIN_BASE_URL = "http://localhost"
'''
WRITE = """
import sys, django; django.setup()
from wagtail.models import Page
page = Page.objects.get(depth=1).add_child(instance=Page(title=sys.argv[1], slug=sys.argv[1]))
page.title += ", changed"; page.save_revision().publish()
print("stored", page.title)
"""
READ = """
import django; django.setup()
from wagtail.models import Page
print("pages", sorted(Page.objects.filter(slug__startswith="by-").values_list("title", flat=True)))
"""
TOKEN = """
import django; django.setup()
from django.contrib.auth.models import User
from wagtail.models.api import APIToken
APIToken.objects.create(user=User.objects.create(username="with-token"), name="For a script", key_hash="x", prefix="x")
User.objects.create(username="without-token")
print("tokens", APIToken.objects.count())
"""
DELETE = """
import sys, django; django.setup()
from django.contrib.auth.models import User
User.objects.get(username=sys.argv[1]).delete()
print("deleted", sys.argv[1])
"""
TABLES = """
import django; django.setup()
from django.db import connection
from django.db.migrations.recorder import MigrationRecorder
applied = {name for app, name in MigrationRecorder(connection).applied_migrations() if app == "wagtailcore"}
print("last wagtailcore migration", max(applied))
print("tables", len(connection.introspection.table_names()))
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.parse_args()
    if os.environ.get("MAKERROOM_DATABASE") != "postgres":
        parser.error("this needs a PostgreSQL that you can create databases on")

    # A name that nobody has, so that nothing of yours can be meant.
    database = f"roomkit_probe_{uuid.uuid4().hex[:12]}"
    environment = {**os.environ, "PROBE_DATABASE": database, "DJANGO_SETTINGS_MODULE": "probe_settings"}

    def step(name, *command, fails=False):
        print(f"== {name}", flush=True)
        result = subprocess.run([str(part) for part in command], env=environment, text=True, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, timeout=600, check=False)
        lines = result.stdout.strip().splitlines()
        print("\n".join(lines[-2:]), flush=True)
        if bool(result.returncode) != fails:
            print(result.stdout)
            sys.exit(f"{'It should have failed' if fails else 'Failed'} at: {name}")
        return result.stdout

    with tempfile.TemporaryDirectory(prefix="roomkit-probe-") as folder:
        work = Path(folder)
        environment["PYTHONPATH"] = folder
        (work / "probe_settings.py").write_text(SETTINGS)
        python = {}
        for name, version in (("before", BEFORE), ("after", AFTER)):
            venv.create(work / name, with_pip=True)
            python[name] = work / name / "bin/python"
            step(f"install Wagtail {version}", python[name], "-m", "pip", "install", "--quiet", "--disable-pip-version-check",
                 f"Django=={DJANGO}", f"wagtail=={version}", "psycopg[binary]")
        manage = ("-m", "django")
        step("make a database", "createdb", database)
        try:
            step("old code, old tables: migrate", python["before"], *manage, "migrate", "-v", "0")
            step("old code, old tables: write", python["before"], "-c", WRITE, "by-old-before")
            old = step("old tables", python["before"], "-c", TABLES)
            last = re.search(r"migration (\S+)", old)[1]
            step("new code: migrate", python["after"], *manage, "migrate", "-v", "0")
            step("new code: write", python["after"], "-c", WRITE, "by-new")
            step("new code: something that only it knows", python["after"], "-c", TOKEN)
            new = step("new tables", python["after"], "-c", TABLES)
            if new == old:
                sys.exit("These versions have the same tables, so this shows nothing. Choose others.")

            step("PACKAGE ROLLBACK ONLY: old code reads", python["before"], "-c", READ)
            step("old code writes to the new tables", python["before"], "-c", WRITE, "by-old-after")
            if step("the tables are still new", python["before"], "-c", TABLES) != new:
                sys.exit("The old package changed the tables.")
            step("old code deletes a user", python["before"], "-c", DELETE, "without-token")
            refused = step("old code can't delete a user who has something in the new table", python["before"], "-c", DELETE,
                           "with-token", fails=True)
            if "IntegrityError" not in refused:
                sys.exit("It failed for another reason.")
            step("old code can't take them back", python["before"], *manage, "migrate", "wagtailcore", last)
            if step("because it doesn't know what to undo", python["before"], "-c", TABLES) != new:
                sys.exit("The old package changed the tables.")

            step("DATABASE, with the new code", python["after"], *manage, "migrate", "wagtailcore", last, "-v", "0")
            back = step("the tables are old again", python["after"], "-c", TABLES)
            if back != old:
                sys.exit("The tables aren't what they were.")
            pages = step("old code reads", python["before"], "-c", READ)
            if not all(name in pages for name in ("by-old-before", "by-new", "by-old-after")):
                sys.exit("Pages are missing.")
            step("old code writes", python["before"], "-c", WRITE, "by-old-again")
            step("and can delete that user, whose token is lost", python["before"], "-c", DELETE, "with-token")
        finally:
            subprocess.run(["dropdb", "--if-exists", database], check=False, env=environment)
    print("Every step did what it says.")


if __name__ == "__main__":
    main()
