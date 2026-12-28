# Does Engineroom improve Makerroom?

**Defer it.** Makerroom works the same with and without, down to the words of each refusal. With Engineroom, a reservation takes
two or three more queries and about ninety more lines, and neither page uses what those lines describe. That changes when
something other than these two pages has to reserve.

Measured on 28 December 2026, with Engineroom [`17d2411`](https://github.com/vvangelovski/engineroom/commit/17d2411358fad1306587dab2c548d34a9eaf4eac),
Backroom 0.1.0b9, Frontroom `2dd068b`, Django 5.2.20 and Python 3.12.3. The way through Engineroom stays here as an example
that is tested. It isn't what `manage.py` starts.

## What was compared

| | From the form to `bookings.services.reserve` | Settings |
|---|---|---|
| B | [direct_way.py](integration/direct_way.py) | `integration.settings` |
| C | [engineroom_way.py](integration/engineroom_way.py) and [operations.py](integration/operations.py) | `integration.settings_engineroom` |

Everything else is one copy: pages, forms, service, tables, and the tests. [One setting](integration/reserving.py) chooses the
way when the project starts, and no request can. Cancelling is direct in both. [Makerroom without packages](../makerroom/README.md)
is the control: the rules were there before either.

Where the values come from, in both:

| | Backroom | Website |
|---|---|---|
| Actor | `request.user` | `request.user`, by way of `act_as()` |
| Member | The form, from the members of the slot's workshop | The actor. There is no field |
| Slot, note, submission ID | The form. Choices are limited to that workshop | The form. Choices are limited to the member's workshops. A link can't set the ID |
| Transaction | Backroom's, around the action. The service has one inside | The service's own |

## Behavior

The same tests ran both ways on SQLite and PostgreSQL 16.16. A test looks at
[which way they went](integration/tests/test_ways.py): B must not even import Engineroom.

| ID | B | C | Shown by |
|---|---|---|---|
| MR-01 Qualification, to the exact end | Same | Same | Test client |
| MR-02 One winner, and the other can go on | Same | Same | Race on PostgreSQL, each page losing once with the test client, and Chromium |
| MR-03 Nobody else's member | Same | Same | Test client. For C also calls without a page |
| MR-04 Only their own workshop | Same | Same | Test client. For C also calls without a page |
| MR-05 One outcome for each submission | Same | Same | Test client, and at the same moment on PostgreSQL |
| MR-06 An old page keeps the note | Same | Same | Test client and Chromium |
| MR-07 Nothing after losing the workshop | Same | Same | Test client, and during the wait on PostgreSQL |
| MR-08 Nothing private in answers | Same | Same | Test client. For C also descriptions, outcomes and the log |

One gap is the same in both and was there before: somebody who sends an accepted form again *after the slot has begun* reads
"Select a valid choice". Nothing is stored twice, but they don't get their confirmation, because the form no longer has the
slot. The service would give it. C has the same limit in its scope. The smallest correction there is to add the slots that the actor
has sent something for, which a test shows. The pages' forms would need that too, and it wasn't changed.

## Cost

Queries for one whole request, without savepoints, of which both have the same number. SQLite and PostgreSQL agree.

| | Backroom B | Backroom C | Website B | Website C |
|---|---|---|---|---|
| Reserved | 19 | 22 | 16 | 18 |
| The same form again | 12 | 15 | 8 | 10 |
| Not qualified | 16 | 19 | 18 | 20 |
| Slot is taken | 15 | 18 | 16 | 18 |
| Note too long | 9 | 9 | 12 | 12 |

C looks for the slot again and for the user again, because a `CallContext` has only a key, and for staff also for the member. The
last row never gets that far: the page's form refuses it.

| | B | C |
|---|---|---|
| Pages with 1, 10 or 50 slots | Backroom 7, website 11 | The same pages, and the same queries |
| Only the data of 1, 10 or 50 slots, with what may be done | 1 | 2: one counts, for the number of pages |
| Validations of what was sent | 1 | 2: the page's form, then the command |
| Calls of the service | 1 | 1 |
| Where it says whose slots these are | The forms, Backroom's queryset, the service | Those, and `restrict` for each exposure |
| Branches for each interface in the adapter | None | None, but two operations and two exposures |
| Lines from the form to the service, without comments | 9 | 100, of which 71 describe the operations |
| More to install | Nothing | Engineroom, a prototype without a release |

```sh
python manage.py test integration.tests.measure
python manage.py test integration.tests.measure --settings integration.settings_engineroom
```

## What Engineroom can do that a function can't

C can tell a program what there is, for one user, without a page:

```python
backroom.get(ctx, slot_id).operations
# ({"key": "reserve_for_member", "version": 1, "inputs": [
#     {"key": "note", "type": "text", "required": False, "max_length": 200, …},
#     {"key": "submission_id", "type": "text", "required": True, …}, {"key": "member", "type": "integer", …}]},)
```

It also has versions, a list of fields that doesn't grow with the model, and one log line for each decision.
**Neither page reads any of this.** Backroom and Frontroom have Django forms, and those know more: which slots, and which members.

## What didn't fit

- **One operation for both isn't safe.** A handler can't see which exposure was called. If the input `member` is there for
  staff, it's on the website too, and a manager who is also a member can use it there. `OneOperationTests` shows that. So there
  are two operations over one service. The weaker alternative was to trust the page to leave it out.
- **Two of the four fields can't be described.** Engineroom takes text, whole numbers, dates, yes or no, and fixed choices.
  The submission ID travels as text, and the member as a number, which also keeps the list of members out of the description.
- **A conflict has no reason.** `SlotTaken` and `SubmissionReused` are both conflicts, and one outcome would be equal to the
  other. So only the first is one here, and its words come from the adapter.
- **`allowed` has nothing to say.** If it refused a slot that's taken, a repeated submission would never reach the service.

## When the rules change

The exercise: reservations of the laser cutter need a description of the project, in the note. Other machines don't, and what
was accepted before can still be sent again. [The change as a patch](comparison/laser-cutter.patch), which isn't applied here:

| | B | C |
|---|---|---|
| Files with the rule | `services.py` | `services.py`, and one name in `operations.py` |
| Without the second one | | The new refusal is a server error, not a message. That's on purpose: unknown exceptions aren't hidden |
| Tests that had to change | Five files, only because they reserved the laser cutter without a note | The same, and `test_engineroom.py` |
| Database, forms, pages | Nothing | Nothing |

Then C should *say* that the note is required, since describing is what it's for.
[That is a second patch](comparison/laser-cutter-described.patch), and it **breaks a promise**: Engineroom validates what it
describes before it calls the service. A reservation from before the rule, sent again without a note, is refused and not found.
A new version of the operation would avoid that, if callers keep using the version they started with.

To repeat it, in a clone that you can throw away, from its first folder:

```sh
git apply examples/makerroom-integrated/comparison/laser-cutter.patch            # all tests pass, both ways
git apply examples/makerroom-integrated/comparison/laser-cutter-described.patch  # test_laser fails with Engineroom
```

## Which one to choose

| Choose | If |
|---|---|
| A function that both call | The callers are pages of one Django project. That's Makerroom |
| Engineroom | A program outside the project has to find out what it can do, or kinds of callers with different rights share operations, *and* somebody will read the descriptions. Accept that names still change |
| An endpoint that calls the function | One program needs one operation, and its author can read your documentation |
| Backroom or Frontroom, without either | The question is only where people press the button |

What would reopen this for Makerroom: a terminal at the machine, a partner who books, or an app. With the first of these, compare
again with that caller in it.

## One suggestion for Engineroom

Let the outcome of a conflict carry the exception that the service raised, for trusted code only, as `result` does for
success. The example that needs it is `ConflictTests` in [test_engineroom.py](integration/tests/test_engineroom.py). Nothing was
sent there.

It's still open at `f604b74`, whose package is the same as that of `17d2411`. There, Engineroom's own discovery example has the
same gap: its catalog says which of two conflicts an operation has, and its report says that an operation with both would need more. In Makerroom the cost is one line:
`engineroom_way.py` has to know by itself that a conflict means a slot that's taken.

## The same steps, both ways

[observe.py](integration/tests/observe.py) goes through 30 steps on both pages, mostly ones that end in a refusal, and writes down the answer, the words, what's still
in the form, and what's stored. [A script](../../compatibility/README.md#engineroom-by-hand) does that directly and through Engineroom, and compares. On
28 December 2026 there was no difference, with `17d2411` and with `f604b74`. That doesn't change the advice.

## Not shown

- Time. Queries were counted, and nothing was timed.
- A browser other than Chromium 159, a phone or a screen reader.
- A caller that isn't a page. C was called without one only in tests.
- Whether somebody else finds C easier to change. The exercise was done once, by the agent that wrote both.
