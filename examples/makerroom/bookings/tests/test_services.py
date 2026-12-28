import datetime
import uuid
from unittest import mock

from django.db import IntegrityError, transaction
from django.test import TestCase

from bookings import services
from bookings.models import Qualification, Reservation, SlotClaim, Submission

from .base import Seeded


class ServiceCase(Seeded, TestCase):
    def reserve(self, actor=None, member=None, slot=None, submission_id=None, note=""):
        actor = actor or self.ada
        return services.reserve(
            actor=actor, member=member or actor, slot_id=(slot or self.north).pk,
            submission_id=submission_id or uuid.uuid4(), note=note,
        )


class EligibilityTests(ServiceCase):
    def test_mr_01_a_qualification_has_to_last_through_the_slot(self):
        qualification = Qualification.objects.get(membership__user=self.ada, machine=self.north.machine)
        for seconds, allowed in [(-1, False), (0, True)]:
            with self.subTest(seconds):
                qualification.valid_until = self.north.ends_at + datetime.timedelta(seconds=seconds)
                qualification.save()
                if allowed:
                    self.reserve()
                else:
                    with self.assertRaises(services.NotEligible):
                        self.reserve()
                    self.assertNothingStored()

    def test_mr_01_staff_cannot_waive_it(self):
        with self.assertRaises(services.NotEligible):
            self.reserve(self.north_manager, self.cleo)
        self.assertNothingStored()

    def test_mr_01_a_qualification_for_another_workshop_does_not_count(self):
        with self.assertRaises(services.NotEligible):
            self.reserve(self.ada, slot=self.south)


class ClaimTests(ServiceCase):
    def test_mr_02_a_second_reservation_is_a_conflict(self):
        self.reserve(self.ada)
        with self.assertRaises(services.SlotTaken):
            self.reserve(self.north_manager, self.ben)
        self.assertEqual(Reservation.objects.get().member, self.ada)

    def test_mr_02_the_database_refuses_a_second_claim(self):
        self.reserve(self.ada)
        other = Reservation.objects.create(slot=self.north, member=self.ben, acting_user=self.ben)
        with self.assertRaises(IntegrityError), transaction.atomic():
            SlotClaim.objects.create(slot=self.north, reservation=other)

    def test_a_failure_halfway_leaves_nothing(self):
        with mock.patch.object(Submission.objects, "create", side_effect=RuntimeError), \
             self.assertRaises(RuntimeError):
            self.reserve()
        self.assertNothingStored()

    def test_cancelling_frees_the_slot_and_keeps_the_history(self):
        first = self.reserve(self.ada)
        services.cancel(actor=self.ada, reservation_id=first.pk)
        services.cancel(actor=self.ada, reservation_id=first.pk)
        second = self.reserve(self.ben)
        first.refresh_from_db()
        self.assertEqual(first.status, Reservation.Status.CANCELLED)
        self.assertEqual(SlotClaim.objects.get().reservation, second)

    def test_only_the_member_or_their_workshops_manager_can_cancel(self):
        reservation = self.reserve(self.ada)
        for actor in (self.ben, self.south_manager):
            with self.subTest(actor.username), self.assertRaises(services.NotAvailable):
                services.cancel(actor=actor, reservation_id=reservation.pk)
        self.assertTrue(SlotClaim.objects.exists())
        services.cancel(actor=self.north_manager, reservation_id=reservation.pk)

    def test_a_past_or_unpublished_slot_is_not_available(self):
        self.north.published = False
        self.north.save()
        with self.assertRaises(services.NotAvailable):
            self.reserve()
        self.north.published = True
        self.north.save()
        with mock.patch("bookings.clock.now", return_value=self.north.starts_at), \
             self.assertRaises(services.NotAvailable):
            self.reserve()


class ScopeTests(ServiceCase):
    def test_mr_03_a_member_cannot_act_for_another(self):
        with self.assertRaises(services.NotAvailable):
            self.reserve(self.ada, self.ben)
        self.assertNothingStored()

    def test_mr_04_a_manager_cannot_act_in_another_workshop(self):
        with self.assertRaises(services.NotAvailable) as out_of_scope:
            self.reserve(self.south_manager, self.ada)
        self.north.pk = 999_999
        with self.assertRaises(services.NotAvailable) as missing:
            self.reserve(self.south_manager, self.ada)
        self.assertEqual(str(out_of_scope.exception), str(missing.exception))
        self.assertNothingStored()


class ReplayTests(ServiceCase):
    def test_mr_05_a_retry_returns_the_first_outcome(self):
        intent = uuid.uuid4()
        first = self.reserve(submission_id=intent)
        self.assertEqual(self.reserve(submission_id=intent), first)
        self.assertEqual(Reservation.objects.count(), 1)

    def test_mr_05_a_retry_after_cancelling_does_not_reserve_again(self):
        intent = uuid.uuid4()
        first = self.reserve(submission_id=intent)
        services.cancel(actor=self.ada, reservation_id=first.pk)
        self.assertEqual(self.reserve(submission_id=intent).status, Reservation.Status.CANCELLED)
        self.assertFalse(SlotClaim.objects.exists())

    def test_mr_05_the_same_id_with_another_payload_is_refused(self):
        intent = uuid.uuid4()
        self.reserve(submission_id=intent)
        with self.assertRaises(services.SubmissionReused):
            self.reserve(submission_id=intent, note="changed")
        self.assertEqual(Reservation.objects.count(), 1)

    def test_mr_05_ids_belong_to_an_actor(self):
        intent = uuid.uuid4()
        self.reserve(self.ada, submission_id=intent)
        with self.assertRaises(services.SlotTaken):
            self.reserve(self.ben, submission_id=intent)

    def test_mr_05_a_manager_who_lost_the_workshop_gets_nothing_from_a_retry(self):
        intent = uuid.uuid4()
        first = self.reserve(self.north_manager, self.ada, submission_id=intent)
        self.assertEqual(self.reserve(self.north_manager, self.ada, submission_id=intent), first)
        self.north_manager.managed_workshops.clear()
        # Also with other content: "sent before" would say that there is something.
        for note in ("", "changed"):
            with self.subTest(note=note), self.assertRaises(services.NotAvailable):
                self.reserve(self.north_manager, self.ada, submission_id=intent, note=note)
        self.assertEqual(Reservation.objects.get(), first)

    def test_mr_05_a_retry_for_oneself_still_works_after_leaving_the_workshop(self):
        intent = uuid.uuid4()
        first = self.reserve(self.ada, submission_id=intent)
        self.ada.memberships.all().delete()
        self.assertEqual(self.reserve(self.ada, submission_id=intent), first)
        self.assertEqual(Reservation.objects.count(), 1)
