"""What only the way through Engineroom has: its descriptions, and calls that no page has checked before."""

import dataclasses
import uuid
from unittest import SkipTest, mock

from django.db.models import Q
from django.test import TestCase

from bookings import services
from bookings.models import Membership, Reservation, Slot

from .base import Integrated
from .test_ways import THROUGH_ENGINEROOM

if not THROUGH_ENGINEROOM:
    raise SkipTest("only with --settings integration.settings_engineroom")

from django import forms  # noqa: E402
from engineroom import ActorRef, CallContext, Engine, ModelResource, Status, operation  # noqa: E402

from integration.engineroom_way import context  # noqa: E402
from integration.operations import Slots, backroom, website  # noqa: E402

SECRETS = ("ada", "ben", "cleo", "Glue", "north-manager")


class ExposureCase(Integrated, TestCase):
    def reserve(self, exposure, user, slot=None, include_record=False, workspace="north", **data):
        data = {"note": "", "submission_id": str(uuid.uuid4()), **data}
        name = "reserve_for_member" if exposure is backroom else "reserve"
        return exposure.execute(
            context(user, workspace), (slot or self.north).pk, operation=name, version=1, data=data,
            include_record=include_record,
        )

    def assertRefused(self, outcome, status):
        self.assertEqual((outcome.status, outcome.result, outcome.record), (status, None, None))


class ScopeTests(ExposureCase):
    def test_mr_03_the_website_has_no_input_for_somebody_else(self):
        outcome = self.reserve(website, self.ada, member=self.ben.pk)
        self.assertRefused(outcome, Status.INVALID)
        self.assertEqual(outcome.errors["member"][0]["code"], "unknown")
        self.assertNothingStored()

    def test_mr_03_the_operation_for_staff_isnt_on_the_website(self):
        """Also not for a manager who is a member too, and so finds the slot there."""
        Membership.objects.create(workshop=self.north.machine.workshop, user=self.north_manager)
        self.assertIsNotNone(website.get(context(self.north_manager, "north"), self.north.pk))
        outcome = website.execute(
            context(self.north_manager, "north"), self.north.pk, operation="reserve_for_member", version=1,
            data={"member": self.ada.pk, "submission_id": str(uuid.uuid4())},
        )
        self.assertRefused(outcome, Status.UNAVAILABLE)
        self.assertNothingStored()

    def test_mr_03_a_member_is_nobody_in_backroom(self):
        self.assertRefused(self.reserve(backroom, self.ada, member=self.ada.pk), Status.UNAVAILABLE)
        self.assertEqual(backroom.list(context(self.ada, "north")).object_list, [])
        self.assertIsNone(backroom.describe(context(self.ada, "north")))

    def test_mr_04_slots_and_members_of_another_workshop(self):
        for slot, workspace in [(self.north, "south"), (self.north, "north")]:
            with self.subTest(workspace):
                outcome = self.reserve(backroom, self.south_manager, slot, workspace=workspace, member=self.ada.pk)
                self.assertRefused(outcome, Status.UNAVAILABLE)
        self.assertRefused(self.reserve(website, self.ada, self.south, workspace="south"), Status.UNAVAILABLE)
        # Somebody of another workshop, and nobody at all: one answer for both.
        answers = [
            self.reserve(backroom, self.south_manager, self.south, workspace="south", member=pk)
            for pk in (self.ada.pk, 999_999)
        ]
        for answer in answers:
            self.assertRefused(answer, Status.INVALID)
        self.assertEqual(answers[0].errors, answers[1].errors)
        self.assertNothingStored()

    def test_mr_04_two_workshops_dont_mix(self):
        self.south.machine.workshop.managers.add(self.north_manager)
        outcome = self.reserve(backroom, self.north_manager, self.south, workspace="north", member=self.ada.pk)
        self.assertRefused(outcome, Status.UNAVAILABLE)

    def test_other_kinds_of_actors_get_nothing(self):
        for actor in (
            ActorRef("device", "makerroom", str(self.ada.pk)), ActorRef("user", "elsewhere", str(self.ada.pk)),
        ):
            with self.subTest(actor):
                ctx = CallContext(actor=actor, workspace="north", correlation_id="x")
                self.assertIsNone(website.get(ctx, self.north.pk))


