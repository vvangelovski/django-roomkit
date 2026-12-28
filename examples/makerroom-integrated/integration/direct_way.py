"""Calls the service. The other way, through Engineroom, is in engineroom_way.py."""

from django.core.exceptions import ValidationError

from bookings import services


def reserve_for_self(*, user, slot, note, submission_id):
    return reserve_for_member(user=user, member=user, slot=slot, note=note, submission_id=submission_id)


def reserve_for_member(*, user, member, slot, note, submission_id):
    try:
        return services.reserve(actor=user, member=member, slot_id=slot.pk, submission_id=submission_id, note=note)
    except services.ReservationError as error:
        raise ValidationError(str(error)) from None
