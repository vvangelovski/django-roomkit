# Makerroom with Backroom and Frontroom

**Goal.** A manager in Backroom and a member on a Wagtail page reserve through the service that Makerroom has. When both
want one slot, one gets it, and the other can go on from there.

**Not now.** Fieldroom, a design, editing slots or members, and a server that others can reach.

This adds to [Makerroom's specification](../makerroom/SPEC.md) and changes none of its rules. That application still has
no admin and needs neither package.

## People and what they see

| Who | Where | Can do | With which records | Never sees |
|---|---|---|---|---|
| Visitor | `/` | Look at the openings | Published slots that are still to come | Who has reserved, and the form |
| Member | `/` | Reserve and cancel for themselves | Slots of the workshops they belong to | Reservations of others |
| Workshop manager | `/data/` | Reserve and cancel for a member | Slots, members and reservations of the workshops they manage | Anything of other workshops |

A superuser is no exception. Without a workshop they see no slots in Backroom, and nobody can edit there.

## Where it's written

| Operation | Function | Called from |
|---|---|---|
| Reserve | `bookings.services.reserve` | `SlotAdmin.reserve_for_member` in Backroom, `MemberReservationForm.save` on the website. Both go by way of `integration.direct_way` |
| Cancel | `bookings.services.cancel` | `ReservationAdmin.cancel_it` in Backroom, Makerroom's own view `cancel` on the website |

Backroom also shows slots and reservations, and both are read-only. Claims and submissions aren't registered.

## Rules

The first six are those of Makerroom, seen from the new pages.

| ID | Rule | How to see that it holds |
|---|---|---|
| MR-01 | Only eligible members can reserve. | On both pages, a qualification that ends one second before the slot is refused, and one that ends with it is enough. |
| MR-02 | A slot has at most one active reservation. | A form from Backroom and one from the website wait for the same slot. One gets it. The other comes back with the reason. |
| MR-03 | A member acts for themselves. | The form has no field for a member. Sending one anyway reserves for whoever is logged in. |
| MR-04 | A manager can't act in another workshop. | Lists, search, addresses and the choices in the form show nothing of it, and its IDs are refused. |
| MR-05 | A repeated submission has one outcome. | Sending a form again gives the first reservation. With other content it's refused. A manager who has lost the workshop gets neither. |
| MR-06 | An opening on a page is provisional. | From a page opened earlier, the member is told that the slot is taken, keeps the note, and takes another slot with the same form. |
| MR-07 | A manager without the workshop can do nothing there. | They lose it while their form waits, or before they send an old one again. Nothing is stored, and nothing is shown. |
| MR-08 | Nothing private is in an answer. | A refusal to a member has no name and no note of whoever was first. |

## At the same moment

| What could happen | What prevents it | Needs which database to test |
|---|---|---|
| Backroom and the website reserve one slot | What [Makerroom](../makerroom/SPEC.md#at-the-same-moment) has: a lock, and a unique claim | PostgreSQL |
| One form is sent twice at once, in either place | The submission is looked up again after the lock | PostgreSQL |
| A manager loses the workshop while their form waits | The service asks after the wait | PostgreSQL |
| The list on the website updates while somebody types | The form is outside the part that updates | A browser |

## Packages

| Package | Used | Why |
|---|---|---|
| Backroom | Yes | Managers get lists, search and a button for each slot, from two `ModelAdmin` classes |
| Frontroom | Yes | Somebody can write around the openings in Wagtail, and visitors see them without an account |
| Engineroom | Not by default | Tried with the same tests, and [deferred](COMPARISON.md): two pages of one project share a function |
| Fieldroom | No | Nothing here works without a connection |

## Decisions

Made for this example. **Yours can differ, so ask.**

| Question | Here |
|---|---|
| Does the button go away once a slot is taken? | No. Its address also takes the form. Hidden, it would refuse whoever comes second before the service could tell them why, and also a form that is sent twice |
| Are members without a qualification offered to the manager? | Yes. The service then says what's missing. Without them in the list, nobody would know |
| Does somebody with two workshops see both in one form? | No, only the workshop of the slot they came from |
| What happens to a form from somebody who has been logged out? | On the website, nothing is stored and the page asks them to log in. Their note is lost. Backroom's documentation says that its page warns before sending. That wasn't tried here |
| What does somebody get who sends an accepted form again after the slot has begun? | "Select a valid choice". Nothing is stored twice, and they don't get their confirmation either |
| Is each reservation also in Backroom's history? | No. The reservation has who made it, for whom and when |
| How many forms may one address send? | Frontroom allows 20 in ten minutes, and members behind one connection share them |

## Traceability

Those in `test_races` need PostgreSQL, and those in `test_engineroom` need
[its settings](README.md#through-engineroom). The others ran both ways and use Django's test client. What was tried in a browser is in
[the README](README.md#in-a-browser).

| ID | Status | Test |
|---|---|---|
| MR-01 | tested | `integration.tests.test_staff.StaffTests.test_mr_01_a_qualification_has_to_last_until_the_exact_end`, `integration.tests.test_staff.StaffTests.test_mr_01_a_manager_cannot_waive_it`, `integration.tests.test_members.MemberTests.test_mr_01_a_qualification_has_to_last_until_the_exact_end` |
| MR-02 | tested | `integration.tests.test_races.RaceTests.test_mr_02_backroom_and_the_website_race_for_one_slot`, `integration.tests.test_staff.StaffTests.test_mr_02_staff_lose_to_a_member_and_can_go_on`, `integration.tests.test_members.MemberTests.test_mr_02_a_member_loses_to_staff_and_is_told` |
| MR-03 | tested | `integration.tests.test_members.MemberTests.test_mr_03_the_member_is_who_is_logged_in`, `integration.tests.test_members.MemberTests.test_mr_03_there_is_no_field_for_it`, `integration.tests.test_members.MemberTests.test_mr_03_a_manager_reserves_for_themselves_here` |
| MR-04 | tested | `integration.tests.test_staff.StaffTests.test_mr_04_nothing_of_another_workshop_is_shown`, `integration.tests.test_staff.StaffTests.test_mr_04_addresses_of_another_workshop_lead_nowhere`, `integration.tests.test_staff.StaffTests.test_mr_04_ids_of_another_workshop_in_the_form_are_refused`, `integration.tests.test_staff.StaffTests.test_mr_04_somebody_with_two_workshops_doesnt_mix_them`, `integration.tests.test_members.MemberTests.test_mr_04_slots_of_other_workshops_arent_offered` |
| MR-05 | tested | `integration.tests.test_races.RaceTests.test_mr_05_one_form_twice_at_once_reserves_once`, `integration.tests.test_staff.StaffTests.test_mr_05_sending_it_again_gives_the_first_outcome`, `integration.tests.test_staff.StaffTests.test_mr_05_other_content_under_the_same_id_is_refused`, `integration.tests.test_staff.StaffTests.test_mr_05_a_manager_who_lost_the_workshop_learns_nothing`, `integration.tests.test_members.MemberTests.test_mr_05_sending_it_again_gives_the_first_outcome`, `integration.tests.test_members.MemberTests.test_mr_05_other_content_under_the_same_id_is_refused`, `integration.tests.test_members.MemberTests.test_mr_05_a_link_cannot_choose_the_id` |
| MR-06 | tested | `integration.tests.test_members.MemberTests.test_mr_06_an_old_page_loses_and_keeps_what_was_typed` |
| MR-07 | tested | `integration.tests.test_races.RaceTests.test_mr_07_a_manager_who_loses_the_workshop_while_they_wait_gets_nothing`, `integration.tests.test_staff.StaffTests.test_mr_07_with_another_workshop_the_old_reservation_is_still_out_of_reach`, `integration.tests.test_engineroom.ReplayTests.test_mr_07_the_service_has_the_last_word` |
| MR-08 | tested | `integration.tests.test_members.MemberTests.test_mr_08_a_refusal_says_nothing_about_who_was_first`, `integration.tests.test_engineroom.DisclosureTests.test_mr_08_what_is_described`, `integration.tests.test_engineroom.DisclosureTests.test_mr_08_refusals_and_the_log` |
