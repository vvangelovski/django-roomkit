# Makerroom

**Goal.** Members reserve a published slot of a machine. Staff can reserve the same slot for a member.

**Not now.** Free start and end times, payment, reminders, a design, and an admin.

[A second specification](../makerroom-integrated/SPEC.md) adds Backroom and a Wagtail page to the same service, in a
project of its own. This one stays without them.

## People and what they see

| Who | Can do | With which records | Never sees |
|---|---|---|---|
| Visitor | Look at the openings | Published slots that are still to come | Who has reserved |
| Member | Reserve and cancel for themselves | Slots of the workshops they belong to | Reservations of others |
| Workshop manager | Reserve and cancel for a member | Slots and members of the workshops they manage | Members and reservations of other workshops |

## Records

- A **machine** belongs to a workshop. A **slot** is a fixed time on a machine, made in advance.
- A **qualification** lets a member use a machine until a moment.
- A **reservation** has the slot, the member, who made it, and whether it was cancelled. It's kept as history.
- A **claim** says which reservation has a slot now. There is at most one for each slot, and cancelling deletes it.
- A **submission** remembers a form that led to a reservation, with what was in it.

Times are stored in UTC and shown in the time zone of the workshop.

## Where it's written

| Operation | Function | Called from |
|---|---|---|
| Reserve | `bookings.services.reserve` | `/reserve/` and `/staff/reserve/` |
| Cancel | `bookings.services.cancel` | The button under "Your reservations" |

## Rules

| ID | Rule | How to see that it holds |
|---|---|---|
| MR-01 | Only eligible members can reserve. | A qualification that ends before the slot does is refused on both pages, and nothing is stored. |
| MR-02 | A slot has at most one active reservation. | A manager and a member ask at the same moment. One gets it, and the other is told that it's taken. |
| MR-03 | A member acts for themselves. | Sending the ID of another member reserves for the sender, and never for the other. |
| MR-04 | A manager can't act in another workshop. | Its slots and members aren't offered, and sending the ID of one is refused in the same words as an ID that doesn't exist. |
| MR-05 | A repeated submission has one outcome. | Sending the form again, or twice at once, gives the first reservation. With other content it's refused. |
| MR-06 | An opening on a page is provisional. | Somebody with an older page is told that the slot is taken, and keeps the note they typed. |

## At the same moment

| What could happen | What prevents it | Needs which database to test |
|---|---|---|
| Two people reserve a slot | The slot is locked, then checked again. A unique claim holds even without the lock | PostgreSQL |
| One form is sent twice at once | The submission is looked up again after the lock | PostgreSQL |
| One form is sent at once for two slots | A unique submission for each actor. No test does this at the same moment | PostgreSQL |
| A qualification is shortened while somebody reserves | Its row is locked. No test does this at the same moment | PostgreSQL |
| A manager loses the workshop while they reserve or cancel | Whether they may is asked after the wait for the slot, and that row stays locked until the end. `bookings.tests.test_races.RevocationTests` has both orders | PostgreSQL |

Locks are taken in one order: the slot, the manager's place in the workshop, the qualification. Taking a workshop away
needs only the second. Deleting a whole workshop goes another way through the tables. PostgreSQL could then end one of
the two with an error, and nothing half done stays.

## Packages

| Package | Used | Why |
|---|---|---|
| Plain Django | Yes | Two forms and one function show all the rules |
| Backroom | Not here | In the second specification, for the managers. The rules had to work without it first |
| Frontroom | Not here | In the second specification, for the members' page |
| Engineroom | No | Two pages in one project share a function |
| Fieldroom | No | Nothing here works without a connection |

## Decisions

Made for this example. **Yours can differ, so ask.**

| Question | Here |
|---|---|
| Can staff waive a qualification? | No |
| How long does it have to be valid? | Until the end of the slot |
| Can somebody cancel a slot that has begun? | Yes, there's no limit yet |
| What happens to reservations if a qualification is withdrawn? | Nothing. They stay |
| A manager loses the workshop while their request waits. Does it still count? | No. What's stored first counts: after the withdrawal, nothing more is reserved or cancelled. What was stored before it stays |
| What does a manager get who sends an old form again after losing the workshop? | "This isn't available", as for a record that never existed. The reservation stays |
| And a member who has left the workshop? | It's their own reservation. The function still returns it, but the form no longer offers the slot |
| Is a conflict remembered for the submission? | No. After one, the same form can be corrected and sent again |

## Traceability

| ID | Status | Test |
|---|---|---|
| MR-01 | tested | `bookings.tests.test_services.EligibilityTests.test_mr_01_a_qualification_has_to_last_through_the_slot`, `bookings.tests.test_services.EligibilityTests.test_mr_01_staff_cannot_waive_it`, `bookings.tests.test_pages.PageTests.test_mr_01_both_pages_refuse_a_qualification_that_ends_too_early` |
| MR-02 | tested | `bookings.tests.test_races.RaceTests.test_mr_02_staff_and_a_member_race_for_the_last_slot` (PostgreSQL only), `bookings.tests.test_services.ClaimTests.test_mr_02_the_database_refuses_a_second_claim`, `bookings.tests.test_pages.PageTests.test_mr_02_both_pages_lead_to_one_reservation` |
| MR-03 | tested | `bookings.tests.test_services.ScopeTests.test_mr_03_a_member_cannot_act_for_another`, `bookings.tests.test_pages.PageTests.test_mr_03_the_member_is_who_is_logged_in` |
| MR-04 | tested | `bookings.tests.test_services.ScopeTests.test_mr_04_a_manager_cannot_act_in_another_workshop`, `bookings.tests.test_pages.PageTests.test_mr_04_a_manager_neither_sees_nor_reserves_elsewhere` |
| MR-05 | tested | `bookings.tests.test_races.RaceTests.test_mr_05_a_double_click_reserves_once` (PostgreSQL only), `bookings.tests.test_services.ReplayTests.test_mr_05_a_retry_returns_the_first_outcome`, `bookings.tests.test_services.ReplayTests.test_mr_05_the_same_id_with_another_payload_is_refused`, `bookings.tests.test_services.ReplayTests.test_mr_05_a_manager_who_lost_the_workshop_gets_nothing_from_a_retry`, `bookings.tests.test_pages.PageTests.test_mr_05_a_retry_after_losing_the_workshop_shows_nothing` |
| MR-06 | tested | `bookings.tests.test_pages.PageTests.test_mr_06_an_old_page_loses_and_keeps_what_was_typed` |
