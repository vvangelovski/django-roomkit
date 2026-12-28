from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from . import services
from .forms import ReservationForm, StaffReservationForm
from .models import Reservation, Slot


def openings(request):
    """For everybody. It says that a slot is taken, and not by whom."""
    own = Reservation.objects.none()
    if request.user.is_authenticated:
        own = Reservation.objects.filter(member=request.user, status=Reservation.Status.CONFIRMED)
    return render(request, "bookings/openings.html", {
        "slots": Slot.objects.bookable().select_related("machine__workshop", "claim"),
        "own": own.select_related("slot__machine__workshop"),
    })


@login_required
def reserve(request):
    return _reserve(request, ReservationForm, "Reserve a machine")


@login_required
def staff_reserve(request):
    if not request.user.managed_workshops.exists():
        raise PermissionDenied
    return _reserve(request, StaffReservationForm, "Reserve for a member")


def _reserve(request, form_class, title):
    form = form_class(request.POST or None, user=request.user)
    if form.is_valid():
        data = form.cleaned_data
        try:
            reservation = services.reserve(
                actor=request.user, member=data.get("member", request.user), slot_id=data["slot"].pk,
                submission_id=data["submission_id"], note=data["note"],
            )
        except services.ReservationError as error:
            form.add_error(None, str(error))
        else:
            messages.success(request, f"{reservation.slot}: {reservation.get_status_display().lower()}.")
            return redirect("openings")
    return render(request, "bookings/reserve.html", {"form": form, "title": title})


@login_required
@require_POST
def cancel(request, pk):
    try:
        reservation = services.cancel(actor=request.user, reservation_id=pk)
    except services.NotAvailable as error:
        raise Http404 from error
    messages.success(request, f"{reservation.slot}: cancelled.")
    return redirect("openings")
