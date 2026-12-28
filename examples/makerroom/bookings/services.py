"""The only code that reserves and frees slots. Every page, for members and for staff, calls it.

Locks are always taken in this order, so that nobody waits in a circle: the slot, the actor's place among the
workshop's managers, the qualification. Whoever takes a workshop away from a manager only needs the second.
"""

from django.db import IntegrityError, transaction

from . import clock
from .models import Qualification, Reservation, Slot, SlotClaim, Submission, Workshop


class ReservationError(Exception):
    """A reason that can be shown to whoever asked."""

    message = ""

    def __init__(self):
        super().__init__(self.message)


class NotAvailable(ReservationError):
    # The same for what doesn't exist and what isn't theirs, so that nobody can find out which.
    message = "This isn't available."


class NotEligible(ReservationError):
    message = "The member needs a qualification for this machine that lasts until the end of the slot."


class SlotTaken(ReservationError):
    message = "This slot has just been taken. Choose another one."


class SubmissionReused(ReservationError):
    message = "This form was sent before, with something else in it. Open the page again to make another reservation."


def reserve(*, actor, member, slot_id, submission_id, note=""):
    """Reserves a slot for a member, who is the actor or somebody in a workshop that the actor manages.

    A repeated submission returns the first reservation as it is now. Only success is remembered: after a
    conflict, the same form can be corrected and sent again. A manager who has lost the workshop gets
    NotAvailable, also for what they reserved before.
    """
    payload = {"slot": slot_id, "member": member.pk, "note": note}
    if earlier := _earlier(actor, submission_id, payload):
        return earlier

    slots = Slot.objects.bookable()
    if actor.pk != member.pk:
        slots = slots.managed_by(actor)
    with transaction.atomic():
        # Whoever reserves or cancels this slot waits here for the others.
        slot = slots.select_for_update(of=("self",)).filter(pk=slot_id).first()
        # The same form may have been sent twice at once, and the other one is done now.
        if earlier := _earlier(actor, submission_id, payload):
            return earlier
        if slot is None or not _may_act_for(actor, member.pk, slot, lock=True):
            raise NotAvailable
        if SlotClaim.objects.filter(slot=slot).exists():
            raise SlotTaken
        # Locked, so that nobody shortens it before this is stored.
        qualification = Qualification.objects.select_for_update(of=("self",)).filter(
            membership__user=member, membership__workshop=slot.machine.workshop_id, machine=slot.machine_id,
            valid_until__gte=slot.ends_at,
        )
        if not qualification:
            raise NotEligible
        reservation = Reservation.objects.create(slot=slot, member=member, acting_user=actor, note=note)
        try:
            with transaction.atomic():
                SlotClaim.objects.create(slot=slot, reservation=reservation)
        except IntegrityError:  # Only by way of code that didn't take the lock.
            raise SlotTaken from None
        try:
            with transaction.atomic():
                Submission.objects.create(
                    actor=actor, key=submission_id, payload=payload, reservation=reservation,
                )
        except IntegrityError:  # Sent for two slots at the same moment.
            raise SubmissionReused from None
        return reservation


def cancel(*, actor, reservation_id):
    """Frees the slot. Cancelling again changes nothing."""
    with transaction.atomic():
        slot = Slot.objects.select_for_update().filter(reservations=reservation_id).first()
        reservation = Reservation.objects.filter(pk=reservation_id).first()
        if slot is None or not _may_act_for(actor, reservation.member_id, slot, lock=True):
            raise NotAvailable
        if reservation.status == Reservation.Status.CONFIRMED:
            SlotClaim.objects.filter(reservation=reservation).delete()
            reservation.status = Reservation.Status.CANCELLED
            reservation.cancelled_at = clock.now()
            reservation.save(update_fields=["status", "cancelled_at"])
        return reservation


def _may_act_for(actor, member_id, slot, *, lock=False):
    """Whether the actor is the member, or manages the workshop of the slot.

    With a lock, nobody can take the workshop away from them before this transaction ends. Ask only after
    locking the slot: an answer from before the wait may be out of date.
    """
    if actor.pk == member_id:
        return True
    managers = Workshop.managers.through.objects.filter(workshop=slot.machine.workshop_id, user=actor)
    if lock:
        managers = managers.select_for_update()
    return bool(managers)


def _earlier(actor, submission_id, payload):
    submission = Submission.objects.select_related("reservation__slot__machine").filter(
        actor=actor, key=submission_id,
    ).first()
    if submission is None:
        return None
    reservation = submission.reservation
    if not _may_act_for(actor, reservation.member_id, reservation.slot):
        raise NotAvailable
    if submission.payload != payload:
        raise SubmissionReused
    return reservation
