"""What happens at the same moment. Only PostgreSQL can show it: SQLite has no row locks."""

import threading
import time
import uuid
from unittest import skipUnless

from django.db import connection, connections, transaction
from django.test import Client, TransactionTestCase

from bookings.models import Reservation, Slot, SlotClaim

from .base import Seeded


@skipUnless(connection.vendor == "postgresql", "row locks need PostgreSQL: set MAKERROOM_DATABASE=postgres")
class RaceTests(Seeded, TransactionTestCase):
    def race(self, *requests):
        """Holds the slot until every request waits for it in the database, and then lets them go at once."""
        responses, failures = {}, []

        def send(name, request):
            try:
                responses[name] = request()
            except Exception as error:
                failures.append(error)
            finally:
                connections.close_all()

        threads = [threading.Thread(target=send, args=item) for item in enumerate(requests)]
        with transaction.atomic():
            Slot.objects.select_for_update().get(pk=self.north.pk)
            for thread in threads:
                thread.start()
            self.wait_until_blocked(len(threads))
        for thread in threads:
            thread.join(timeout=10)
        self.assertEqual(failures, [])
        self.assertEqual(len(responses), len(threads))
        return [responses[position] for position in range(len(threads))]

    def wait_until_blocked(self, expected):
        deadline = time.monotonic() + 10
        blocked = 0
        while time.monotonic() < deadline:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT count(*) FROM pg_locks l JOIN pg_stat_activity a USING (pid)"
                    " WHERE NOT l.granted AND a.datname = current_database()"
                )
                blocked = cursor.fetchone()[0]
            if blocked == expected:
                return
            time.sleep(0.02)
        self.fail(f"{blocked} of {expected} requests waited for the slot")

    def client_of(self, user):
        client = Client()
        client.force_login(user)
        return client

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
