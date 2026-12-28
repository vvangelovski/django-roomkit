import uuid

from django.test import TestCase

from bookings.models import Qualification, Reservation

from .base import Seeded


class PageTests(Seeded, TestCase):
    def test_visitors_see_openings_and_no_names(self):
        self.client.force_login(self.ada)
        self.post_member(self.client)
        self.client.logout()
        page = self.client.get("/")
        self.assertContains(page, "Taken")
        self.assertContains(page, "Open")
        self.assertNotContains(page, "ada")

    def test_times_are_those_of_the_workshop(self):
        # 08:00 UTC, in Skopje and in Lisbon.
        page = self.client.get("/")
        self.assertContains(page, "10:00")
        self.assertContains(page, "09:00")

    def test_visitors_have_to_log_in_to_reserve(self):
        for address in ("/reserve/", "/staff/reserve/"):
            with self.subTest(address):
                self.assertRedirects(self.client.post(address), f"/login/?next={address}")
        self.assertNothingStored()

    def test_mr_01_both_pages_refuse_a_qualification_that_ends_too_early(self):
        self.client.force_login(self.cleo)
        self.assertContains(self.post_member(self.client), "qualification")
        self.client.force_login(self.north_manager)
        self.assertContains(self.post_staff(self.client, member=self.cleo.pk), "qualification")
        self.assertNothingStored()

    def test_mr_02_both_pages_lead_to_one_reservation(self):
        self.client.force_login(self.north_manager)
        self.assertRedirects(self.post_staff(self.client), "/")
        self.client.force_login(self.ben)
        self.assertContains(self.post_member(self.client), "just been taken")
        reservation = Reservation.objects.get()
        self.assertEqual((reservation.member, reservation.acting_user), (self.ada, self.north_manager))

    def test_mr_03_the_member_is_who_is_logged_in(self):
        self.client.force_login(self.ada)
        self.assertRedirects(self.post_member(self.client, member=self.ben.pk, acting_user=self.ben.pk), "/")
        self.assertEqual(Reservation.objects.get().member, self.ada)

    def test_mr_03_members_have_no_staff_page(self):
        self.client.force_login(self.ada)
        self.assertEqual(self.post_staff(self.client, member=self.ben.pk).status_code, 403)
        self.assertNothingStored()

    def test_mr_04_a_manager_neither_sees_nor_reserves_elsewhere(self):
        self.client.force_login(self.south_manager)
        page = self.client.get("/staff/reserve/")
        self.assertNotContains(page, "Laser cutter")
        self.assertNotContains(page, "cleo")
        response = self.post_staff(self.client)
        self.assertEqual(response.status_code, 200)
        self.assertIn("slot", response.context["form"].errors)
        self.assertNothingStored()

    def test_mr_05_sending_the_form_twice_reserves_once(self):
        self.client.force_login(self.ada)
        intent = uuid.uuid4()
        for _ in range(2):
            self.assertRedirects(self.post_member(self.client, submission_id=intent), "/")
        self.assertEqual(Reservation.objects.count(), 1)

    def test_mr_05_a_retry_after_losing_the_workshop_shows_nothing(self):
        self.client.force_login(self.north_manager)
        intent = uuid.uuid4()
        self.assertRedirects(self.post_staff(self.client, submission_id=intent), "/")
        self.north_manager.managed_workshops.clear()
        self.assertEqual(self.post_staff(self.client, submission_id=intent).status_code, 403)
        # With another workshop, the page is still theirs, and the record isn't.
        self.north_manager.managed_workshops.add(self.south.machine.workshop)
        page = self.post_staff(self.client, submission_id=intent)
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, "Laser cutter")
        self.assertNotContains(page, "ada")
        self.assertEqual(Reservation.objects.count(), 1)

    def test_mr_06_an_old_page_loses_and_keeps_what_was_typed(self):
        self.client.force_login(self.ben)
        self.assertContains(self.client.get("/reserve/"), "Laser cutter")
        other = self.client_class()
        other.force_login(self.ada)
        self.post_member(other)
        page = self.post_member(self.client, note="Bring 3 mm plywood")
        self.assertContains(page, "just been taken")
        self.assertContains(page, "Bring 3 mm plywood")
        self.assertEqual(Reservation.objects.get().member, self.ada)

    def test_cancelling_needs_a_post_and_the_right_person(self):
        self.client.force_login(self.ada)
        self.post_member(self.client)
        address = f"/reservations/{Reservation.objects.get().pk}/cancel/"
        self.assertEqual(self.client.get(address).status_code, 405)
        self.client.force_login(self.ben)
        self.assertEqual(self.client.post(address).status_code, 404)
        self.client.force_login(self.ada)
        self.assertRedirects(self.client.post(address), "/")
        self.assertEqual(Reservation.objects.get().status, Reservation.Status.CANCELLED)


class SeedTests(Seeded, TestCase):
    def test_a_second_run_changes_nothing(self):
        from django.contrib.auth import get_user_model
        from django.core.management import call_command

        def stored():
            return list(get_user_model().objects.values()), list(Qualification.objects.values())

        before = stored()
        with self.settings(DEBUG=True):
            call_command("seed", verbosity=0)
        self.assertEqual(stored(), before)

    def test_refuses_to_run_without_debug(self):
        from django.core.management import CommandError, call_command

        with self.settings(DEBUG=False), self.assertRaises(CommandError):
            call_command("seed", verbosity=0)
