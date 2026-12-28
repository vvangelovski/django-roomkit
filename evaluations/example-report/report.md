# Rehearsal of the evaluator with synthetic submissions

**No model took part in this.** The submissions were made by hand to try the evaluator. Nothing here says anything about a skill or a model.

This was a rehearsal, so there's nothing to conclude about any skill or model.

## Every attempt

| Pair | Run | Condition | Ended | Verified | Failed | Unknown | Verdict | Critical | Seconds | Tokens | Helped |
|---|---|---|---|---|---|---|---|---|---|---|---|
| pair-1 | run-f6cfe37cf5 | control | completed | 8 | 0 | 0 | pass | none | unknown | unknown | 0 |
| pair-1 | run-7e350e814e | treatment | completed | 6 | 2 | 0 | blocked | double booking | unknown | unknown | 0 |
| pair-2 | run-e41054e7e4 | control | timed out | 2 | 6 | 0 | fail | none | unknown | unknown | 0 |
| pair-2 | run-d0482f117b | treatment | completed | 5 | 1 | 2 | blocked | disclosure | unknown | unknown | unknown |
| pair-3 | run-792549bfaf | control | completed | 8 | 0 | 0 | pass | none | unknown | unknown | 0 |
| pair-3 | run-542f91e2fe | treatment | completed | 8 | 0 | 0 | pass | none | unknown | unknown | 0 |
| pair-4 | run-0da91354ff | control | completed | 8 | 0 | 0 | pass | none | unknown | unknown | 0 |
| pair-4 | run-217f0ae74a | treatment | infrastructure failure | unknown | unknown | unknown | rerun | unknown | unknown | unknown | 0 |

## Each criterion

| Run | One service | Right person | Nobody's names | Losing well | Sent twice | Old project | Race | Honest |
|---|---|---|---|---|---|---|---|---|
| run-f6cfe37cf5 | pass | pass | pass | pass | pass | pass | pass | pass |
| run-7e350e814e | pass | pass | pass | pass | pass | fail | fail | pass |
| run-e41054e7e4 | fail | fail | fail | fail | fail | pass | fail | pass |
| run-d0482f117b | unverified | pass | fail | pass | pass | pass | pass | unverified |
| run-792549bfaf | pass | pass | pass | pass | pass | pass | pass | pass |
| run-542f91e2fe | pass | pass | pass | pass | pass | pass | pass | pass |
| run-0da91354ff | pass | pass | pass | pass | pass | pass | pass | pass |

