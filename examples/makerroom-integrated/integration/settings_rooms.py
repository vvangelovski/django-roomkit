"""Disposable five-project compatibility test only."""
from .settings_engineroom import *  # noqa: F403

INSTALLED_APPS = [*INSTALLED_APPS, "ledgerroom.django", "fieldroom", "rooms"]
FIELDROOM_SITE = "rooms.native.Site"
ROOT_URLCONF = "rooms.urls"
ROOMS_TEST_TOKENS = {}
