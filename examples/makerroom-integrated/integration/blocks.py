from frontroom.datablocks import DataBlock
from wagtail import blocks

from bookings.models import Reservation, Slot

from .forms import MemberReservationForm


class OpeningsBlock(DataBlock):
    """Every published slot, for everybody, and a form for members."""

    heading = blocks.CharBlock(default="Openings", max_length=100)

    def get_records(self, value, request):
        return Slot.objects.bookable().select_related("machine__workshop", "claim")

    def get_form(self, value, request, data=None, files=None):
        if request is None or not request.user.is_authenticated:
            return None
        form = super().get_form(value, request, data, files)
        form.act_as(request.user)
        return form

    def get_context(self, value, parent_context=None):
        context = super().get_context(value, parent_context)
        request = context.get("request")
        context["own"] = Reservation.objects.none()
        if request and request.user.is_authenticated:
            context["own"] = Reservation.objects.filter(
                member=request.user, status=Reservation.Status.CONFIRMED,
            ).select_related("slot__machine__workshop")
        return context

    class Meta:
        icon = "calendar"
        template = "integration/openings.html"
        form_class = MemberReservationForm
        live = 10
