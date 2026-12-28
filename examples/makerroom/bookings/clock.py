"""The one place that knows what time it is, so that tests can say so."""

from django.utils import timezone


def now():
    return timezone.now()
