---
name: roomkit-test
description: Use when a Django operation changes something that people compete for or may send twice - "can two people book the same slot?", "what if they click twice?", "a manager lost access while the form was open", "we moved this behind another layer, is it still safe?" - to name the invariant, prove it with a deterministic race on the real database, and test repeated requests and withdrawn rights. Not for a page that only shows data, and not for load or speed.
---

# How do I prove that this holds when it matters?

The result is one invariant in a sentence, and a few tests that fail when what protects it is taken away.

## You need

- One function that decides and writes. If the rules are in several places, start with
  [roomkit-integrate](../roomkit-integrate/SKILL.md).
- The kind of database that production uses, in a copy that you can throw away. SQLite has no row locks, so there these tests
  are skipped, and a green run shows nothing about them.
- The real addresses or calls of every interface that leads to the function.

## Steps

1. **Write down the invariant** as something you can count afterwards: "a slot has at most one claim". Not "booking works".
   Then ask what else has to be true: who acted, for whom, and what the loser gets.
2. **Find what protects it.** A constraint, a lock, a check after the lock? List each. More than one can be enough alone, and
   then a test has to take away all of them before it fails.
3. **Make the race wait, not hope.** [The pattern](#the-pattern) holds the row, starts both requests on connections of their own,
   and goes on when the *database* reports that both wait. Bound every wait, and fail when it ends.
4. **Don't say who wins.** Check that exactly one did, that what's stored is theirs, and that the other got an answer they can use.
   Then let each interface lose once, without a race.
5. **Send it again.** The same ID with the same content gives the first outcome, and one row. With other content it's refused.
   Do it when the thing is already taken, too: whatever filters out what is taken also filters out the retry.
6. **Take the right away**, three times:
   - before an old request is sent again: they get what a stranger gets;
   - while the request waits for the lock: nothing is stored;
   - after it was allowed and before it's finished: the withdrawal waits, and the request counts.
7. **Ask without the page.** A form that only offers what's allowed hides what the layer below would accept. Call that layer with
   somebody else's ID, another workspace, and an input that isn't theirs.
8. **Run the same tests on every way** that leads there, chosen by settings. Add one test that says which way it was, or the same
   way can run twice and look like two.
9. **Break it on purpose.** Take out one check at a time, in a copy, and run the tests. A check whose removal nobody notices has no
   test.

## The pattern

[racing.py](../../examples/makerroom/bookings/tests/racing.py) has the whole of it. In short:

```python
with transaction.atomic():
    list(Slot.objects.select_for_update().filter(pk=slot.pk))     # hold it
    calls = [Call(send_from_first_page), Call(send_from_second_page)]  # threads, each closes its connections
    wait_until_blocked(2)     # asks pg_locks until both wait, for at most ten seconds
answers = [call.result() for call in calls]                      # now they go on
assert SlotClaim.objects.count() == 1
```

It needs a `TransactionTestCase`: in a `TestCase`, other connections don't see the data. Clear PostgreSQL's snapshot of its
activity before you ask again, or a connection that came later isn't counted. For locks and what they cover, read
[Django's documentation](https://docs.djangoproject.com/en/5.2/ref/models/querysets/#select-for-update) and
[PostgreSQL's](https://www.postgresql.org/docs/16/explicit-locking.html).

## A test that looks right and isn't

```python
def test_two_people_cannot_reserve(self):
    self.assertEqual(self.post(ada).status_code, 302)
    self.assertEqual(self.post(ben).status_code, 422)
```

The second begins when the first is done. This passes with no lock and no constraint, if there's only
`if slot.taken: refuse`. It's a good test of the *message* and says nothing about the race. Two threads with `sleep()` aren't
better: they pass when the computer is slow.

## Check it

- [ ] The invariant is one sentence, and a test counts it in the database.
- [ ] The race ran and wasn't skipped. The output names the database.
- [ ] It fails without what protects the invariant.
- [ ] Every interface has lost once, and showed something useful.
- [ ] A repeated request, a changed one, and one from somebody who has lost the right.
- [ ] Refusals name nobody and say nothing about records of others.
- [ ] Evidence is kept apart: test client, race in the database, and a real browser. Green requests don't show a browser.
- [ ] What was skipped or not tried is written down.

## Example

Makerroom has one invariant, two interfaces and two ways to the service:
[the race](../../examples/makerroom-integrated/integration/tests/test_races.py),
[withdrawn rights](../../examples/makerroom/bookings/tests/test_races.py),
[which way it went](../../examples/makerroom-integrated/integration/tests/test_ways.py) and
[calls without a page](../../examples/makerroom-integrated/integration/tests/test_engineroom.py). Step 9 found two gaps there on
28 December 2026: nothing noticed when the website lost its limit to the member's own workshops, or when it was given the
operation for staff. The pages hid both. Whether this skill helps others hasn't been measured.
