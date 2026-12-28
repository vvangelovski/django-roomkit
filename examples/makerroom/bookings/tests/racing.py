"""Lets several requests or calls wait for the same row, each on a connection of its own.

It never guesses with a pause: it goes on when PostgreSQL says that they wait, or fails after ten seconds.
"""

import threading
import time
from contextlib import contextmanager
from unittest import skipUnless

from django.db import connection, connections, transaction
from django.test import Client

from bookings.models import Slot

LIMIT = 10
needs_row_locks = skipUnless(
    connection.vendor == "postgresql", "row locks need PostgreSQL: set MAKERROOM_DATABASE=postgres",
)


class Call(threading.Thread):
    """Runs a function on a connection of its own, and keeps what it returned or raised."""

    def __init__(self, function):
        super().__init__(daemon=True)
        self.function, self.returned, self.raised = function, None, None
        self.start()

    def run(self):
        try:
            self.returned = self.function()
        except Exception as error:
            self.raised = error
        finally:
            connections.close_all()

    def result(self):
        """What it returned. If it raised something, this raises it again."""
        self.join(timeout=LIMIT)
        if self.is_alive():
            raise AssertionError("It still hasn't finished.")
        if self.raised:
            raise self.raised
        return self.returned


class Racing:
    """For a TransactionTestCase with the seeded workshops."""

    @contextmanager
    def holding(self, rows):
        """Keeps the rows locked until the end of the block."""
        with transaction.atomic():
            self.assertTrue(list(rows.select_for_update(of=("self",))))
            yield

    def race(self, *requests):
        """Holds the slot until every request waits for it in the database, and then lets them go at once."""
        with self.holding(Slot.objects.filter(pk=self.north.pk)):
            calls = [Call(request) for request in requests]
            self.wait_until_blocked(len(calls))
        return [call.result() for call in calls]

    def wait_until_blocked(self, expected):
        deadline = time.monotonic() + LIMIT
        blocked = 0
        while time.monotonic() < deadline:
            with connection.cursor() as cursor:
                # PostgreSQL shows a transaction the same list of connections each time, unless it's told to look again.
                cursor.execute("SELECT pg_stat_clear_snapshot()")
                cursor.execute(
                    "SELECT count(DISTINCT l.pid) FROM pg_locks l JOIN pg_stat_activity a USING (pid)"
                    " WHERE NOT l.granted AND a.datname = current_database()"
                )
                blocked = cursor.fetchone()[0]
            if blocked == expected:
                return
            time.sleep(0.02)
        self.fail(f"{blocked} of {expected} waited for a lock")

    def client_of(self, user):
        client = Client()
        client.force_login(user)
        return client
