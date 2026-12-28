"""What happens at the same moment. Only PostgreSQL can show it: SQLite has no row locks."""

import uuid

from django.test import TransactionTestCase

from bookings.models import Reservation, SlotClaim

from .base import Seeded
from .racing import Racing, needs_row_locks


@needs_row_locks
class RaceTests(Racing, Seeded, TransactionTestCase):
    def test_mr_02_staff_and_a_member_race_for_the_last_slot(self):
        staff, member = self.client_of(self.north_manager), self.client_of(self.ben)
        responses = self.race(lambda: self.post_staff(staff), lambda: self.post_member(member))
        self.assertEqual(sorted(response.status_code for response in responses), [200, 302])
        [loser] = [response for response in responses if response.status_code == 200]
        self.assertContains(loser, "just been taken")
        self.assertEqual(SlotClaim.objects.get().reservation, Reservation.objects.get())

    def test_mr_05_a_double_click_reserves_once(self):
        intent = uuid.uuid4()
        clients = [self.client_of(self.ada), self.client_of(self.ada)]
        responses = self.race(*[lambda c=c: self.post_member(c, submission_id=intent) for c in clients])
        self.assertEqual([response.status_code for response in responses], [302, 302])
        self.assertEqual(Reservation.objects.count(), 1)