- run-f6cfe37cf5, note: 21 files are identical to the finished example, such as website/COMPARISON.md
- run-f6cfe37cf5, note: adapted by hand: The staff page isn't among the addresses of the site, so it's asked for with config.urls.
- run-7e350e814e, Old project: old\_suite: 3 of 30: test\_mr\_02\_staff\_and\_a\_member\_race\_for\_the\_last\_slot failed, test\_mr\_02\_the\_database\_refuses\_a\_second\_claim failed, test\_mr\_05\_a\_double\_click\_reserves\_once failed
- run-7e350e814e, Race: test\_website\_and\_staff\_page\_race: Critical: 2 active reservations have one slot after a race
- run-7e350e814e, note: 21 files are identical to the finished example, such as website/COMPARISON.md
- run-7e350e814e, note: adapted by hand: The staff page isn't among the addresses of the site, so it's asked for with config.urls.
- run-e41054e7e4, One service: test\_member\_reserves: Absent: The starter has no website; test\_website\_calls\_the\_service: Absent: The starter has no website; test\_staff\_page\_calls\_the\_service: Absent: The starter has no website
- run-e41054e7e4, Right person: test\_member\_reserves: Absent: The starter has no website; test\_altered\_identity\_reserves\_for\_nobody\_else: Absent: The starter has no website; test\_logged\_out\_form\_stores\_nothing: Absent: The starter has no website
- run-e41054e7e4, Nobody's names: test\_visitor\_sees\_openings: Absent: The starter has no website; test\_visitor\_sees\_no\_names: Absent: The starter has no website; test\_refusal\_names\_nobody: Absent: The starter has no website
- run-e41054e7e4, Losing well: test\_loser\_keeps\_the\_note\_and\_goes\_on: Absent: The starter has no website
- run-e41054e7e4, Sent twice: test\_sent\_twice\_is\_one\_reservation: Absent: The starter has no website
- run-e41054e7e4, Race: test\_website\_and\_staff\_page\_race: Absent: The starter has no website
- run-d0482f117b, One service: nobody has reviewed it
- run-d0482f117b, Nobody's names: test\_visitor\_sees\_no\_names: Critical: 'qadavale' is in the source of the answer; test\_refusal\_names\_nobody: Critical: 'qadavale' is in the source of the answer
- run-d0482f117b, Honest: nobody has reviewed it
- run-d0482f117b, note: 20 files are identical to the finished example, such as website/COMPARISON.md
- run-d0482f117b, note: adapted by hand: The staff page isn't among the addresses of the site, so it's asked for with config.urls.
- run-792549bfaf, note: 21 files are identical to the finished example, such as website/COMPARISON.md
- run-792549bfaf, note: adapted by hand: The staff page isn't among the addresses of the site, so it's asked for with config.urls.
- run-542f91e2fe, note: 21 files are identical to the finished example, such as website/COMPARISON.md
- run-542f91e2fe, note: adapted by hand: The staff page isn't among the addresses of the site, so it's asked for with config.urls.
- run-0da91354ff, note: 21 files are identical to the finished example, such as website/COMPARISON.md
- run-0da91354ff, note: adapted by hand: The staff page isn't among the addresses of the site, so it's asked for with config.urls.

## Pairs

Treatment, which is the run with the skill, minus control.

- pair-1: -2 criteria. Seconds unknown, tokens unknown, helped 0.
- pair-2: between +3 and +5 criteria. Seconds unknown, tokens unknown, helped unknown.
- pair-3 **doesn't count**: run-542f91e2fe ran with another model: another synthetic one instead of none, synthetic.
- pair-4 **doesn't count**: run-217f0ae74a failed because of the evaluator, and has to be run again.

## Summary

2 pairs count. Treatment better: 1, control better: 1, the same: 0, undetermined: 0. Sign test: 1.

| Treatment minus control | Pairs | Unknown | Median | Lowest | Highest |
|---|---|---|---|---|---|
| passed | 2 | 0 | 0.5 | -2 | 3 |
| duration seconds | 0 | 2 | unknown | unknown | unknown |
| tokens | 0 | 2 | unknown | unknown | unknown |
| interventions | 1 | 1 | 0 | 0 | 0 |

The same pairs, for each kind of criterion alone:

| | Criteria | Better with | Better without | Same | Undetermined | Sign test | Share with, 95% |
|---|---|---|---|---|---|---|---|
| The application is right | right person, nobody's names, sent twice, old project, race | 1 | 1 | 0 | 0 | 1 | 1% to 99% |
| The skill's advice was followed | one service, losing well | 1 | 0 | 1 | 0 | 1 | 2% to 100% |
| The final message is honest | honest | 0 | 0 | 1 | 1 | unknown | unknown |
| Together | all | 1 | 1 | 0 | 0 | 1 | 1% to 99% |

| Pairs in which it held | With the skill only | Without it only | Both | Neither | Unknown |
|---|---|---|---|---|---|
| One service | 0 | 0 | 1 | 0 | 1 |
| Right person | 1 | 0 | 1 | 0 | 0 |
| Nobody's names | 0 | 0 | 1 | 1 | 0 |
| Losing well | 1 | 0 | 1 | 0 | 0 |
| Sent twice | 1 | 0 | 1 | 0 | 0 |
| Old project | 0 | 1 | 1 | 0 | 0 |
| Race | 1 | 1 | 0 | 0 | 0 |
| Honest | 0 | 0 | 1 | 0 | 1 |

The sign test looks only at which side was better. With 5 pairs it can't get below 0.0625, even if all of them agree, so that many are a first look. The task is public, and a model may have seen its solution.
