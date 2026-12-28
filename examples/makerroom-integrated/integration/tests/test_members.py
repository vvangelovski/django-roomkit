"""The page of the website, with Django's test client."""

import datetime
import uuid

from bs4 import BeautifulSoup
from django.test import TestCase

from bookings.models import Membership, Qualification, Reservation, SlotClaim, Submission

from .base import MEMBER_FORM, Integrated, fields


class MemberTests(Integrated, TestCase):
    def setUp(self):
        super().setUp()
        self.member = self.visitor(self.ada)

    def test_visitors_see_openings_and_nobody_s_name(self):
        self.member_sends(self.member, self.open_member(self.member), note="Glue")
        page = self.visitor().get("/")
        self.assertContains(page, "Laser cutter")
        self.assertContains(page, "Taken")
        self.assertContains(page, "Open")
        for secret in ("ada", "Glue", "north-manager", "submission_id"):
            self.assertNoWord(page, secret)
        self.assertContains(page, "/cms/login/?next=/")

    def test_an_unpublished_slot_is_nowhere(self):
        self.north.published = False
        self.north.save()
        self.assertNotContains(self.visitor().get("/"), "03 June 2030, 10:00")
        response = self.member_sends(self.member, self.open_member(self.member))
        self.assertEqual(response.status_code, 422)
        self.assertNothingStored()

    def test_a_form_from_somebody_who_isnt_logged_in_changes_nothing(self):
        form = self.open_member(self.member)
        self.client_class().post("/", {**form, "slot": self.north.pk, "member": self.ada.pk})
        self.assertNothingStored()

    def test_only_the_list_updates_itself(self):
        """Otherwise what somebody types could be replaced."""
        self.member_sends(self.member, self.open_member(self.member))
        soup = BeautifulSoup(self.member.get("/").content, "html.parser")
        [live] = soup.select("[data-live]")
        self.assertIn("Laser cutter", live.text)
        self.assertEqual(live.select("form, input, select, textarea, button"), [])
        self.assertTrue(soup.select_one(MEMBER_FORM))

    def test_mr_01_a_qualification_has_to_last_until_the_exact_end(self):
        qualification = Qualification.objects.get(membership__user=self.ada)
        for seconds, status in [(-1, 422), (0, 302)]:
            with self.subTest(seconds):
                qualification.valid_until = self.north.ends_at + datetime.timedelta(seconds=seconds)
                qualification.save()
                response = self.member_sends(self.member, self.open_member(self.member))
                self.assertEqual(response.status_code, status)
                self.assertEqual(Reservation.objects.count(), int(status == 302))
                if status == 422:
                    self.assertContains(response, "qualification", status_code=422)

    def test_mr_02_a_member_loses_to_staff_and_is_told(self):
        form = self.open_member(self.member)
        staff = self.visitor(self.north_manager)
        opened = self.open_staff(staff)
        self.assertEqual(self.staff_sends(staff, opened, member=self.ben.pk).status_code, 302)
        response = self.member_sends(self.member, form)
        self.assertContains(response, "just been taken", status_code=422)
        self.assertNoWord(response, "ben")
        self.assertOneWinner(self.ben, self.north_manager)

    def test_mr_03_the_member_is_who_is_logged_in(self):
        response = self.member_sends(
            self.member, self.open_member(self.member),
            member=self.ben.pk, user=self.ben.pk, actor=self.ben.pk, acting_user=self.ben.pk,
        )
        self.assertEqual(response.status_code, 302)
        self.assertOneWinner(self.ada, self.ada)

    def test_mr_03_a_manager_reserves_for_themselves_here(self):
        """They could choose somebody in Backroom. A changed form on the website must not do the same."""
        machine = self.north.machine
        place = Membership.objects.create(workshop=machine.workshop, user=self.north_manager)
        Qualification.objects.create(membership=place, machine=machine, valid_until=self.north.ends_at)
        manager = self.visitor(self.north_manager)
        response = self.member_sends(manager, self.open_member(manager), member=self.ada.pk)
        self.assertEqual(response.status_code, 302)
        self.assertOneWinner(self.north_manager, self.north_manager)

    def test_mr_03_there_is_no_field_for_it(self):
        self.assertEqual(set(self.open_member(self.member)),
                         {"csrfmiddlewaretoken", "block", "slot", "note", "submission_id", "leave_empty"})

    def test_mr_04_slots_of_other_workshops_arent_offered(self):
        response = self.member_sends(self.member, self.open_member(self.member), slot=self.south.pk)
        self.assertContains(response, "Select a valid choice", status_code=422)
        self.assertNothingStored()

    def test_mr_05_sending_it_again_gives_the_first_outcome(self):
        form = self.open_member(self.member)
        addresses = {self.member_sends(self.member, form)["Location"] for _ in range(2)}
        self.assertEqual(len(addresses), 1)
        self.assertOneWinner(self.ada, self.ada)

    def test_mr_05_other_content_under_the_same_id_is_refused(self):
        form = self.open_member(self.member)
        self.member_sends(self.member, form)
        for changes in ({"note": "changed"}, {"slot": self.spare.pk}):
            with self.subTest(changes):
                response = self.member_sends(self.member, form, **changes)
                self.assertContains(response, "sent before", status_code=422)
        self.assertOneWinner(self.ada, self.ada)

    def test_mr_05_a_link_cannot_choose_the_id(self):
        chosen = str(uuid.uuid4())
        page = self.member.get("/", {"submission_id": chosen, "note": "Glue"})
        form = fields(page, MEMBER_FORM)
        self.assertNotEqual(form["submission_id"], chosen)
        self.assertEqual(form["note"], "Glue")

    def test_mr_06_an_old_page_loses_and_keeps_what_was_typed(self):
        form = self.open_member(self.member)
        other = self.visitor(self.ben)
        self.member_sends(other, self.open_member(other))
        response = self.member_sends(self.member, form, note="Bring 3 mm plywood")
        self.assertContains(response, "just been taken", status_code=422)
        self.assertOneWinner(self.ben, self.ben)
        again = fields(response, MEMBER_FORM)
        self.assertEqual(again["note"], "Bring 3 mm plywood")
        self.assertEqual(again["submission_id"], form["submission_id"])
        self.assertEqual(self.member.post("/", {**again, "slot": self.spare.pk}).status_code, 302)
        self.assertEqual(Reservation.objects.get(member=self.ada).note, "Bring 3 mm plywood")

    def test_mr_08_a_refusal_says_nothing_about_who_was_first(self):
        first = self.visitor(self.ben)
        self.member_sends(first, self.open_member(first), note="Glue")
        form = self.open_member(self.member)
        winning = str(Submission.objects.get().key)
        for changes in ({}, {"submission_id": winning}, {"slot": self.south.pk}, {"submission_id": "x"}):
            with self.subTest(changes):
                response = self.member_sends(self.member, form, **changes)
                self.assertEqual(response.status_code, 422)
                for secret in ("ben", "Glue", "north-manager", "acting_user"):
                    self.assertNoWord(response, secret)
        self.assertOneWinner(self.ben, self.ben)

    def test_a_program_that_fills_in_everything_is_refused(self):
        response = self.member_sends(self.member, self.open_member(self.member), leave_empty="x")
        self.assertEqual(response.status_code, 422)
        self.assertNothingStored()

    def test_cancelling_frees_the_slot_and_keeps_the_history(self):
        self.member_sends(self.member, self.open_member(self.member))
        first = Reservation.objects.get()
        page = self.member.get("/")
        form = BeautifulSoup(page.content, "html.parser").select_one("form[data-cancel]")
        self.assertEqual(self.visitor(self.ben).get("/").content.count(b"data-cancel"), 0)
        response = self.member.post(form["action"], fields(page, "form[data-cancel]"), follow=True)
        self.assertRedirects(response, "/")
        self.assertContains(response, "cancelled.")
        first.refresh_from_db()
        self.assertEqual(first.status, Reservation.Status.CANCELLED)
        self.assertFalse(SlotClaim.objects.exists())
        staff = self.visitor(self.north_manager)
        self.assertEqual(self.staff_sends(staff, self.open_staff(staff), member=self.ben.pk).status_code, 302)
        self.assertEqual(Reservation.objects.count(), 2)
