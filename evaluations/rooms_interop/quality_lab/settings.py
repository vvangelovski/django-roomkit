"""Opt-in lab settings. The existing applications stay unchanged."""

import settings as host

globals().update({k: getattr(host, k) for k in dir(host) if k.isupper()})
INSTALLED_APPS = [*host.INSTALLED_APPS, "quality_lab"]
