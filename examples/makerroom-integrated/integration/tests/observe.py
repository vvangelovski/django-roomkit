"""Writes down what a person sees and what is stored, for the same steps on both pages. It isn't a test, so the name keeps it
out of the ordinary run:

    python manage.py test integration.tests.observe
    python manage.py test integration.tests.observe --settings integration.settings_engineroom

Each line that begins with OBSERVED is JSON, without numbers or keys that differ between two runs. The two ways have to give the same
lines, and compatibility/probes/two_ways/run.py compares them. What's right or wrong is for the ordinary tests to say.
"""

import json
import re

from bs4 import BeautifulSoup
from django.test import Client, TestCase
from django.urls import reverse

from bookings import services
from bookings.models import Reservation, Slot, SlotClaim, Submission

from .base import MEMBER_FORM, RESERVE_FORM, Integrated, fields

HIDDEN = {"csrfmiddlewaretoken", "submission_id"}  # New for each form.
UUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")


class Observe(Integrated, TestCase):
    def setUp(self):
        super().setUp()
        self.names = {str(slot.pk): name for name, slot in (("north", self.north), ("spare", self.spare), ("south", self.south))}
        self.people = {person.pk: person.username for person in (self.ada, self.ben, self.cleo, self.north_manager, self.south_manager)}

    def steps(self, page):
        """What each does before the form is sent, and what it changes in it."""
        someone_else = {"member": self.ben.pk} if page == "Backroom" else {}
        return {
            "works": (None, {"note": "Glue"}),
            "note too long": (None, {"note": "x" * 201}),
            "no usable id": (None, {"submission_id": "x"}),
            "slot is taken": (self.take, {"note": "Mine"}),
            "not qualified": (None, {"member": self.cleo.pk} if page == "Backroom" else "cleo"),
            "slot of another workshop": (None, {"slot": self.south.pk}),
            "slot isn't published any more": (self.unpublish, {}),
            "somebody of another workshop": (None, {"member": self.south_manager.pk}),
            "lost the workshop since": (self.north_manager.managed_workshops.clear, {}),
            "sent twice": ("again", {}),
            "sent again with another note": ("again", {"note": "changed"}),
            "sent again for somebody else or another slot": ("again", {**someone_else, "slot": self.spare.pk}),
        }

    def take(self):
        services.reserve(actor=self.ada, member=self.ada, slot_id=self.north.pk, submission_id="00000000-0000-4000-8000-000000000000")

    def unpublish(self):
        Slot.objects.filter(pk=self.north.pk).update(published=False)

    def test_what_happens(self):
        for page in ("Backroom", "website"):
            for name in self.steps(page):
                with self.subTest(page=page, step=name):
                    self.start_over()
                    before, changes = self.steps(page)[name]
                    user = self.north_manager if page == "Backroom" else self.ben
                    if changes == "cleo":
                        user, changes = self.cleo, {}
                    client = self.visitor(user)
                    form = self.open_staff(client) if page == "Backroom" else self.open_member(client)
                    send = self.staff_sends if page == "Backroom" else self.member_sends
                    if before == "again":
                        self.assertEqual(send(client, form).status_code, 302)
                    elif before:
                        before()
                    self.write(page, name, send(client, form, **changes))

    def test_who_gets_nowhere(self):
        """Without the form, because these people never get one."""
        data = {"slot": self.north.pk, "member": self.ada.pk, "note": "", "submission_id": "00000000-0000-4000-8000-000000000001"}
        for name, user in (("nobody", None), ("a member", self.ada), ("a manager of another workshop", self.south_manager)):
            client = Client()  # Without the check for forged requests, which would be what refuses them.
            if user:
                client.force_login(user)
            self.write("Backroom", f"{name} sends it", client.post(self.reserve_address(), data))
            page = client.get(reverse("admin:bookings_slot_change", args=[self.north.pk]))
            self.write("Backroom", f"{name} opens the slot", page)

    def start_over(self):
        SlotClaim.objects.all().delete()
        Submission.objects.all().delete()
        Reservation.objects.all().delete()
        Slot.objects.update(published=True)
        self.north.machine.workshop.managers.add(self.north_manager)

    def write(self, page, step, response):
        selector = RESERVE_FORM if page == "Backroom" else MEMBER_FORM
        soup = BeautifulSoup(response.content, "html.parser")
        form = soup.select_one(selector)
        address = response.get("Location")
        if address:
            for name in ("slot", "reservation"):
                address = re.sub(rf"/{name}/\d+/", f"/{name}/NUMBER/", address)
        seen = {
            "page": page, "step": step, "status": response.status_code, "goes_to": address,
            "says": " ".join(form.get_text(" ").split()) if form else None,
            "still_filled_in": self.named(fields(response, selector)) if form else None,
            "reservations": [[self.names[str(r.slot_id)], self.people[r.member_id], self.people[r.acting_user_id], r.note, r.status]
                             for r in Reservation.objects.order_by("pk")],
            "taken": sorted(self.names[str(claim.slot_id)] for claim in SlotClaim.objects.all()),
            "remembered": sorted([self.people[s.actor_id], self.people[s.payload["member"]], self.names[str(s.payload["slot"])], s.payload["note"]]
                                 for s in Submission.objects.all()),
        }
        print("\nOBSERVED " + UUID.sub("ID", json.dumps(seen, sort_keys=True)), flush=True)

    def named(self, values):
        names = {"slot": self.names, "member": {str(pk): name for pk, name in self.people.items()}}
        return {key: names.get(key, {}).get(value, value) for key, value in values.items() if key not in HIDDEN}
