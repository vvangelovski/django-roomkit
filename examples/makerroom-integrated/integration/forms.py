"""What each interface adds to Makerroom's forms. The fields and the rules stay in bookings."""

from frontroom.forms import PublicFormMixin

from bookings.forms import ReservationForm, StaffReservationForm
from bookings.models import Slot

from .reserving import way


class SlotReservationForm(StaffReservationForm):
    """For a manager who came from one slot: only that workshop's slots and members, if they have several."""

    def __init__(self, *args, workshop, **kwargs):
        super().__init__(*args, **kwargs)
        slots, members = self.fields["slot"], self.fields["member"]
        slots.queryset = slots.queryset.filter(machine__workshop=workshop)
        members.queryset = members.queryset.filter(memberships__workshop=workshop)


class MemberReservationForm(PublicFormMixin, ReservationForm):
    """For a member on the website. Frontroom makes it without knowing who asks, so act_as() has to follow."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, user=None, **kwargs)
        # Frontroom fills in a form from the address. A link may suggest a note, but not the ID of a submission.
        self.initial.pop("submission_id", None)

    def get_slots(self, user):
        return super().get_slots(user) if user else Slot.objects.none()

    def act_as(self, user):
        self.user = user
        self.fields["slot"].queryset = self.get_slots(user).select_related("machine__workshop", "claim")

    def save(self):
        data = self.cleaned_data
        # Frontroom shows a ValidationError with the form, and everything they typed in it.
        return way.reserve_for_self(
            user=self.user, slot=data["slot"], submission_id=data["submission_id"], note=data["note"],
        )
