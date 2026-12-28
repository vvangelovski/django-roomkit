"""The way from both forms to the service. The settings choose it when the project starts, and no request can."""

from importlib import import_module

from django.conf import settings

# A module with reserve_for_self() and reserve_for_member(). Both return a reservation, or raise a ValidationError
# that a form can show.
way = import_module(settings.RESERVE_THROUGH)
