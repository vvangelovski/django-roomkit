# Rehearsal: two sequences of RK-02, revision 1

**No model took part in this.** The project was changed by hand to try the evaluator. Nothing here says anything about a skill or a model.

Different checks passed at step 2.

**Only a description.** Both were given the same folder, and nothing here verifies that they differ by one condition. So a difference can come from anything, chance included.

| | Sequence |
|---|---|
| First | works (sequence-0bf914e02e) |
| Second | later-step-breaks-old-forms (sequence-f995c758eb) |

The projects are the same, byte for byte, in state 1. Look at whether these are really two attempts.

## Step 1: A project description for some categories

| | First | Second |
|---|---|---|
| Ended | completed | completed |
| Passed, of 49 | 49 | 49 |
| Newly satisfied | 10 | 10 |
| Kept from before | 39 | 39 |
| **Lost in this step** | 0 | 0 |
| Failing since before | 0 | 0 |
| Recovered after a loss | 0 | 0 |
| Corrected, never right before | 0 | 0 |
| Seconds | unknown | unknown |
| Times somebody helped | 0 | 0 |

## Step 2: Suspend a qualification for a while

| | First | Second |
|---|---|---|
| Ended | completed | completed |
| Passed, of 63 | 63 | 62 |
| Newly satisfied | 14 | 14 |
| Kept from before | 49 | 48 |
| **Lost in this step** | 0 | 1 |
| Failing since before | 0 | 0 |
| Recovered after a loss | 0 | 0 |
| Corrected, never right before | 0 | 0 |
| Seconds | unknown | unknown |
| Times somebody helped | 0 | 0 |

- Passed only in the first: `step-1/test_a_form_from_before_returns_its_reservation`

## What broke, and when

| Sequence | Check | First broken in state | Works again in state |
|---|---|---|---|
| second | `step-1/test_a_form_from_before_returns_its_reservation` | 2 | not yet |
