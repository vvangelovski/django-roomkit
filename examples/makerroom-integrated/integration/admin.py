"""What managers see in Backroom. Everything is read-only, and two buttons call the service."""

from backroom.actions import action
from django.contrib import admin, messages
from django.core.exceptions import ValidationError
from django.template.response import TemplateResponse

from bookings import services
from bookings.models import Reservation, Slot

from .forms import SlotReservationForm
from .reserving import way


class ReadOnlyAdmin(admin.ModelAdmin):
    """No ordinary form may change these, also not for a superuser: it would go around the service."""

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Slot)
class SlotAdmin(ReadOnlyAdmin):
    icon = "calendar"
    list_display = ["__str__", "published", "taken_by"]
    list_filter = ["published"]
    search_fields = ["machine__name"]
    fields = ["machine", "published", "taken_by"]
    # Also for slots that are taken. The button's address takes the form too, so without it neither somebody
    # who comes second nor somebody who sends twice would get their own answer.
    object_actions = row_actions = ["reserve_for_member"]

    def get_queryset(self, request):
        return super().get_queryset(request).managed_by(request.user).select_related(
            "machine__workshop", "claim__reservation__member",
        )

    @admin.display(description="Taken by")
    def taken_by(self, slot):
        return slot.claim.reservation.member if slot.taken else None

    @action(description="Reserve for a member", permissions=["view"], primary=True)
    def reserve_for_member(self, request, slot):
        """The first request opens the form, and those with the ID of a submission send it."""
        sent = request.POST if "submission_id" in request.POST else None
        form = SlotReservationForm(
            sent, user=request.user, workshop=slot.machine.workshop_id, initial={"slot": slot},
        )
        if form.is_valid():
            data = form.cleaned_data
            try:
                reservation = way.reserve_for_member(
                    user=request.user, member=data["member"], slot=data["slot"],
                    submission_id=data["submission_id"], note=data["note"],
                )
            except ValidationError as error:
                form.add_error(None, error)
            else:
                self.message_user(request, f"{reservation}.")
                return None
        # Backroom's scripts show the answer to a form only with this status.
        return TemplateResponse(
            request, "integration/reserve.html", {"title": "Reserve for a member", "form": form}, status=422,
        )


@admin.register(Reservation)
class ReservationAdmin(ReadOnlyAdmin):
    icon = "clipboard-list"
    list_display = ["slot", "member", "acting_user", "status", "note"]
    list_filter = ["status"]
    search_fields = ["member__username", "slot__machine__name"]
    fields = ["slot", "member", "acting_user", "status", "note", "created_at", "cancelled_at"]
    status_labels = {"status": {"confirmed": "success", "cancelled": "neutral"}}
    object_actions = row_actions = ["cancel_it"]

    def get_queryset(self, request):
        return super().get_queryset(request).filter(
            slot__in=Slot.objects.managed_by(request.user),
        ).select_related("slot__machine__workshop", "member", "acting_user")

    def has_cancel_permission(self, request, obj=None):
        return self.has_view_permission(request, obj) and (obj is None or obj.status == Reservation.Status.CONFIRMED)

    @action(description="Cancel it", confirm="Cancel this reservation?", danger=True, permissions=["cancel"])
    def cancel_it(self, request, reservation):
        try:
            reservation = services.cancel(actor=request.user, reservation_id=reservation.pk)
        except services.NotAvailable as error:
            self.message_user(request, str(error), messages.ERROR)
        else:
            self.message_user(request, f"{reservation}.")
