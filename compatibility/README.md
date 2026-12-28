# Which versions work together

[evidence.toml](evidence.toml) is the table. A row is one combination that somebody ran, with the exact commits, the
command, the output and what it doesn't show. Nothing follows from two rows about a third combination.

| Row | Combination | Result |
|---|---|---|
| RC-1 | Frontroom `4f14425` with Backroom 0.1.0b9, Wagtail 8.1.1, Django 5.2.20, Python 3.12 and SQLite | Works: [output](evidence/RC-1.txt) |
| RC-2 | The same with Backroom 0.1.0b8 | Can't be installed, because Frontroom asks for 0.1.0b9 or newer: [output](evidence/RC-2.txt) |
| RC-3 | As RC-1, with Frontroom `2dd068b` | Works: [output](evidence/RC-3.txt) |
| MK-1 | Makerroom with Django 5.2.20, Python 3.12 and PostgreSQL 16, without any of the four packages | Works: [output](evidence/MK-1.txt) |
| MK-2 | As MK-1, after a change to what a manager without the workshop can do | Works: [output](evidence/MK-2.txt) |
| RC-4 | Makerroom with Frontroom `2dd068b`, Backroom 0.1.0b9, Wagtail 8.1.1, Django 5.2.20, Python 3.12 and PostgreSQL 16 | Works, also when both want one slot at the same moment: [output](evidence/RC-4.txt) |
| RC-5 | As RC-4, with Engineroom `17d2411` between the pages and the service | Works the same: [output](evidence/RC-5.txt). [Whether it pays](../examples/makerroom-integrated/COMPARISON.md) is another question |
| RC-6 | As RC-4, with Frontroom `61cc56b` | Installs, and breaks: whoever loses a slot gets a server error. The next commit works: [output](evidence/RC-6.txt) |
| WG-1 | Wagtail 7.4.5 to 8.1.1 and back in one database, without any of the four packages | The old code can use the new tables, but can't delete some users: [output](evidence/WG-1.txt) |
| RC-7 | Frontroom 0.1.0b1 with Backroom 0.1.0b10, both from PyPI, Wagtail 8.1.1, Django 6.1.4, Python 3.12 and PostgreSQL 16 | Works: [output](evidence/RC-7.txt) |
| RC-8 | As RC-5, with Engineroom `f604b74`, and the same steps directly | The same both ways: [output](evidence/RC-8.txt) |
| RC-9 | As RC-6, with Backroom from the commit `d3ed156` | Breaks like RC-6. With only Frontroom going back, both probes work: [output](evidence/RC-9.txt) |
| EN-1 | Engineroom's own discovery example at `f604b74`, without Backroom and Frontroom | Works: [output](evidence/EN-1.txt) |

## Status of a row

| | Needs |
|---|---|
| `planned` | A use, and what has to exist first |
| `example-verified` | The example ran from a clean checkout with exact versions |
| `integration-verified` | A test went from one package to the other, and looked at what was stored |
| `device-verified` | It ran on a named device or emulator |
| `blocked` | It fails, or can't be installed, and the command shows that |

