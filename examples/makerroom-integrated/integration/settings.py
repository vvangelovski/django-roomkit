"""Makerroom's settings, with Backroom for staff and a Wagtail site for everybody. For your own computer only."""

import os
from pathlib import Path

from config.settings import *  # noqa: F403
from config.settings import INSTALLED_APPS as MAKERROOM_APPS
from config.settings import MIDDLEWARE as MAKERROOM_MIDDLEWARE

HERE = Path(__file__).resolve().parent.parent
ROOT_URLCONF = "integration.urls"

INSTALLED_APPS = [
    # Templates of the apps that come first win, so Frontroom has to be above Wagtail.
    "integration",
    "frontroom",
    "backroom",
    "django.contrib.admin",
    *MAKERROOM_APPS,
    "django.contrib.staticfiles",
    "wagtail.users",
    "wagtail.snippets",
    "wagtail.documents",
    "wagtail.images",
    "wagtail.search",
    "wagtail.admin",
    "wagtail",
    "modelcluster",
    "taggit",
]
MIDDLEWARE = [*MAKERROOM_MIDDLEWARE, "django.middleware.clickjacking.XFrameOptionsMiddleware"]

# Never Makerroom's own database, so that both can be tried side by side.
if os.environ.get("MAKERROOM_DATABASE") == "postgres":
    INSTALLED_APPS += ["django.contrib.postgres"]  # Wagtail's search needs it there.
    DATABASES = {"default": {
        "ENGINE": "django.db.backends.postgresql", "NAME": os.environ.get("PGDATABASE", "makerroom_integrated"),
    }}
else:
    DATABASES = {"default": {
        "ENGINE": "django.db.backends.sqlite3", "NAME": HERE / "db.sqlite3",
        # Two people who save at once wait for each other, instead of getting an error.
        "OPTIONS": {"transaction_mode": "IMMEDIATE"},
    }}

STATIC_URL = "/static/"
MEDIA_URL = "/media/"
MEDIA_ROOT = HERE / "media"
LOGIN_URL = "wagtailadmin_login"  # One page for everybody. Frontroom's version sends each to where they may go.
LOGIN_REDIRECT_URL = LOGOUT_REDIRECT_URL = "/"

WAGTAIL_SITE_NAME = "Makerroom"
WAGTAILADMIN_BASE_URL = "http://localhost:8000"
# Both would ask other servers from the browser.
WAGTAIL_ENABLE_UPDATE_CHECK = False
WAGTAIL_GRAVATAR_PROVIDER_URL = None
FRONTROOM = {"DATA_LABEL": "Bookings"}
BACKROOM = {"SIDEBAR": [{"title": "Workshop", "items": ["bookings.Slot", "bookings.Reservation"]}]}
# How both forms get to the service. settings_engineroom.py has the other way.
RESERVE_THROUGH = "integration.direct_way"
