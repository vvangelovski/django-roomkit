"""The seeded example, and visitors who fill in the forms that the pages really show."""

from bs4 import BeautifulSoup
from django.core.cache import cache
from django.core.management import call_command
from django.test import Client
from django.urls import reverse

from bookings.models import Reservation, Slot, SlotClaim
from bookings.tests.base import FAST_HASH, Seeded

RESERVE_FORM = "form[data-reserve]"  # In Backroom.
MEMBER_FORM = "form.panel"  # On the website.


def fields(response, selector):
    """What a browser would send if nobody changed anything."""
    form = BeautifulSoup(response.content, "html.parser").select_one(selector)
    if form is None:
        raise AssertionError(f"There's no {selector} on the page.")
    data = {}
    for box in form.select("input[name], textarea[name]"):
        data[box["name"]] = box.get("value", box.text)
    for select in form.select("select[name]"):
        chosen = select.select_one("option[selected]")
        data[select["name"]] = chosen["value"] if chosen else ""
    return data


class Integrated(Seeded):
    def setUp(self):
        super().setUp()
        cache.clear()  # Frontroom counts the forms from one address.
        with self.settings(DEBUG=True, PASSWORD_HASHERS=FAST_HASH):
            call_command("seed_integration", verbosity=0)
        self.north_manager.refresh_from_db()  # Now they may use Backroom.
        self.south_manager.refresh_from_db()
        self.spare = Slot.objects.get(machine=self.north.machine, starts_at__gt=self.north.starts_at)

    def visitor(self, user=None):
        """With the check for forged requests on, as for a browser."""
        client = Client(enforce_csrf_checks=True)
        if user:
            client.force_login(user)
        return client

    def reserve_address(self, slot=None):
        return reverse("admin:bookings_slot_action", args=["object", "reserve_for_member", (slot or self.north).pk])

    def cancel_address(self, reservation):
        return reverse("admin:bookings_reservation_action", args=["object", "cancel_it", reservation.pk])

    def token(self, client):
        """From any page of Backroom, as the button on the page of a slot has it."""
        page = client.get("/data/")
        return BeautifulSoup(page.content, "html.parser").select_one("[name=csrfmiddlewaretoken]")["value"]

    def open_staff(self, client, slot=None):
        """Presses the button on the page of a slot. Returns the filled-in form."""
        response = client.post(self.reserve_address(slot), {"csrfmiddlewaretoken": self.token(client)})
        return fields(response, RESERVE_FORM)

    def open_member(self, client):
        return fields(client.get("/"), MEMBER_FORM)

    def staff_sends(self, client, form, opened_from=None, **changes):
        return client.post(self.reserve_address(opened_from), {**form, "member": self.ada.pk, **changes})

    def member_sends(self, client, form, **changes):
        return client.post("/", {**form, "slot": self.north.pk, **changes})

    def assertOneWinner(self, member, acting_user):
        reservation = Reservation.objects.get()
        self.assertEqual((reservation.member, reservation.acting_user), (member, acting_user))
        self.assertEqual(SlotClaim.objects.get().reservation, reservation)