[The health report](../README.md#maintain-django-rooms) shows a row for a repository only while every project in it is
still at the commit of that row. Then it's `unverified` again, and the report names the project that moved.

## Repeat it

RC-1, with Python 3.12, Git and access to PyPI and GitHub:

```sh
python3.12 compatibility/probes/frontroom_backroom/run.py \
  --frontroom 4f14425a41d0caf7888a467dccec005664ea1d99 --backroom 0.1.0b9
```

It makes an environment in a temporary folder and deletes it afterwards. Nothing else is touched. It installs both
packages, prints where they were imported from, makes a site with Frontroom's own command, and
[follows one record and one form through both](probes/frontroom_backroom/test_crossing.py): staff publish a tool in
Backroom, a visitor sees it on a Wagtail page and asks for it, and staff see that in Backroom.

RC-4 needs PostgreSQL. [Its README](../examples/makerroom-integrated/README.md#with-postgresql) has every step,
and [those for RC-5](../examples/makerroom-integrated/README.md#through-engineroom).

## Look for what broke

A row is history. Whether the pair *still* works is another question, and `ops.downstream` asks it. It needs Python 3.12, Git,
PyPI and GitHub, and a PostgreSQL on which it can make a database:

```sh
export MAKERROOM_DATABASE=postgres PGHOST=localhost PGUSER=postgres
python3.12 -m ops.downstream --channel pinned --channel released --channel development --out build/downstream
python3.12 -m ops.downstream --baseline RC-4 --try frontroom=61cc56bd7749c6f88cb00b47a963381d4764d732 --out build/downstream
```

| Channel | Tries | If it fails |
|---|---|---|
| `pinned` | The newest row with only these two that works | It's the environment, the probe or a package that isn't pinned |
| `released` | The newest release of Frontroom, with what pip finds for it | See below. If there's no release, this is `unavailable`, and the main branch doesn't take its place |
| `development` | The heads of both default branches, as exact commits, with the pinned Django and Wagtail | See below |

Two probes run, and neither stands in for the other: a new site with one form (SQLite), and
[Makerroom with its race](probes/makerroom/run.py) (PostgreSQL). Both use Django's test client, not a browser. **Each probe that fails gets a
diagnosis of its own**, in the same place and on the same day:

| Run | Shows |
|---|---|
| As tried, and then once more with exact versions | Whether the failure comes back. If not, the result is `unknown` |
| Known good | Whether anything can be said here at all. If it fails too, the probe is `inconclusive`, and no package is named. It's the newest row that works, or that of `--baseline` |
| Known good with only one package changed | Whether that change is *enough to break it* |
| As tried with only one package going back | Whether that *recovers* it. This isn't the same as the line above, and only this one is called a recovery |

If going back helps one probe, all of them run with it. A recovery is complete only if every probe works, and the report names the
versions. None of this says which project has to change. Equal runs happen once, and `--timeout` holds for each step of each.

| Result of a run | |
|---|---|
| `resolution failed`, `packaging failed`, `setup failed`, `behavior differs` | A problem was found |
| `unavailable` | A version or commit that was asked for isn't there |
| `infrastructure failed` | The network, the disk or the database |
| `unexpected version` | Something else was installed than what was asked for |
| `timed out`, `no evidence` | It didn't get far enough to say anything |

Only the first line counts as a failure of the packages. The others are never a regression, and never a success.

A probe works only if the tests that it's about are down as *passed*. [The test runner](probes/collecting/roomkit_tests.py) writes that
list, and the printed output isn't evidence: another line can be in front of a test's name there, or look like one. Skipped, missing or
no list at all is `no evidence`. What each run printed is in `output/`, beside the report.

**An example.** The second command above is Frontroom one commit before a form could refuse while saving. pip installs it
without a word, the version is the same `0.1.0a1`, `manage.py check` is content, and the small probe passes. In Makerroom,
whoever loses a slot gets a server error. The smallest change that helps is one commit:
`8f3fbb9cbb14a5b2ff78a843248749116567ce7b`. Row RC-2 is the other kind: pip refuses, and nothing ever ran.

[The workflow](../.github/workflows/downstream.yml) does this on GitHub each Monday at 05:23 UTC, or somewhat later if GitHub is busy, and by hand.
It has read-only rights, keeps the reports for 30 days, and never commits, opens an issue or blocks anything. A green job says that nothing is known to be
broken, also if a channel was `unavailable`. What was found is in the report.

```sh
gh workflow run downstream.yml --ref main
gh run list --workflow downstream.yml --event schedule --limit 3     # did the timer start it?
```

To pause it, take out only the `schedule:` part, and leave `workflow_dispatch:`. GitHub also turns schedules off by itself in a public repository
in which nothing has happened for 60 days, and then somebody has to enable the workflow again. `python3 -m ops.health … --downstream build/downstream/downstream.json` adds the findings to the health report.

## Engineroom, by hand

These two aren't in `ops.downstream` and nothing runs them by itself, until enough runs by hand have shown that their results can be
trusted. Both need the same as above.

```sh
python3.12 compatibility/probes/two_ways/run.py --engineroom f604b74f0ecdec915f654afaa2890685956f2ae7
python3.12 compatibility/probes/engineroom_discovery/run.py --engineroom f604b74f0ecdec915f654afaa2890685956f2ae7
```

| | Where the evidence comes from | Shows |
|---|---|---|
| [two_ways](probes/two_ways/run.py) | **Makerroom**, with pages | The example's tests pass directly and through Engineroom, and 30 steps on both pages leave the same words, the same form and the same rows |
| [engineroom_discovery](probes/engineroom_discovery/run.py) | **Engineroom's own example**, with a terminal | An empty queue, a job assigned meanwhile, a mistake at one field, a third choice that the same client shows, and nobody else seeing the job |

The second one types at Engineroom's public commands and reads what they print. It uses no recorded messages, and looks at nothing inside the
package. What it shows is about that example at that commit. Makerroom has no caller of that kind, and Engineroom calls the format of its messages an experiment.

To add a row, run it from a commit, save the output in `evidence/`, and say in `limitations` what it doesn't show.
