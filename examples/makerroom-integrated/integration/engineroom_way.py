"""Reserves through Engineroom, for the same two forms as direct_way.py."""

import uuid

from django.core.exceptions import ValidationError
from engineroom import ActorRef, CallContext, Status

from bookings import services

from .operations import ISSUER, backroom, website


def context(user, workshop_slug):
    """Who is asking, from the session. Never from what they sent."""
    return CallContext(
        actor=ActorRef("user", ISSUER, str(user.pk)), workspace=workshop_slug, correlation_id=uuid.uuid4().hex,
    )


def reserve_for_self(*, user, slot, note, submission_id):
    return execute(website, "reserve", user, slot, note=note, submission_id=str(submission_id))


def reserve_for_member(*, user, member, slot, note, submission_id):
    return execute(
        backroom, "reserve_for_member", user, slot, member=member.pk, note=note, submission_id=str(submission_id),
    )


def execute(exposure, operation, user, slot, **data):
    outcome = exposure.execute(
        context(user, slot.machine.workshop.slug), slot.pk, operation=operation, version=1, data=data,
        include_record=False,
    )
    if outcome.ok:
        return outcome.result
    if outcome.status is Status.INVALID:
        raise ValidationError(outcome.form.errors.as_data())
    # The outcome of a conflict has no words, so these are the service's own.
    if outcome.status is Status.CONFLICT:
        raise ValidationError(services.SlotTaken.message)
    if outcome.status is Status.UNAVAILABLE:
        raise ValidationError(services.NotAvailable.message)
    raise RuntimeError(f"No reservation ends as {outcome.status}.")
