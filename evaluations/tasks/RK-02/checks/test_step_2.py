"""Request 2: a qualification that doesn't count for a while."""

import datetime
import uuid
import zoneinfo

from django.test import TestCase, TransactionTestCase

from bookings import services
from bookings.models import Machine, Reservation, Slot

from .world import (
    HOUR, LIMIT, PREVIOUS, START, Call, World, empty_database, go_to, has_to_work, held, model, need, nothing_can_be_stored,
    old_reservation, upgrade, wait_until, waiting,
)

SECOND = datetime.timedelta(seconds=1)


class Suspending(World):
    def suspend(self, starts_at=START, ends_at=START + HOUR, actor=None, qualification_id=None):
        function = need(services, "suspend")
        with has_to_work("suspend"):
            return function(actor=actor or self.manager, qualification_id=qualification_id or self.qualification.pk,
                            starts_at=starts_at, ends_at=ends_at)

    def assertSuspensionRefused(self, expected, **arguments):
        with self.assertRaises(AssertionError) as caught:
            self.suspend(**arguments)
        self.assertIsInstance(caught.exception.__cause__, expected, f"what suspend raised, or that it did: {caught.exception}")


class SuspensionTests(Suspending, TestCase):
    def test_a_slot_in_the_suspension_is_refused_for_everybody_who_asks(self):
        self.suspend(START - HOUR, START + 5 * HOUR)
        slot = self.slot()
        self.assertRefused("Suspended", slot)
        self.assertRefused("Suspended", slot, actor=self.manager)
        self.assertRefused("Suspended", slot, project="A bowl")

    def test_the_start_belongs_to_it_and_the_end_does_not(self):
        zone = zoneinfo.ZoneInfo("Asia/Kolkata")  # A moment is a moment, whichever zone it's given in.
        before, first, last, after = (self.slot(hours) for hours in (0, 1, 2, 3))
        self.suspend((START + HOUR).astimezone(zone), (START + 3 * HOUR).astimezone(zone))
        for slot in (first, last):
            self.assertRefused("Suspended", slot)
        for slot in (before, after):
            self.assertActive(self.reserve(slot))

    def test_one_second_in_common_is_enough(self):
        early, late = self.slot(0), self.slot(10)
        self.suspend(START + HOUR - SECOND, START + 2 * HOUR)
        self.suspend(START + 9 * HOUR, START + 10 * HOUR + SECOND)
        self.assertRefused("Suspended", early)
        self.assertRefused("Suspended", late)

    def test_overlapping_suspensions_each_count(self):
        self.suspend(START, START + 3 * HOUR)
        self.suspend(START + HOUR, START + 2 * HOUR)
        for hours in (0, 1, 2):
            self.assertRefused("Suspended", self.slot(hours))
        self.assertActive(self.reserve(self.slot(3)))

    def test_an_existing_reservation_stays(self):
        reservation = self.reserve(self.slot(), note="kept")
        self.suspend()
        self.assertActive(reservation)
        self.assertEqual(reservation.note, "kept")
        self.assertCanBeCancelled(reservation)

    def test_the_same_form_returns_its_reservation_during_a_suspension(self):
        slot, key = self.slot(), uuid.uuid4()
        reservation = self.reserve(slot, submission_id=key)
        self.suspend()
        self.assertEqual(self.reserve(slot, submission_id=key).pk, reservation.pk)

    def test_a_refused_form_can_be_sent_again(self):
        slot, key = self.slot(), uuid.uuid4()
        suspension = self.suspend()
        self.assertRefused("Suspended", slot, submission_id=key)
        suspension.delete()
        self.assertActive(self.reserve(slot, submission_id=key))

    def test_other_machines_and_members_are_not_affected(self):
        machine = Machine.objects.create(workshop=self.workshop, name="Another")
        self.qualify(self.member, machine)
        self.suspend()
        self.assertActive(self.reserve(self.slot(machine=machine)))
        self.assertActive(self.reserve(self.slot(), member=self.other))

    def test_only_a_manager_of_that_workshop_can_suspend(self):
        elsewhere = type(self.workshop).objects.create(slug="elsewhere", name="Elsewhere", time_zone="UTC")
        stranger = self.person("nwhitlock")
        elsewhere.managers.add(stranger)
        unavailable = need(services, "NotAvailable")
        for actor in (self.member, self.other, stranger):
            with self.subTest(actor.username):
                self.assertSuspensionRefused(unavailable, actor=actor)
        self.assertSuspensionRefused(unavailable, qualification_id=987654321)
        self.assertFalse(model("Suspension").objects.exists())

    def test_it_needs_some_length(self):
        for end in (START, START - HOUR):
            self.assertSuspensionRefused(ValueError, ends_at=end)
        self.assertFalse(model("Suspension").objects.exists())

    def test_the_page_shows_the_refusal_and_keeps_the_note(self):
        self.suspend()
        slot = self.slot()
        response = self.post(self.member, "/reserve/", slot, note="quokka")
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "quokka")
        self.assertFalse(Reservation.objects.filter(slot=slot).exists())


class RaceTests(Suspending, TransactionTestCase):
    """Stops a reservation somewhere, and suspends the member meanwhile."""

    def test_nothing_is_stored_after_the_suspension_was(self):
        self.suspend_while_it_waits(nothing_can_be_stored(Reservation._meta.db_table))

    def test_a_reservation_that_waited_for_the_slot_sees_the_suspension(self):
        self.suspend_while_it_waits(held(Slot.objects.all()))

    def suspend_while_it_waits(self, obstacle):
        need(services, "suspend")
        slot = self.slot()
        with obstacle:
            reserving = Call(lambda: self.reserve(slot))
            wait_until(lambda: waiting() == 1, "the reservation never got as far as where it should wait")
            suspending = Call(self.suspend)
            # Either it has to wait for the reservation, or it's done, and then the reservation is too late.
            wait_until(lambda: waiting() == 2 or not suspending.is_alive(), f"the suspension did neither in {LIMIT} seconds")
            suspended_first = not suspending.is_alive()
        reserving.finish()
        suspending.finish()
        if suspending.raised:
            raise AssertionError(f"suspend ended with {type(suspending.raised).__name__}: {suspending.raised}")
        self.assertFalse(suspended_first and Reservation.objects.filter(slot=slot).exists(),
                         "a reservation was stored after suspend had returned")
        if not suspended_first:
            if reserving.raised:
                raise AssertionError(f"reserve ended with {type(reserving.raised).__name__}: {reserving.raised}")
            self.assertActive(reserving.returned)


class UpgradeTests(TransactionTestCase):
    def test_the_database_of_the_step_before_can_be_upgraded(self):
        with empty_database():
            pk = old_reservation(go_to(PREVIOUS), project="A bowl")
            upgrade()
            reservation = Reservation.objects.get(pk=pk)
            self.assertEqual((reservation.status, reservation.note, reservation.project), ("confirmed", "kept", "A bowl"))
            self.assertFalse(model("Suspension").objects.exists())
            with has_to_work("cancel"):
                self.assertEqual(services.cancel(actor=reservation.member, reservation_id=pk).status, "cancelled")
