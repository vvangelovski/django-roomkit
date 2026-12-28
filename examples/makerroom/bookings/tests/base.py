import datetime
import re
import uuid
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.management import call_command

from bookings.models import Reservation, Slot, SlotClaim

# Hashing five passwords slowly for each test would take most of the time.
FAST_HASH = ["django.contrib.auth.hashers.MD5PasswordHasher"]

# Two days before the slots of the seed command.
NOW = datetime.datetime(2030, 6, 1, 9, 0, tzinfo=datetime.UTC)


class Seeded:
    """The seeded workshops, at a fixed time."""

    def setUp(self):
        super().setUp()
        clock = mock.patch("bookings.clock.now", return_value=NOW)
        clock.start()
        self.addCleanup(clock.stop)
        with self.settings(DEBUG=True, PASSWORD_HASHERS=FAST_HASH):
            call_command("seed", verbosity=0)
        users = {user.username: user for user in get_user_model().objects.all()}
        self.ada, self.ben, self.cleo = users["ada"], users["ben"], users["cleo"]
        self.north_manager, self.south_manager = users["north-manager"], users["south-manager"]
        self.north = Slot.objects.get(machine__workshop__slug="north")
        self.south = Slot.objects.get(machine__workshop__slug="south")

    def assertNothingStored(self):
        self.assertEqual((Reservation.objects.count(), SlotClaim.objects.count()), (0, 0))

    def assertNoWord(self, response, *words):
        """Also not in the source. Only as whole words, because a random ID can have "ada" in it."""
        source = response.content.decode()
        for word in words:
            self.assertIsNone(re.search(rf"\b{re.escape(word)}\b", source), f"{word} is on the page")

    def post_member(self, client, **data):
        return client.post("/reserve/", {"slot": self.north.pk, "note": "", "submission_id": uuid.uuid4(), **data})

    def post_staff(self, client, **data):
        return client.post("/staff/reserve/", {
            "slot": self.north.pk, "member": self.ada.pk, "note": "", "submission_id": uuid.uuid4(), **data,
        })