class ReplayTests(ExposureCase):
    def test_mr_05_a_retry_finds_the_slot_although_its_taken(self):
        intent = str(uuid.uuid4())
        for exposure, user, slot, extra in [
            (website, self.ada, self.north, {}), (backroom, self.north_manager, self.spare, {"member": self.ada.pk}),
        ]:
            with self.subTest(exposure.name):
                first, again = [self.reserve(exposure, user, slot, submission_id=intent, **extra) for _ in range(2)]
                self.assertTrue(first.ok and again.ok)
                self.assertEqual(first.result, again.result)
                changed = self.reserve(exposure, user, slot, submission_id=intent, note="changed", **extra)
                self.assertRefused(changed, Status.INVALID)
                self.assertEqual(changed.errors["__all__"][0]["message"], services.SubmissionReused.message)
        self.assertEqual(Reservation.objects.count(), 2)

    def test_mr_07_a_retry_after_losing_the_workshop(self):
        intent = str(uuid.uuid4())
        self.assertTrue(self.reserve(backroom, self.north_manager, member=self.ada.pk, submission_id=intent).ok)
        self.north_manager.managed_workshops.clear()
        outcome = self.reserve(backroom, self.north_manager, member=self.ada.pk, submission_id=intent)
        self.assertRefused(outcome, Status.UNAVAILABLE)

    def test_mr_07_the_service_has_the_last_word(self):
        """The manager loses the workshop after Engineroom has looked, and before the service does."""
        original = services.reserve

        def revoke_first(**kwargs):
            self.north_manager.managed_workshops.clear()
            return original(**kwargs)

        with mock.patch.object(services, "reserve", side_effect=revoke_first):
            outcome = self.reserve(backroom, self.north_manager, member=self.ada.pk)
        self.assertRefused(outcome, Status.UNAVAILABLE)
        self.assertNothingStored()

    def test_mr_05_a_wider_scope_lets_a_retry_through_after_the_slot_began(self):
        """The smallest correction, if a program should call this: also show what the actor has sent already."""
        intent = str(uuid.uuid4())
        first = self.reserve(website, self.ada, submission_id=intent)

        class Wider(Slots):
            def scope(self, ctx):
                sent = Slot.objects.filter(reservations__submissions__actor=ctx.actor.key)
                return Slot.objects.filter(Q(pk__in=super().scope(ctx)) | Q(pk__in=sent))

        engine = Engine()
        engine.register(Wider)
        wider = engine.expose(name="wider", resource="slots", actors=("user",), fields=(), operations=("reserve",))
        with mock.patch("bookings.clock.now", return_value=self.north.starts_at):
            self.assertRefused(self.reserve(website, self.ada, submission_id=intent), Status.UNAVAILABLE)
            again = self.reserve(wider, self.ada, submission_id=intent)
        self.assertEqual(again.result, first.result)
        self.assertEqual(Reservation.objects.count(), 1)


