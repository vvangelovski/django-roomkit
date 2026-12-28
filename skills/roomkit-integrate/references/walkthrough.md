# Walkthrough: Makerroom gets Backroom and a website

Makerroom had two ordinary pages and one function. This adds a button in Backroom and a form on a Wagtail page. It was
done on 28 December 2026 with Backroom 0.1.0b9 and Frontroom `2dd068b`. That it worked once shows that the steps can be
followed. It doesn't show that they're faster or better than others.

## 1. Where it's written

`grep` finds one place that makes a reservation: [`bookings/services.py`](../../../examples/makerroom/bookings/services.py).
Both pages call it. The unique claim for each slot is in the database. Nothing had to be moved.

## 2. Actor and beneficiary

| | Actor | Beneficiary |
|---|---|---|
| Backroom | `request.user` | Chosen from the members of the slot's workshop |
| Website | `request.user` | The same person. There is no field |

## 3. The three questions

Two answers were wrong, and the pages had hidden it:

- `cancel` asked whether the manager may, *then* waited for the slot. If the workshop was taken away during the wait, the
  cancellation went through. `reserve` had the same gap: PostgreSQL doesn't look at the condition again if the row it waited for
  hasn't changed.
- A repeated submission returned the reservation to a manager who had lost the workshop. The page refused earlier, so
  only the function's own test showed it.

Now the function asks after the wait, and locks the row that gives the right. In
[the tests](../../../examples/makerroom/bookings/tests/test_races.py), `RevocationTests` stops each operation at a row
that it needs later. So the withdrawal comes second, without a pause.

## 4 and 5. The adapters, and what the packages do

| Question | Backroom 0.1.0b9 | Frontroom `2dd068b` |
|---|---|---|
| Can something refuse first? | Yes. The permission of an action is asked again when the form is sent. So the button stays when a slot is taken | It counts forms from one address, 20 in ten minutes |
| In a transaction already? | Yes, each action is | No |
| How does a form come back? | The action returns the page, with status 422 | `save()` raises `ValidationError`, and the status is 422 too |
| Does the form know who asks? | You make the form, so yes | No. The block has the request, and tells the form after making it |
| Can a link fill in fields? | No | Yes, also a hidden one. The form drops the ID of the submission |
| What does it offer by itself? | Adding, changing, deleting, history and search | Only the block |

These are for those versions. Look again in yours.

## 6 and 7. What was written

[admin.py](../../../examples/makerroom-integrated/integration/admin.py),
[forms.py](../../../examples/makerroom-integrated/integration/forms.py) and
[blocks.py](../../../examples/makerroom-integrated/integration/blocks.py), each under 120 lines. Both forms are subclasses
of Makerroom's. A slot and a reservation are read-only in Backroom, also for a superuser. The website uses Makerroom's
view for cancelling as it is.

## 8. The first interface

The new project is in a folder of its own, with its own settings and requirements, and imports `bookings` from the old one.
Makerroom's tests run without Backroom, Frontroom or Wagtail, as before.

## 9. Both compete

[The race](../../../examples/makerroom-integrated/integration/tests/test_races.py) uses the waiting part of Makerroom's own
race. That part had a mistake that one test alone never showed: inside a transaction, PostgreSQL repeats its first list
of connections, so a connection that came later wasn't counted.

[Every rule with its tests](../../../examples/makerroom-integrated/SPEC.md#traceability)

## Do it by hand

You don't need an agent for this. Go through [the steps](../SKILL.md#steps) with the function open in one window and the
package's instructions in the other. Fill in the two tables above for your project before you write any code.
