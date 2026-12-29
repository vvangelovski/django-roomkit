"""Seven-project disposable tutorial. See GETTING_STARTED.md."""
from .settings_rooms import *  # noqa: F403

INSTALLED_APPS = [*INSTALLED_APPS, "mailroom", "storeroom"]
ROOT_URLCONF = "rooms.tutorial_urls"
STORAGES = {"default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
            "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}}
