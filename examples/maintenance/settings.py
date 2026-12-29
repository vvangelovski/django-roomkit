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
