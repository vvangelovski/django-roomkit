# Example: volunteer hours

## The prompt

> We're a food bank with about forty volunteers. They should enter their hours on a page. Our coordinator approves them,
> and once a year we need the totals for a grant report. It's a Django 5.2 project already, with accounts for everyone.

## What the agent does

1. Reads the project. It has `accounts` and `shifts`, PostgreSQL, and Django's admin for two people. Nothing records hours,
   so there's no function to reuse, and the first one is made in `hours/services.py`.
2. Finds two kinds of people, and one question that the request doesn't answer: which hours a coordinator may approve.
3. Notices "approves", so an approved entry mustn't change afterwards, or the grant report is wrong.
4. Goes through the packages. Nobody edits public pages, and two people use the admin. It chooses none.

## The result

**Goal.** Volunteers enter their own hours. The coordinator approves or returns them. Approved hours add up for a year.

**Not now.** Reminders, payroll, export to other systems.

### People and what they see

| Who | Can do | With which records | Never sees |
|---|---|---|---|
| Volunteer | Enter, and change until approved | Their own | Anybody else's hours |
| Coordinator | Approve or return, see the totals | All, except approving their own | |
| Visitor | Nothing | | That there is such a page |

### Where it's written

| Operation | Function | Called from |
|---|---|---|
| Enter or change | `hours.services.record` | The volunteer's page |
| Approve or return | `hours.services.decide` | An action in Django's admin |

## Rules

| ID | Rule | How to see that it holds |
|---|---|---|
| VH-01 | Hours belong to whoever is logged in. | Sending another volunteer's ID stores the hours for the sender. |
| VH-02 | Volunteers can't reach the hours of others. | The address of another's entry answers 404, for reading and for changing. |
| VH-03 | Approved hours don't change. | Changing one from a page that was opened before the approval is refused, and what was typed stays. |
| VH-04 | Nobody approves their own hours. | The coordinator's own entry has no such action, and calling it anyway is refused. |
| VH-05 | Entries for the same day don't exceed 24 hours. | Two entries of 13 hours for one day, sent at once: one is refused. |
| VH-06 | The total has approved hours only. | A returned entry isn't in it. |

### At the same moment

| What could happen | What prevents it | Needs which database to test |
|---|---|---|
| Approving while the volunteer changes the entry | `record` and `decide` lock the entry, and look at its status again | PostgreSQL |
| Two entries for one day, each of them allowed alone | `record` locks the volunteer's row before it adds up the day | PostgreSQL |

### Packages

| Package | Used | Why |
|---|---|---|
| Plain Django | Yes | A form, a list and an admin action are the whole change |
| Backroom | No | Two people approve once a week. If that grows, their `ModelAdmin` can move over unchanged |
| Frontroom | No | There's no public page, and nobody writes content |
| Engineroom | No | Each operation has one caller |
| Fieldroom | No | It works in the browser of a phone. Nobody asked for more |

### Open decisions

| Question | Affects | What we do until then |
|---|---|---|
| Can the coordinator correct hours, or only return them? | VH-03 | Return only |
| Who approves the coordinator's hours? | VH-04 | They stay unapproved |
| Is the year of the grant the calendar year? | VH-06 | Nothing. The total isn't in the first slice |

## Traceability

| ID | Status | Test |
|---|---|---|
| VH-01 | planned | |
| VH-02 | planned | |
| VH-03 | planned | |
| VH-04 | planned | |
| VH-05 | planned | |
| VH-06 | planned | |

**First slice.** Volunteers enter and change their own hours: VH-01, VH-02 and VH-05.

## How it goes wrong

> **Packages.** Frontroom for the volunteer page, Backroom for approvals, Engineroom for the shared contract.
> **Rules.** VH-01: The system validates hours. VH-02: Only authorized users have access.
> **Decided.** Coordinators can edit approved hours.

- The packages were chosen before the rules, and no reason names one. This adds Wagtail to a project where nobody edits
  a page.
- Neither rule can fail, so no test can come from it. Authorized for which records?
- The last line is a policy, and nobody asked the food bank. It also makes the grant report change after it was sent.

## Do it by hand

1. Copy [the template](../../../templates/SPEC.md) and fill in the goal and the people.
2. Read the request once more for each question in step 3 of [the skill](../SKILL.md), and add a rule where one applies.
3. Fill in "At the same moment". If a line has nothing that prevents it, that's the first thing to design.
4. Go through [the questions about packages](packages.md#questions-that-decide-it).
5. Read the open decisions to somebody who runs the place.
