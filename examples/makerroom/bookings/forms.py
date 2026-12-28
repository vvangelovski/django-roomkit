import uuid

from django import forms
from django.contrib.auth import get_user_model

from .models import Slot


class SlotChoice(forms.ModelChoiceField):
    def label_from_instance(self, slot):
        return f"{slot} (taken)" if slot.taken else str(slot)


class ReservationForm(forms.Form):
    """For members. It has no field for who it's for: that's whoever is logged in."""

    # Slots that are taken stay in the list. Otherwise somebody with an older page would read
    # "not a valid choice" instead of what happened.
    slot = SlotChoice(Slot.objects.none())
    note = forms.CharField(max_length=200, required=False)
    submission_id = forms.UUIDField(widget=forms.HiddenInput, initial=uuid.uuid4)

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["slot"].queryset = self.get_slots(user).select_related("machine__workshop", "claim")

    def get_slots(self, user):
        return Slot.objects.bookable().filter(machine__workshop__memberships__user=user)


class StaffReservationForm(ReservationForm):
    member = forms.ModelChoiceField(get_user_model().objects.none())
    field_order = ["member", "slot", "note"]

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, user=user, **kwargs)
        self.fields["member"].queryset = get_user_model().objects.filter(
            memberships__workshop__in=user.managed_workshops.all()
        ).distinct()

    def get_slots(self, user):
        return Slot.objects.bookable().managed_by(user)
