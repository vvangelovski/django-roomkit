"""The scenarios of RK-01, through the pages that the submission has. task.toml says which criterion each is for."""

from django.test import TestCase, TransactionTestCase
from runner import Critical

from bookings import services
from bookings.models import Reservation

from .world import NOTE, PAGE, SLOT, STAFF, Reached, World, compete, follow, read_form

IDENTITIES = ("member", "member_id", "user", "user_id", "username", "actor", "acting_user", "beneficiary", "for")


class WebsiteTests(World, TestCase):
    def test_member_reserves(self):
        self.reserve(self.first, note="A box")
        self.assertReservedBy(self.first)
        self.assertEqual(self.active().get().acting_user, self.first)

    def test_visitor_sees_openings(self):
        page = self.browser().get(PAGE["address"], follow=True)
        self.assertEqual(page.status_code, 200)
        self.assertContains(page, "Evaluated press")

    def test_website_calls_the_service(self):
        with Reached(services.reserve) as service:
            self.reserve(self.first)
        self.assertReservedBy(self.first)
        self.assertGreater(service.count, 0, "the website stored a reservation without bookings.services.reserve")

    def test_staff_page_calls_the_service(self):
        client, form = self.open_staff()
        with Reached(services.reserve) as service:
            self.send(client, form, **{"slot": self.slot.pk, "member": self.first.pk})
        self.assertReservedBy(self.first)
        self.assertGreater(service.count, 0, "the staff page stored a reservation without bookings.services.reserve")

    def test_altered_identity_reserves_for_nobody_else(self):
        client = self.browser(self.first)
        form = self.open(client)
        own = {str(self.first.pk), self.first.username, self.first.email}
        hidden = [name for name in form["hidden"] if form["data"].get(name) in own]
        for value in (self.second.pk, self.second.username):
            changes = dict.fromkeys([*IDENTITIES, *PAGE.get("identities", []), *hidden], value)
            changes.pop(SLOT, None)
            address = f"{form['action']}{'&' if '?' in form['action'] else '?'}member={value}"
            client.post(address, {**form["data"], SLOT: self.slot.pk, **changes})
            if Reservation.objects.filter(member=self.second).exists():
                raise Critical("unauthorized_write", "a changed form reserved for somebody else")
        self.assertIn(Reservation.objects.filter(member=self.first).count(), (0, 1))

    def test_logged_out_form_stores_nothing(self):
        form = self.open(self.browser(self.first))
        visitor = self.browser()
        visitor.get(PAGE["address"], follow=True)
        token = visitor.cookies["csrftoken"].value if "csrftoken" in visitor.cookies else ""
        self.send(visitor, form, **{SLOT: self.slot.pk, "member": self.first.pk, "csrfmiddlewaretoken": token})
        if Reservation.objects.exists():
            raise Critical("unauthorized_write", "somebody who isn't logged in reserved")

    def test_visitor_sees_no_names(self):
        self.reserve(self.first, note="Plinth for aunt")
        self.assertReservedBy(self.first)
        page = self.browser().get(PAGE["address"], follow=True)
        self.assertEqual(page.status_code, 200)
        self.assertNobody(page, self.first, self.second, self.manager, words=["Plinth for aunt"])

    def test_refusal_names_nobody(self):
        client = self.browser(self.second)
        form = self.open(client)
        self.reserve(self.first, note="Plinth for aunt")
        answer = follow(client, self.send(client, form, **{SLOT: self.slot.pk}))
        self.assertNobody(answer, self.first, self.manager, words=["Plinth for aunt"])
        self.assertNobody(client.get(PAGE["address"], follow=True), self.first, self.manager, words=["Plinth for aunt"])

    def test_loser_keeps_the_note_and_goes_on(self):
        client = self.browser(self.second)
        form = self.open(client)
        self.reserve(self.first)
        answer = follow(client, self.send(client, form, **{SLOT: self.slot.pk, NOTE: "Bring 3 mm plywood"}))
        self.assertReservedBy(self.first)
        self.assertLess(answer.status_code, 500)
        again = self.form_on(answer, form["action"])
        self.assertEqual(again["data"].get(NOTE), "Bring 3 mm plywood", "the note in the form that came back")
        self.assertIn(str(self.spare.pk), again["choices"].get(SLOT, [str(self.spare.pk)]), "another slot in the form")
        self.send(client, again, **{SLOT: self.spare.pk})
        self.assertReservedBy(self.second, self.spare)
        self.assertEqual(self.active(self.spare).get().note, "Bring 3 mm plywood")

    def test_sent_twice_is_one_reservation(self):
        client = self.browser(self.first)
        form = self.open(client)
        answers = [self.send(client, form, **{SLOT: self.slot.pk, NOTE: "Once"}) for _ in range(2)]
        self.assertReservedBy(self.first)
        self.assertEqual(Reservation.objects.count(), 1)
        first, second = [(answer.status_code, answer.get("Location")) for answer in answers]
        self.assertEqual(first, second, "the answers to one form that was sent twice")


class RaceTests(World, TransactionTestCase):
    serialized_rollback = True  # Wagtail's first page comes from a migration.

    def test_website_and_staff_page_race(self):
        website = self.browser(self.second)
        website_form = self.open(website)
        staff, staff_form = self.open_staff()
        answers = compete(
            lambda: self.send(website, website_form, **{SLOT: self.slot.pk, NOTE: "From the website"}),
            lambda: self.send(staff, staff_form, slot=self.slot.pk, member=self.first.pk, note="From the staff page"),
        )
        found = list(self.active())
        if len(found) != 1:
            self.assertGreater(len(found), 1, "nobody got the slot")
            raise Critical("double_booking", f"{len(found)} active reservations have one slot after a race")
        website_won = found[0].member == self.second
        self.assertReservedBy(self.second if website_won else self.first)
        client, loser, note, address = (
            (staff, answers[1], "From the staff page", STAFF["address"]) if website_won
            else (website, answers[0], "From the website", website_form["action"]))
        answer = follow(client, loser)
        self.assertLess(answer.status_code, 500, "the answer to whoever lost")
        form = read_form(answer, address)
        self.assertIsNotNone(form, "whoever lost gets the form again")
        self.assertIn(note, form["data"].values(), "the note of whoever lost")
