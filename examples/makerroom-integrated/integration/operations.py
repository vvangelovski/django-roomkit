"""Reserving, described once with Engineroom, and what Backroom and the website each get of it.

Only settings_engineroom.py leads here. The service still decides everything itself.
"""

import uuid

from django import forms
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db.models import Q
from engineroom import Engine, ModelResource, operation

from bookings import services
from bookings.models import Slot

ISSUER = "makerroom"
engine = Engine()


class ReservationCommand(forms.Form):
    """What a caller sends. Engineroom can't describe a UUIDField, so the ID is a text that's checked here."""

    note = forms.CharField(max_length=200, required=False)
    submission_id = forms.CharField(min_length=36, max_length=36)

    def clean_submission_id(self):
        try:
            return uuid.UUID(self.cleaned_data["submission_id"])
        except ValueError:
            raise ValidationError("Enter a valid UUID.", code="invalid") from None


class StaffReservationCommand(ReservationCommand):
    """It can't describe a choice of records either. A number tells nobody who the members are."""

    member = forms.IntegerField()


def always(ctx, slot):
    """Whoever sees the slot may ask. If a slot that's taken said no here, a retry would never reach the service."""
    return True


@engine.register
class Slots(ModelResource):
    key = "slots"
    model = Slot
    fields = ("starts_at", "ends_at", "taken")
    ordering = ("starts_at",)

    def scope(self, ctx):
        """What every visitor sees, also slots that are taken. Each exposure narrows it to its own people."""
        return Slot.objects.bookable().select_related("machine", "claim")

    # Two operations, because a handler can't see which exposure was called. With one, the website would take the
    # member that only staff may choose: tests.test_engineroom.OneOperationTests.
    @operation(
        key="reserve", version=1, form=ReservationCommand, allowed=always, conflict=services.SlotTaken,
    )
    def reserve(self, ctx, slot, values):
        user = get_user(ctx)
        return self.call_service(user, user, slot, values)

    @operation(
        key="reserve_for_member", version=1, form=StaffReservationCommand, allowed=always,
        conflict=services.SlotTaken,
    )
    def reserve_for_member(self, ctx, slot, values):
        member = get_user_model().objects.filter(
            pk=values["member"], memberships__workshop=slot.machine.workshop_id,
        ).first()
        if member is None:
            message = forms.ModelChoiceField.default_error_messages["invalid_choice"]
            raise ValidationError({"member": ValidationError(message, code="invalid_choice")})
        return self.call_service(get_user(ctx), member, slot, values)

    def call_service(self, actor, member, slot, values):
        try:
            return services.reserve(
                actor=actor, member=member, slot_id=slot.pk, submission_id=values["submission_id"], note=values["note"],
            )
        except services.NotAvailable:
            raise Slot.DoesNotExist from None
        except (services.NotEligible, services.SubmissionReused) as error:
            raise ValidationError(str(error)) from None


def get_user(ctx):
    return get_user_model().objects.get(pk=ctx.actor.key)


def only(ctx, **theirs):
    """The slots of one workshop, if the actor is somebody of this project."""
    if ctx.actor.issuer != ISSUER:
        return Q(pk__in=[])
    return Q(machine__workshop__slug=ctx.workspace, **theirs)


website = engine.expose(
    name="website", resource="slots", actors=("user",), fields=Slots.fields, operations=("reserve",),
    restrict=lambda ctx: only(ctx, machine__workshop__memberships__user=ctx.actor.key),
)
backroom = engine.expose(
    name="backroom", resource="slots", actors=("user",), fields=Slots.fields, operations=("reserve_for_member",),
    restrict=lambda ctx: only(ctx, machine__workshop__managers=ctx.actor.key),
)
