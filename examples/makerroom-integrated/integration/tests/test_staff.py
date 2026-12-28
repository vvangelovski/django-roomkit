"""Backroom, with Django's test client."""

import datetime
import uuid
from unittest import mock

from django.contrib import admin
from django.test import TestCase
from django.urls import reverse

from bookings import services
from bookings.models import Qualification, Reservation, SlotClaim, Submission

from .base import RESERVE_FORM, Integrated, fields


class StaffTests(Integrated, TestCase):
    def setUp(self):
        super().setUp()
        self.staff = self.visitor(self.north_manager)

    def assertRefused(self, response, text):
        self.assertContains(response, text, status_code=422)

    def test_the_button_opens_the_form_with_that_slot(self):
        page = self.staff.get(reverse("admin:bookings_slot_change", args=[self.north.pk]))
        self.assertContains(page, "Reserve for a member")
        form = self.open_staff(self.staff)
        self.assertEqual(form["slot"], str(self.north.pk))
        self.assertNothingStored()

    def test_who_acted_and_for_whom_are_both_kept(self):
        response = self.staff_sends(self.staff, self.open_staff(self.staff), note="Glue")
        self.assertRedirects(response, reverse("admin:bookings_slot_change", args=[self.north.pk]))
        self.assertOneWinner(self.ada, self.north_manager)
        page = self.staff.get(reverse("admin:bookings_reservation_changelist"))
        self.assertContains(page, "ada")
        self.assertContains(page, "north-manager")

    def test_mr_01_a_qualification_has_to_last_until_the_exact_end(self):
        qualification = Qualification.objects.get(membership__user=self.ada)
        for seconds, status in [(-1, 422), (0, 302)]:
            with self.subTest(seconds):
                qualification.valid_until = self.north.ends_at + datetime.timedelta(seconds=seconds)
                qualification.save()
                response = self.staff_sends(self.staff, self.open_staff(self.staff))
                self.assertEqual(response.status_code, status)
                self.assertEqual(Reservation.objects.count(), int(status == 302))
                if status == 422:
                    self.assertContains(response, "qualification", status_code=422)

    def test_mr_01_a_manager_cannot_waive_it(self):
        response = self.staff_sends(self.staff, self.open_staff(self.staff), member=self.cleo.pk)
        self.assertRefused(response, "qualification")
        self.assertNothingStored()

    def test_mr_02_staff_lose_to_a_member_and_can_go_on(self):
        form = self.open_staff(self.staff)
        member = self.visitor(self.ben)
        self.assertEqual(self.member_sends(member, self.open_member(member)).status_code, 302)
        response = self.staff_sends(self.staff, form, note="Bring acrylic")
        self.assertRefused(response, "just been taken")
        self.assertOneWinner(self.ben, self.ben)
        # What they typed is still there, and is enough to take another slot.
        again = fields(response, RESERVE_FORM)
        self.assertEqual((again["note"], again["member"]), ("Bring acrylic", str(self.ada.pk)))
        response = self.staff.post(self.reserve_address(), {**again, "slot": self.spare.pk})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Reservation.objects.get(slot=self.spare).note, "Bring acrylic")

    def test_mr_04_nothing_of_another_workshop_is_shown(self):
        self.staff_sends(self.staff, self.open_staff(self.staff), note="Glue")
        south = self.visitor(self.south_manager)
        pages = [
            south.get("/data/"),
            south.get(reverse("admin:bookings_slot_changelist")),
            south.get(reverse("admin:bookings_reservation_changelist")),
            south.get(reverse("admin:backroom_search"), {"q": "ada"}),
            south.get(reverse("admin:backroom_search"), {"q": "Laser"}),
            south.post(self.reserve_address(self.south), {"csrfmiddlewaretoken": self.token(south)}),
        ]
        for page in pages:
            with self.subTest(page.request["PATH_INFO"]):
                self.assertIn(page.status_code, (200, 422))
                for secret in ("Laser cutter", "North", "ada", "cleo", "Glue"):
                    self.assertNoWord(page, secret)

    def test_mr_04_addresses_of_another_workshop_lead_nowhere(self):
        self.staff_sends(self.staff, self.open_staff(self.staff))
        reservation = Reservation.objects.get()
        south = self.visitor(self.south_manager)
        token = self.token(south)
        for model, pk in [("slot", self.north.pk), ("reservation", reservation.pk)]:
            for page in ("change", "history", "delete"):
                with self.subTest(model=model, page=page):
                    response = south.get(reverse(f"admin:bookings_{model}_{page}", args=[pk]), follow=True)
                    self.assertNotContains(response, "Laser cutter", status_code=response.status_code)
                    self.assertNoWord(response, "ada")
        for address in (self.reserve_address(), self.cancel_address(reservation)):
            response = south.post(address, {"csrfmiddlewaretoken": token}, follow=True)
            self.assertNotContains(response, "Laser cutter", status_code=response.status_code)
        reservation.refresh_from_db()
        self.assertEqual(reservation.status, Reservation.Status.CONFIRMED)

    def test_mr_04_ids_of_another_workshop_in_the_form_are_refused(self):
        south = self.visitor(self.south_manager)
        form = self.open_staff(south, self.south)
        for changes in ({"slot": self.north.pk}, {"member": self.ada.pk, "slot": self.south.pk}):
            with self.subTest(changes):
                response = self.staff_sends(south, form, self.south, **changes)
                self.assertRefused(response, "Select a valid choice")
                self.assertNotContains(response, "Laser cutter", status_code=422)
        self.assertNothingStored()

    def test_mr_04_somebody_with_two_workshops_doesnt_mix_them(self):
        self.south.machine.workshop.managers.add(self.north_manager)
        page = self.open_staff(self.staff, self.south)
        response = self.staff_sends(self.staff, page, self.south)
        self.assertRefused(response, "Select a valid choice")
        self.assertNotContains(response, "Laser cutter", status_code=422)

    def test_members_and_strangers_have_no_way_in(self):
        for user in (None, self.ada):
            with self.subTest(user):
                client = self.client_class()
                if user:
                    client.force_login(user)
                self.assertEqual(client.post(self.reserve_address()).status_code, 302)
                self.assertNotContains(client.get("/data/", follow=True), "Laser cutter")
        self.assertNothingStored()

    def test_mr_05_sending_it_again_gives_the_first_outcome(self):
        form = self.open_staff(self.staff)
        for _ in range(2):
            self.assertEqual(self.staff_sends(self.staff, form).status_code, 302)
        self.assertOneWinner(self.ada, self.north_manager)

    def test_mr_05_other_content_under_the_same_id_is_refused(self):
        form = self.open_staff(self.staff)
        self.staff_sends(self.staff, form)
        for changes in ({"member": self.ben.pk}, {"note": "changed"}, {"slot": self.spare.pk}):
            with self.subTest(changes):
                self.assertRefused(self.staff_sends(self.staff, form, **changes), "sent before")
        self.assertOneWinner(self.ada, self.north_manager)

    def test_mr_05_a_manager_who_lost_the_workshop_learns_nothing(self):
        form = self.open_staff(self.staff)
        sent = self.staff_sends(self.staff, form)
        self.assertContains(self.staff.get(sent["Location"]), "Laser cutter")  # Also takes the message away.
        self.north_manager.managed_workshops.clear()
        response = self.staff.post(self.reserve_address(), {**form, "member": self.ada.pk}, follow=True)
        self.assertNotContains(response, "Laser cutter")
        self.assertNoWord(response, "ada")
        self.assertEqual(Reservation.objects.count(), 1)

    def test_mr_07_with_another_workshop_the_old_reservation_is_still_out_of_reach(self):
        form = self.open_staff(self.staff)
        sent = self.staff_sends(self.staff, form, note="Glue")
        self.staff.get(sent["Location"])  # Takes the message away.
        self.north_manager.managed_workshops.set([self.south.machine.workshop])
        for opened_from in (self.north, self.south):
            with self.subTest(opened_from.machine.name):
                response = self.staff.post(
                    self.reserve_address(opened_from), {**form, "member": self.ada.pk, "note": "Glue"}, follow=True,
                )
                self.assertNotContains(response, "Laser cutter", status_code=response.status_code)
                self.assertNoWord(response, "ada")
        self.assertEqual(Reservation.objects.count(), 1)

    def test_mr_05_a_retry_after_the_slot_began_is_refused_by_the_form(self):
        """Nothing is stored twice, but they don't get their confirmation. The service would give it."""
        form = self.open_staff(self.staff)
        self.staff_sends(self.staff, form)
        with mock.patch("bookings.clock.now", return_value=self.north.starts_at):
            response = self.staff_sends(self.staff, form, self.spare)
            self.assertRefused(response, "Select a valid choice")
            again = services.reserve(
                actor=self.north_manager, member=self.ada, slot_id=self.north.pk,
                submission_id=uuid.UUID(form["submission_id"]),
            )
        self.assertEqual(again, Reservation.objects.get())

    def test_there_is_no_way_around_the_service(self):
        self.staff_sends(self.staff, self.open_staff(self.staff))
        boss = self.north_manager
        boss.is_superuser = True  # Every permission that Django knows.
        boss.save()
        client = self.client_class()
        client.force_login(boss)
        reservation = Reservation.objects.get()
        for model, pk in [("slot", self.north.pk), ("reservation", reservation.pk)]:
            with self.subTest(model):
                self.assertEqual(client.get(reverse(f"admin:bookings_{model}_add")).status_code, 403)
                self.assertEqual(client.post(reverse(f"admin:bookings_{model}_add"), {}).status_code, 403)
                address = reverse(f"admin:bookings_{model}_change", args=[pk])
                self.assertEqual(client.post(address, {"status": "cancelled", "published": ""}).status_code, 403)
                self.assertEqual(client.post(reverse(f"admin:bookings_{model}_delete", args=[pk]),
                                             {"post": "yes"}).status_code, 403)
                client.post(reverse(f"admin:bookings_{model}_changelist"),
                            {"action": "delete_selected", "_selected_action": pk, "post": "yes"})
        self.north.refresh_from_db()
        self.assertTrue(self.north.published)
        self.assertOneWinner(self.ada, self.north_manager)
        registered = {model._meta.label for model in admin.site._registry}
        self.assertTrue(registered.isdisjoint({SlotClaim._meta.label, Submission._meta.label}))

    def test_cancelling_frees_the_slot_and_keeps_the_history(self):
        self.staff_sends(self.staff, self.open_staff(self.staff))
        first = Reservation.objects.get()
        response = self.staff.post(self.cancel_address(first), {"csrfmiddlewaretoken": self.token(self.staff)})
        self.assertEqual(response.status_code, 302)
        first.refresh_from_db()
        self.assertEqual(first.status, Reservation.Status.CANCELLED)
        self.assertFalse(SlotClaim.objects.exists())
        member = self.visitor(self.ben)
        self.assertEqual(self.member_sends(member, self.open_member(member)).status_code, 302)
        self.assertEqual(SlotClaim.objects.get().reservation.member, self.ben)
        self.assertEqual(Reservation.objects.count(), 2)

    def test_a_form_without_an_id_is_only_opened(self):
        data = {"csrfmiddlewaretoken": self.token(self.staff), "slot": self.north.pk, "member": self.ada.pk}
        self.assertEqual(self.staff.post(self.reserve_address(), data).status_code, 422)
        self.assertEqual(self.staff.post(self.reserve_address(), {**data, "submission_id": "x"}).status_code, 422)
        self.assertNothingStored()
        self.assertTrue(uuid.UUID(self.open_staff(self.staff)["submission_id"]))
