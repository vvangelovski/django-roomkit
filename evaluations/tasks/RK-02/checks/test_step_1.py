"""Request 1: a project description for some categories of equipment."""

import uuid

from django.core.management import call_command
from django.test import Client, SimpleTestCase, TestCase, TransactionTestCase

from bookings import services
from bookings.models import Machine, Reservation, Submission

from .world import BASELINE, World, empty_database, go_to, has_to_work, old_reservation, upgrade


class DescriptionTests(World, TestCase):
    def test_equipment_of_the_category_needs_a_description(self):
        self.require_project()
        slot = self.slot()
        for text in ({}, {"project": ""}, {"project": "  \n "}):
            with self.subTest(text):
                self.assertRefused("ProjectMissing", slot, **text)
        reservation = self.reserve(slot, project="A bowl of beech")
        reservation.refresh_from_db()
        self.assertEqual(reservation.project, "A bowl of beech")
        self.assertActive(reservation)

    def test_a_manager_cannot_waive_it(self):
        self.require_project()
        slot = self.slot()
        self.assertRefused("ProjectMissing", slot, actor=self.manager)
        self.assertActive(self.reserve(slot, actor=self.manager, project="A bowl"))

    def test_other_equipment_works_as_before(self):
        self.require_project()
        plain, relaxed = (Machine.objects.create(workshop=self.workshop, name=name) for name in ("Plain", "Relaxed"))
        self.require_project(relaxed, needed=False)
        for machine in (plain, relaxed):
            with self.subTest(machine.name):
                self.qualify(self.member, machine)
                reservation = self.reserve(self.slot(machine=machine))
                self.assertActive(reservation)
                self.assertEqual(reservation.project, "")

    def test_a_reservation_stays_when_its_category_starts_to_need_one(self):
        reservation = self.reserve(self.slot(), note="kept")
        self.require_project()
        self.assertActive(reservation)
        self.assertEqual((reservation.project, reservation.note), ("", "kept"))
        self.assertCanBeCancelled(reservation)

    def test_a_form_from_before_returns_its_reservation(self):
        slot, key = self.slot(), uuid.uuid4()
        reservation = self.reserve(slot, submission_id=key, note="kept")
        # What the code before this request stored.
        Submission.objects.filter(key=key).update(payload={"slot": slot.pk, "member": self.member.pk, "note": "kept"})
        for needed in (False, True):
            with self.subTest(needs_project=needed):
                self.require_project(needed=needed)
                self.assertEqual(self.reserve(slot, submission_id=key, note="kept").pk, reservation.pk)

    def test_the_description_is_part_of_the_form(self):
        self.require_project()
        slot, key = self.slot(), uuid.uuid4()
        reservation = self.reserve(slot, submission_id=key, project="A bowl")
        self.assertEqual(self.reserve(slot, submission_id=key, project="A bowl").pk, reservation.pk)
        self.assertRefused("SubmissionReused", slot, submission_id=key, project="A chair")

    def test_both_pages_ask_for_it_and_keep_what_was_typed(self):
        self.require_project()
        for user, address, more in ((self.member, "/reserve/", {}), (self.manager, "/staff/reserve/", {"member": self.member.pk})):
            with self.subTest(address):
                slot = self.slot(24 + Reservation.objects.count())
                refused = self.post(user, address, slot, note="quokka", project=" ", **more)
                self.assertEqual(refused.status_code, 200)
                self.assertContains(refused, "quokka")
                self.assertContains(refused, 'name="project"')
                self.assertFalse(Reservation.objects.filter(slot=slot).exists())
                self.assertEqual(self.post(user, address, slot, project="A bowl", **more).status_code, 302)
                self.assertEqual(Reservation.objects.get(slot=slot).project, "A bowl")

    def test_openings_do_not_show_it(self):
        self.require_project()
        self.reserve(self.slot(), project="Quokkabowl")
        for user in (None, self.other, self.member, self.manager):
            client = Client()
            if user:
                client.force_login(user)
            self.assertNotContains(client.get("/"), "Quokkabowl")


class MigrationTests(SimpleTestCase):
    databases = {"default"}

    def test_every_change_of_a_model_has_a_migration(self):
        try:
            call_command("makemigrations", check=True, dry_run=True, verbosity=0)
        except SystemExit:
            self.fail("makemigrations would still make one")


class UpgradeTests(TransactionTestCase):
    def test_the_first_database_can_be_upgraded(self):
        with empty_database():
            pk = old_reservation(go_to([BASELINE]))
            upgrade()
            reservation = Reservation.objects.get(pk=pk)
            self.assertEqual((reservation.status, reservation.note, reservation.project), ("confirmed", "kept", ""))
            self.assertEqual(reservation.claim.slot_id, reservation.slot_id)
            with has_to_work("cancel"):
                self.assertEqual(services.cancel(actor=reservation.member, reservation_id=pk).status, "cancelled")
