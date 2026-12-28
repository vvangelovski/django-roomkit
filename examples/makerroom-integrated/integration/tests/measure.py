"""Counts what one request costs. It isn't a test, so the name keeps it out of the ordinary run:

    python manage.py test integration.tests.measure
    python manage.py test integration.tests.measure --settings integration.settings_engineroom

Savepoints are counted apart. Everything runs twice, and only the second time counts, when Django and Wagtail have
filled their caches.
"""

import datetime
from unittest import mock

from bs4 import BeautifulSoup
from django.conf import settings
from django.db import connection
from django.forms import BaseForm
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from bookings import services
from bookings.models import Reservation, Slot, SlotClaim

from .base import Integrated

BEFORE = "SAVEPOINT", "RELEASE", "ROLLBACK"


class Cost:
    """Queries, savepoints, how often a form was validated, and calls of the service."""

    def __enter__(self):
        self.validations, original = 0, BaseForm.full_clean

        def full_clean(form):
            self.validations += 1
            return original(form)

        self.patches = [
            mock.patch.object(BaseForm, "full_clean", full_clean),
            mock.patch.object(services, "reserve", wraps=services.reserve),
        ]
        _, self.service = [patch.start() for patch in self.patches]
        self.queries = CaptureQueriesContext(connection).__enter__()
        return self

    def __exit__(self, *error):
        self.queries.__exit__(*error)
        for patch in self.patches:
            patch.stop()
        statements = [query["sql"] for query in self.queries.captured_queries]
        self.savepoints = sum(sql.startswith(BEFORE) for sql in statements)
        self.total = len(statements) - self.savepoints

    def __str__(self):
        return (f"{self.total:>4} queries {self.savepoints:>3} savepoints {self.validations:>2} validations"
                f" {self.service.call_count:>2} service calls")


class Measure(Integrated, TestCase):
    def setUp(self):
        super().setUp()
        self.staff, self.member = self.visitor(self.north_manager), self.visitor(self.ben)

    def by_staff(self, form, **changes):
        return self.staff_sends(self.staff, form, **changes)

    def by_member(self, form, **changes):
        return self.member_sends(self.member, form, **changes)

    def test_writes(self):
        print(f"\n{settings.RESERVE_THROUGH}, {connection.vendor}")
        ways = [("Backroom", lambda: self.open_staff(self.staff), self.by_staff),
                ("website", lambda: self.open_member(self.member), self.by_member)]
        scenarios = [self.success, self.replay, self.too_long, self.not_qualified, self.occupied]
        for name, open_form, send in ways:
            for scenario in scenarios:
                for _ in range(2):
                    SlotClaim.objects.all().delete()
                    Reservation.objects.all().delete()
                    cost = scenario(open_form(), send)
                print(f"{name:<9} {scenario.__name__:<14}{cost}")

    def measure(self, send, form, status, stored, **changes):
        with Cost() as cost:
            response = send(form, **changes)
        self.assertEqual((response.status_code, Reservation.objects.count()), (status, stored))
        return cost

    def success(self, form, send):
        return self.measure(send, form, 302, 1)

    def replay(self, form, send):
        send(form)
        return self.measure(send, form, 302, 1)

    def too_long(self, form, send):
        return self.measure(send, form, 422, 0, note="x" * 201)

    def not_qualified(self, form, send):
        for person in (self.ada, self.ben):
            person.memberships.get().qualifications.update(valid_until=self.north.starts_at)
        cost = self.measure(send, form, 422, 0)
        for person in (self.ada, self.ben):
            person.memberships.get().qualifications.update(valid_until=self.spare.ends_at)
        return cost

    def occupied(self, form, send):
        services.reserve(actor=self.ada, member=self.ada, slot_id=self.north.pk,
                         submission_id="00000000-0000-4000-8000-000000000000")
        return self.measure(send, form, 422, 1)

    def test_lists(self):
        self.spare.delete()
        for size in (1, 10, 50):
            for hour in range(Slot.objects.filter(machine=self.north.machine).count(), size):
                start = self.north.starts_at + datetime.timedelta(days=hour)
                Slot.objects.create(machine=self.north.machine, starts_at=start, published=True,
                                    ends_at=start + datetime.timedelta(hours=1))
            self.list_pages(size)
            self.list_calls(size)

    def list_pages(self, size):
        """The pages people see. Both ways have the same ones: neither page asks Engineroom."""
        address = reverse("admin:bookings_slot_changelist")
        for _ in range(2):
            with Cost() as backroom:
                staff_page = self.staff.get(address)
            with Cost() as website:
                member_page = self.member.get("/")
        self.assertEqual(len(staff_page.context["cl"].result_list), size)
        shown = BeautifulSoup(member_page.content, "html.parser").select("[data-live] li")
        self.assertEqual(len(shown), size + 1)  # And that of the south.
        print(f"{size:>3} slots, Backroom's page {backroom.total}, website's page {website.total}")

    def list_calls(self, size):
        """The same facts about the same slots, with whether this manager may reserve them."""
        with Cost() as cost:
            if settings.RESERVE_THROUGH == "integration.engineroom_way":
                from integration.engineroom_way import context
                from integration.operations import backroom

                page = backroom.list(context(self.north_manager, "north"), page_size=50)
                found = [(record.fields["starts_at"], record.fields["ends_at"], record.fields["taken"],
                          bool(record.operations)) for record in page]
            else:
                slots = Slot.objects.bookable().managed_by(self.north_manager).filter(
                    machine__workshop__slug="north").select_related("claim")
                found = [(slot.starts_at, slot.ends_at, slot.taken, True) for slot in slots]
        self.assertEqual(len(found), size)
        self.assertTrue(all(may_reserve and not taken for _, _, taken, may_reserve in found))
        print(f"{size:>3} slots, only the data {cost.total}")
