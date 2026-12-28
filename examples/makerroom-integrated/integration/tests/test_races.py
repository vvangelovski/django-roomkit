"""Backroom against the website, at the same moment and through their addresses. Only PostgreSQL can show it."""

from django.test import TransactionTestCase

from bookings.models import Reservation, Slot, SlotClaim
from bookings.tests.racing import Call, Racing, needs_row_locks

from .base import Integrated


@needs_row_locks
class RaceTests(Racing, Integrated, TransactionTestCase):
    serialized_rollback = True  # Wagtail's first page comes from a migration.

    def test_mr_02_backroom_and_the_website_race_for_one_slot(self):
        staff, member = self.visitor(self.north_manager), self.visitor(self.ben)
        staff_form, member_form = self.open_staff(staff), self.open_member(member)
        by_staff, by_member = self.race(
            lambda: self.staff_sends(staff, staff_form, note="From Backroom"),
            lambda: self.member_sends(member, member_form, note="From the website"),
        )
        self.assertEqual(sorted([by_staff.status_code, by_member.status_code]), [302, 422])
        if by_staff.status_code == 302:
            loser, note = by_member, "From the website"
            self.assertOneWinner(self.ada, self.north_manager)
        else:
            loser, note = by_staff, "From Backroom"
            self.assertOneWinner(self.ben, self.ben)
        self.assertContains(loser, "just been taken", status_code=422)
        self.assertContains(loser, note, status_code=422)

    def test_mr_05_one_form_twice_at_once_reserves_once(self):
        staff, member = self.visitor(self.north_manager), self.visitor(self.ben)
        cases = [
            (staff, self.open_staff(staff), self.staff_sends),
            (member, self.open_member(member), self.member_sends),
        ]
        for client, form, send in cases:
            with self.subTest(send.__name__):
                SlotClaim.objects.all().delete()
                Reservation.objects.all().delete()
                answers = self.race(lambda: send(client, form), lambda: send(client, form))
                self.assertEqual([answer.status_code for answer in answers], [302, 302])
                self.assertEqual(Reservation.objects.count(), 1)

    def test_mr_07_a_manager_who_loses_the_workshop_while_they_wait_gets_nothing(self):
        staff = self.visitor(self.north_manager)
        form = self.open_staff(staff)
        with self.holding(Slot.objects.filter(pk=self.north.pk)):
            call = Call(lambda: self.staff_sends(staff, form))
            self.wait_until_blocked(1)
            Call(self.north_manager.managed_workshops.clear).result()
        self.assertContains(call.result(), "isn&#x27;t available", status_code=422)
        self.assertNothingStored()
