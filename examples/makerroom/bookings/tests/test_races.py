"""What happens at the same moment. Only PostgreSQL can show it: SQLite has no row locks."""

import datetime
import uuid

from django.db import transaction
from django.test import TransactionTestCase

from bookings import services
from bookings.models import Qualification, Reservation, Slot, SlotClaim, Workshop

from .base import Seeded
from .racing import Call, Racing, needs_row_locks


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


@needs_row_locks
class RevocationTests(Racing, Seeded, TransactionTestCase):
    """A manager loses the workshop while they reserve or cancel. Whichever is stored first counts."""

    def reserve_for_ada(self):
        return services.reserve(
            actor=self.north_manager, member=self.ada, slot_id=self.north.pk, submission_id=uuid.uuid4(),
        )

    def revoke(self):
        with transaction.atomic():
            self.north.machine.workshop.managers.remove(self.north_manager)

    def assertRevoked(self):
        self.assertFalse(self.north.machine.workshop.managers.filter(pk=self.north_manager.pk).exists())

    def cancel(self, reservation):
        return services.cancel(actor=self.north_manager, reservation_id=reservation.pk)

    def revoke_while_it_waits_for_the_slot(self, function):
        with self.holding(Slot.objects.filter(pk=self.north.pk)):
            call = Call(function)
            self.wait_until_blocked(1)
            Call(self.revoke).result()
        self.assertRevoked()
        return call

    def revoke_after_it_was_allowed(self, function, rows):
        """Stops the function at rows that it needs later, so that the withdrawal comes second."""
        with self.holding(rows):
            call = Call(function)
            self.wait_until_blocked(1)
            revocation = Call(self.revoke)
            self.wait_until_blocked(2)  # It has to wait, or authority could end halfway.
        result = call.result()
        revocation.result()
        self.assertRevoked()
        return result

    def test_a_manager_who_loses_the_workshop_first_cannot_cancel(self):
        reservation = self.reserve_for_ada()
        call = self.revoke_while_it_waits_for_the_slot(lambda: self.cancel(reservation))
        with self.assertRaises(services.NotAvailable):
            call.result()
        reservation.refresh_from_db()
        self.assertEqual(reservation.status, Reservation.Status.CONFIRMED)
        self.assertEqual(SlotClaim.objects.get().reservation, reservation)

    def test_a_manager_who_cancels_first_has_cancelled(self):
        reservation = self.reserve_for_ada()
        claim = SlotClaim.objects.filter(slot=self.north)
        self.revoke_after_it_was_allowed(lambda: self.cancel(reservation), claim)
        reservation.refresh_from_db()
        self.assertEqual(reservation.status, Reservation.Status.CANCELLED)
        self.assertFalse(SlotClaim.objects.exists())

    def test_a_manager_who_loses_the_workshop_first_cannot_reserve(self):
        call = self.revoke_while_it_waits_for_the_slot(self.reserve_for_ada)
        with self.assertRaises(services.NotAvailable):
            call.result()
        self.assertNothingStored()

    def test_a_manager_who_reserves_first_has_reserved(self):
        qualification = Qualification.objects.filter(membership__user=self.ada)
        reservation = self.revoke_after_it_was_allowed(self.reserve_for_ada, qualification)
        self.assertEqual(SlotClaim.objects.get().reservation, reservation)

    def test_a_member_can_cancel_while_their_manager_loses_the_workshop(self):
        reservation = self.reserve_for_ada()
        call = self.revoke_while_it_waits_for_the_slot(
            lambda: services.cancel(actor=self.ada, reservation_id=reservation.pk)
        )
        self.assertEqual(call.result().status, Reservation.Status.CANCELLED)

    def test_nobody_waits_in_a_circle(self):
        """A manager reserves one slot and cancels another, and loses the workshop, all at once."""
        reservation = self.reserve_for_ada()
        other = Slot.objects.create(
            machine=self.north.machine, starts_at=self.north.ends_at, published=True,
            ends_at=self.north.ends_at + datetime.timedelta(hours=1),
        )
        managers = Workshop.managers.through.objects.filter(user=self.north_manager)
        with self.holding(managers):
            calls = [
                Call(lambda: self.cancel(reservation)),
                Call(lambda: services.reserve(
                    actor=self.north_manager, member=self.ben, slot_id=other.pk, submission_id=uuid.uuid4(),
                )),
                Call(self.revoke),
            ]
            self.wait_until_blocked(3)
        for call in calls:
            try:
                call.result()  # A deadlock would be an OperationalError.
            except services.NotAvailable:
                pass
        self.assertRevoked()
        confirmed = Reservation.objects.filter(status=Reservation.Status.CONFIRMED)
        self.assertCountEqual(confirmed, [claim.reservation for claim in SlotClaim.objects.all()])
