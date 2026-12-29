import os

SECRET_KEY = "disposable-fixture-only"
INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "jobs",
    "fieldroom",
]
DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}}
if os.getenv("LAB_POSTGRES"):
    DATABASES["default"] = {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": "maintenance",
    }
ROOT_URLCONF = "jobs.urls"
FIELDROOM_SITE = "jobs.site.Site"
DEFAULT_AUTO_FIELD = "django.db.models.AutoField"
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "testserver"]
BACKEND = os.getenv("LAB_BACKEND", "simple")
STATIC_URL = "/static/"

LAB_ROOMS = os.getenv("LAB_ROOMS") == "1"
LAB_DELIVER = False
if LAB_ROOMS:
    MIGRATION_MODULES = {"jobs":"jobs.rooms_migrations"}
    INSTALLED_APPS += ["mailroom", "storeroom"]
    STORAGES = {"default": {"BACKEND": "django.core.files.storage.InMemoryStorage"}}
    MAILROOM_DESTINATIONS = {
        ("north", "dispatch"): {
            "adapter": "jobs.rooms.destination",
            "policy": {"quota": 100, "period": 60, "failure_limit": 3},
        }
    }

LAB_LEDGER = os.getenv("LAB_LEDGER") == "1"
if LAB_LEDGER:
    if not LAB_ROOMS:
        raise RuntimeError("LAB_LEDGER requires LAB_ROOMS=1")
    INSTALLED_APPS.append("ledgerroom.django")
    LEDGERROOM_PROJECTIONS = {"maintenance": "jobs.history.summary"}
