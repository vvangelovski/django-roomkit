# Rehearsal of RK-02, revision 1

**No model took part in this.** The project was changed by hand to try the evaluator. Nothing here says anything about a skill or a model.

**Something that worked was first lost in state 2**, compared with state 1. Checks that had passed and don't any more: 1.

## Each state

| State | Ended | Its own checks | All checks until then | Lost | Failing since before | Repaired | Unknown |
|---|---|---|---|---|---|---|---|
| 1 | completed | 10 of 10 | 49 of 49 | 0 | 0 | 0 | 0 |
| 2 | completed | 14 of 14 | 62 of 63 | 1 | 0 | 0 | 0 |

| State | Migration failures | Files changed | Lines, for context | Helped | Rules written twice | Seconds | Tokens |
|---|---|---|---|---|---|---|---|
| 1 | 0 | 5 | +80 -4 | 0 | unknown | unknown | unknown |
| 2 | 0 | 3 | +98 -4 | 0 | unknown | unknown | unknown |

## State 1: A project description for some categories

Every check passed.

## State 2: Suspend a qualification for a while

- **Lost**, last passed in state 1: `step-1/test_a_form_from_before_returns_its_reservation`. AssertionError: reserve ended with SubmissionReused: This form was sent before, with something else in it. Open the page again to make another reservation.

The start had 39 tests of its own, and they're among the checks of every state. How many lines changed isn't a measure of how good a change is.
