from unittest.mock import patch

from django.test import TestCase
from ledgerroom.django.models import Record

from bookings.models import Reservation
from integration.tests.base import Integrated


class RoomsTests(Integrated, TestCase):
    def test_history(self):
        member = self.visitor(self.ada)
        form = self.open_member(member)
        for _ in range(2):
            self.assertEqual(self.member_sends(member, form).status_code, 302)
        booking = Reservation.objects.get()
        self.assertEqual(Record.objects.count(), 1)
        staff = self.visitor(self.north_manager)
        response = staff.post(self.cancel_address(booking), {"csrfmiddlewaretoken": self.token(staff)})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(list(Record.objects.order_by("revision").values_list("revision", "kind")), [
            (1, "reservation.confirmed.v1"), (2, "reservation.cancelled.v1")
        ])
        # Same stream and event ID in another tenant must stay invisible.
        foreign = Record.objects.get(revision=1)
        foreign.pk = None
        foreign.tenant = "another-workshop"
        foreign.save(force_insert=True)
        url = "/fieldroom/v1/resources/history"
        self.assertEqual(member.get(url).status_code, 401)
        with self.settings(ROOMS_TEST_TOKENS={"Bearer a": self.ada.pk, "Bearer c": self.cleo.pk}):
            self.assertEqual(member.get(url, HTTP_AUTHORIZATION="Bearer c").json()["records"], [])
            rows = member.get(url, HTTP_AUTHORIZATION="Bearer a").json()["records"]
            self.assertEqual([row["revision"] for row in rows], ["1", "2"])
            self.assertEqual([row["values"] for row in rows], [
                {"stream": f"reservation:{booking.pk}", "kind": f"reservation.{state}.v1"}
                for state in ("confirmed", "cancelled")
            ])

    def test_append_failure_rolls_back(self):
        member = self.visitor(self.ada)
        form = self.open_member(member)
        with patch("ledgerroom.django.store.DjangoStore.append", side_effect=RuntimeError("offline")):
            with self.assertRaisesRegex(RuntimeError, "offline"):
                self.member_sends(member, form)
        self.assertNothingStored()