class DisclosureTests(ExposureCase):
    def test_mr_08_what_is_described(self):
        self.reserve(backroom, self.north_manager, member=self.ada.pk, note="Glue")
        for exposure, user, inputs in [
            (website, self.ben, ["note", "submission_id"]),
            (backroom, self.north_manager, ["note", "submission_id", "member"]),
        ]:
            with self.subTest(exposure.name):
                ctx = context(user, "north")
                description, record = exposure.describe(ctx), exposure.get(ctx, self.north.pk)
                self.assertEqual(description["fields"], ["starts_at", "ends_at", "taken"])
                self.assertEqual([i["key"] for i in description["operations"][0]["inputs"]], inputs)
                # A number, and not a list of people.
                self.assertFalse(any("choices" in i for i in record.operations[0]["inputs"]))
                self.assertTrue(record.fields["taken"])
                shown = f"{description} {dataclasses.asdict(record)} {exposure.list(ctx).object_list}"
                for secret in SECRETS:
                    self.assertNotIn(secret, shown)

    def test_mr_08_refusals_and_the_log(self):
        with self.assertLogs("engineroom", "INFO") as logs:
            self.reserve(backroom, self.north_manager, member=self.ada.pk, note="Glue")
            taken = self.reserve(website, self.ben, note="Mine")
            unfit = self.reserve(website, self.cleo, self.spare)
            malformed = self.reserve(website, self.ben, self.spare, submission_id="x")
        self.assertRefused(taken, Status.CONFLICT)
        self.assertEqual(taken.errors, {})
        self.assertRefused(unfit, Status.INVALID)
        self.assertEqual(unfit.errors["__all__"][0]["message"], services.NotEligible.message)
        self.assertRefused(malformed, Status.INVALID)
        shown = f"{taken} {unfit} {malformed} {logs.output}"
        for secret in SECRETS:
            self.assertNotIn(secret, shown)


class ConflictTests(ExposureCase):
    def test_a_conflict_doesnt_say_which_one_it_was(self):
        """Why only SlotTaken is a conflict here. With two, both would give a page the same answer."""

        class TwoConflicts(ModelResource):
            key, model = "slots", Slot

            def scope(self, ctx):
                return Slot.objects.bookable()

            @operation(key="reserve", version=1, allowed=lambda ctx, slot: True,
                       conflict=(services.SlotTaken, services.SubmissionReused))
            def reserve(self, ctx, slot, values):
                raise reason

        engine = Engine()
        engine.register(TwoConflicts)
        exposure = engine.expose(name="any", resource="slots", actors=("user",), fields=(), operations=("reserve",))
        outcomes = []
        for reason in (services.SlotTaken, services.SubmissionReused):
            outcomes.append(exposure.execute(
                context(self.ada, "north"), self.north.pk, operation="reserve", version=1,
            ))
        self.assertEqual(outcomes[0].status, Status.CONFLICT)
        self.assertEqual(outcomes[0], outcomes[1])
        self.assertEqual((outcomes[0].errors, outcomes[0].form), ({}, None))


class OneOperationTests(ExposureCase):
    """Why there are two operations. With one, the website gets the input for staff, and it works there."""

    def test_one_operation_for_both_breaks_mr_03(self):
        class Command(forms.Form):
            submission_id = forms.CharField()
            member = forms.IntegerField(required=False)

        class OneOperation(ModelResource):
            key, model = "slots", Slot

            def scope(self, ctx):
                return Slot.objects.bookable()

            # It gets the context, the record and the values. None of them says which exposure was called.
            @operation(key="reserve", version=1, form=Command, allowed=lambda ctx, slot: True)
            def reserve(self, ctx, slot, values):
                actor = people[ctx.actor.key]
                member = people[str(values["member"])] if values["member"] else actor
                return services.reserve(
                    actor=actor, member=member, slot_id=slot.pk, submission_id=values["submission_id"],
                )

        people = {str(user.pk): user for user in (self.north_manager, self.ada)}
        engine = Engine()
        engine.register(OneOperation)
        on_the_website = engine.expose(
            name="website", resource="slots", actors=("user",), fields=(), operations=("reserve",),
            restrict=lambda ctx: Q(machine__workshop__memberships__user=ctx.actor.key),
        )
        Membership.objects.create(workshop=self.north.machine.workshop, user=self.north_manager)
        ctx = context(self.north_manager, "north")
        self.assertIn("member", [i["key"] for i in on_the_website.describe(ctx)["operations"][0]["inputs"]])
        outcome = on_the_website.execute(
            ctx, self.north.pk, operation="reserve", version=1, include_record=False,
            data={"member": self.ada.pk, "submission_id": str(uuid.uuid4())},
        )
        self.assertEqual(outcome.result.member, self.ada)  # On the website, for somebody else.
