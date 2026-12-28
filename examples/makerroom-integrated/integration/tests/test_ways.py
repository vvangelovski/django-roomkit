"""That the tests ran on the way they were meant to: directly to the service, or through Engineroom."""

import sys
from unittest import mock

from django.conf import settings
from django.test import TestCase

from bookings import services

from .base import Integrated

THROUGH_ENGINEROOM = settings.RESERVE_THROUGH == "integration.engineroom_way"


class WayTests(Integrated, TestCase):
    def send_both(self):
        staff, member = self.visitor(self.north_manager), self.visitor(self.ben)
        first = self.staff_sends(staff, self.open_staff(staff))
        second = self.member_sends(member, self.open_member(member), slot=self.spare.pk)
        self.assertEqual((first.status_code, second.status_code), (302, 302))

    def test_which_way_both_forms_go(self):
        if THROUGH_ENGINEROOM:
            with self.assertLogs("engineroom", "INFO") as logs:
                self.send_both()
            self.assertEqual(
                [(record.exposure, record.operation, record.decision) for record in logs.records],
                [("backroom", "slots.reserve_for_member", "ok"), ("website", "slots.reserve", "ok")],
            )
        else:
            self.send_both()
            self.assertEqual([name for name in sys.modules if name.split(".")[0] == "engineroom"], [])

    def test_a_request_cannot_choose_the_way(self):
        """Whatever it sends, the module was chosen when the project started."""
        from integration.reserving import way

        member = self.visitor(self.ben)
        form = self.open_member(member)
        self.member_sends(member, form, RESERVE_THROUGH="integration.other", way="other")
        self.assertEqual(way.__name__, settings.RESERVE_THROUGH)
        self.assertOneWinner(self.ben, self.ben)

    def test_the_service_is_called_once(self):
        with mock.patch.object(services, "reserve", wraps=services.reserve) as reserve:
            self.send_both()
        self.assertEqual(reserve.call_count, 2)

    def test_a_crash_is_not_a_refusal(self):
        staff, member = self.visitor(self.north_manager), self.visitor(self.ben)
        staff_form, member_form = self.open_staff(staff), self.open_member(member)
        for send, client, form in [(self.staff_sends, staff, staff_form), (self.member_sends, member, member_form)]:
            with self.subTest(send.__name__), mock.patch.object(services, "reserve", side_effect=RuntimeError), \
                 self.assertRaises(RuntimeError):
                send(client, form)
        self.assertNothingStored()
