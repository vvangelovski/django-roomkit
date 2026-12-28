# Ecosystem health

Observed at 2026-01-15T12:00:00Z (UTC). Schema 1. The collection is complete.

Tests are those of the default branch at the exact commit. Checks of pull requests are listed apart.

| Repository | Tests | Commit | Open pull requests | Next step |
|---|---|---|---|---|
| [example/broken-tests](https://github.com/example/broken-tests) | failed | [aaaaaaa](https://github.com/example/broken-tests/commit/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa) | 0 | Fix ci.yml on main: The latest run ended with failure. |
| [example/empty](https://github.com/example/empty) | unknown | none | 0 | Get test evidence for the head of main. The repository has no commits yet. |
| [example/renamed-branch](https://github.com/example/renamed-branch) | passed | [1111111](https://github.com/example/renamed-branch/commit/1111111111111111111111111111111111111111) | 0 | Look at full.yml, which isn't a test workflow: The latest run ended with timed\_out. |
| [example/stale-success](https://github.com/example/stale-success) | unknown | [ddddddd](https://github.com/example/stale-success/commit/dddddddddddddddddddddddddddddddddddddddd) | 0 | Get test evidence for the head of main. ci.yml: No run for ddddddd. |
| [example/untested-branch](https://github.com/example/untested-branch) | unknown | [bbbbbbb](https://github.com/example/untested-branch/commit/bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb) | 1 | Review pull request \#7, whose own checks passed. main has no test evidence. ci.yml: The workflow file doesn't exist at this commit. |
| [example/rerunning](https://github.com/example/rerunning) | pending | [fffffff](https://github.com/example/rerunning/commit/ffffffffffffffffffffffffffffffffffffffff) | 0 | Wait for the tests of main, and collect again. |
| [example/healthy](https://github.com/example/healthy) | passed | [2222222](https://github.com/example/healthy/commit/2222222222222222222222222222222222222222) | 0 | Nothing to do. |

## Do they work together, and do the skills help?

Green tests above answer neither. These come from runs that somebody made and wrote down.

### Combinations tried now

Tried at 2026-12-28T12:00:00Z (UTC).

**pinned: works.** Everything that the probes look at works.

- Versions: frontroom 2dd068bbc96d5973d8e45c1cd35cc7d2bf21e774, backroom 0.1.0b9, django 5.2.20, wagtail 8.1.1. Known good: RC-4
- frontroom\_backroom: works, on SQLite 3.45.1, with Django 5.2.20, wagtail 8.1.1, django-backroom 0.1.0b9, frontroom 0.1.0a1 at 2dd068b
- makerroom: works, on PostgreSQL 16.16 \(Ubuntu 16.16-0ubuntu0.24.04.1\), with Django 5.2.20, wagtail 8.1.1, django-backroom 0.1.0b9, frontroom 0.1.0a1 at 2dd068b

**released: unavailable.** Not tried: frontroom isn't published on PyPI, and its main branch isn't a release. This is no regression.

**development: incompatible.** frontroom\_backroom: works. makerroom: behavior differs, twice, and the known good versions work here. Changing only frontroom from 2dd068bbc96d5973d8e45c1cd35cc7d2bf21e774 to 61cc56bd7749c6f88cb00b47a963381d4764d732 is enough to break it \(behavior differs\). Verified recovery: the failing combination with only frontroom going back from 61cc56bd7749c6f88cb00b47a963381d4764d732 to 2dd068bbc96d5973d8e45c1cd35cc7d2bf21e774 works in every probe \(frontroom\_backroom: works, makerroom: works\). This doesn't say which side has to change.

- Versions: frontroom 61cc56bd7749c6f88cb00b47a963381d4764d732, backroom d3ed156d9c95fdd6a5ee41b6e44ba0b714769ec7, django 5.2.20, wagtail 8.1.1. Known good: RC-4
- frontroom\_backroom: works, on SQLite 3.45.1, with Django 5.2.20, wagtail 8.1.1, django-backroom 0.1.0b9 at d3ed156, frontroom 0.1.0a1 at 61cc56b
- makerroom: behavior differs, on PostgreSQL 16.16 \(Ubuntu 16.16-0ubuntu0.24.04.1\), with Django 5.2.20, wagtail 8.1.1, django-backroom 0.1.0b9 at d3ed156, frontroom 0.1.0a1 at 61cc56b
- Verified recovery: frontroom from 61cc56bd7749c6f88cb00b47a963381d4764d732 to 2dd068bbc96d5973d8e45c1cd35cc7d2bf21e774

### Django 6.2, before its release

Tried at 2026-12-28T12:00:00Z (UTC), with Django dddddddddddddddddddddddddddddddddddddddd from django/django main. The control is RC-4. This is about a version that isn't released, and it doesn't change what is said about released versions.

**primary: regression.** frontroom\_backroom: works. makerroom: behavior differs, twice, and the known good versions work here. Changing only django from 5.2.20 to dddddddddddddddddddddddddddddddddddddddd is enough to break it \(behavior differs\). Verified recovery: with only django back from dddddddddddddddddddddddddddddddddddddddd to 5.2.20, frontroom\_backroom: works, makerroom: works. This doesn't say which side has to change.

- frontroom\_backroom: works, and the control works, on an unknown database. New kinds of deprecation warnings: 1
- makerroom: behavior differs, and the control works, on an unknown database. New kinds of deprecation warnings: 1

Not covered:

- Engineroom wasn't tried. Name a commit of it with --engineroom.
- Fieldroom wasn't tried. Name a commit of it with --fieldroom.
- No browser, phone or screen reader: every probe uses Django's test client.
- One Python and one version of each database, those of the runs below.
- A project that already has data. Every database is new, also when going back to the Django from before.

### Combinations tried before

Each is about its own commits. Only a current one says something about today's.

| Row | Date | Result | Commits | Database | Current | |
|---|---|---|---|---|---|---|
| EX-1 | 2026-01-10 | integration-verified | healthy 2222222, renamed-branch 1111111 | PostgreSQL 16 | yes | A made-up pair at the commits that are today's heads. |
| EX-2 | 2026-01-09 | blocked | healthy 4444444 | PostgreSQL 16 | no, history | A made-up pair that didn't work, before one of them changed. |

### Skills

| Task | Revision | Skill | Real pairs | Valid | Reviewed | Older revisions | Rehearsal, synthetic |
|---|---|---|---|---|---|---|---|
| EX-01 | 1 | example-skill | 0 | 0 | 0 | 0 | 2 of 2 as expected, 2026-01-10, Roomkit 3333333 |
| EX-02 | 2 | none, it isn't in pairs | n/a | n/a | n/a | n/a | none on record |

A rehearsal tries the evaluator with submissions made by hand. It says nothing about a skill.

### Not known

- Whether the combination released works: unavailable.
- Whether the branches moved since development was tried. This report didn't read them.
- Whether example-skill helps. EX-01, revision 1 has 0 of 5 valid pairs with an independent review.
- Whether the evaluator of EX-02, revision 2 works. No rehearsal is on record.

## example/broken-tests

Next step (high): Fix ci.yml on main: The latest run ended with failure. [Evidence](https://github.com/example/broken-tests/actions/runs/1001)

Tests of main: **failed**. 1 of 1 test workflows: failed.

- [.github/workflows/ci.yml](https://github.com/example/broken-tests/actions/runs/1001): **failed**. The latest run ended with failure. Event push, attempt 1, commit aaaaaaa. Last success, for history only: [9999999](https://github.com/example/broken-tests/actions/runs/1003).

Other workflows, which don't count as tests:

- [.github/workflows/publish.yml](https://github.com/example/broken-tests/actions/runs/1002): **passed**. The latest run ended with success. Event push, attempt 1, commit aaaaaaa.

- Latest release: [v1.2.0](https://github.com/example/broken-tests/releases/tag/v1.2.0)
- Skills: none in the inventory
- Compatibility of this commit: unverified

## example/empty

Next step (medium): Get test evidence for the head of main. The repository has no commits yet.

Tests of main: **unknown**. The repository has no commits yet.

- Latest release: none
- Skills: none in the inventory
- Compatibility of this commit: unverified

## example/renamed-branch

Next step (medium): Look at full.yml, which isn't a test workflow: The latest run ended with timed\_out. [Evidence](https://github.com/example/renamed-branch/actions/runs/1008)

Tests of trunk: **passed**. 1 of 1 test workflows: passed.

- [.github/workflows/ci.yml](https://github.com/example/renamed-branch/actions/runs/1007): **passed**. The latest run ended with success. Event push, attempt 1, commit 1111111.

Other workflows, which don't count as tests:

- [.github/workflows/full.yml](https://github.com/example/renamed-branch/actions/runs/1008): **failed**. The latest run ended with timed\_out. Event schedule, attempt 1, commit 1111111.

- Latest release: none
- Skills: none in the inventory
- Compatibility of this commit: integration-verified, row EX-1

## example/stale-success

Next step (medium): Get test evidence for the head of main. ci.yml: No run for ddddddd. [Evidence](https://github.com/example/stale-success/commit/dddddddddddddddddddddddddddddddddddddddd)

Tests of main: **unknown**. 1 of 1 test workflows: unknown.

- .github/workflows/ci.yml: **unknown**. No run for ddddddd. Last success, for history only: [eeeeeee](https://github.com/example/stale-success/actions/runs/1005).

- Latest release: none
- Skills: none in the inventory
- Compatibility of this commit: unverified

## example/untested-branch

Next step (medium): Review pull request \#7, whose own checks passed. main has no test evidence. ci.yml: The workflow file doesn't exist at this commit. [Evidence](https://github.com/example/untested-branch/pull/7)

Tests of main: **unknown**. 1 of 1 test workflows: unknown.

- .github/workflows/ci.yml: **unknown**. The workflow file doesn't exist at this commit.

| Pull request | Title | Draft | Commit | Its own checks |
|---|---|---|---|---|
| [\#7](https://github.com/example/untested-branch/pull/7) | Prototype \| first &lt;milestone&gt; | no | ccccccc | passed [run](https://github.com/example/untested-branch/actions/runs/1004) |

- Latest release: none
- Skills: none in the inventory
- Compatibility of this commit: unverified

## example/rerunning

Next step (low): Wait for the tests of main, and collect again.

Tests of main: **pending**. 1 of 1 test workflows: pending.

- [.github/workflows/ci.yml](https://github.com/example/rerunning/actions/runs/1006): **pending**. The latest run is in progress. Event push, attempt 2, commit fffffff.

- Latest release: none
- Skills: none in the inventory
- Compatibility of this commit: unverified

## example/healthy

Next step (none): Nothing to do.

Tests of main: **passed**. 1 of 1 test workflows: passed.

- [.github/workflows/ci.yml](https://github.com/example/healthy/actions/runs/1009): **passed**. The latest run ended with success. Event push, attempt 1, commit 2222222.

- Latest release: [v0.1.0b1](https://github.com/example/healthy/releases/tag/v0.1.0b1) (prerelease)
- Skills: skills/healthy/SKILL.md (present)
- Compatibility of this commit: integration-verified, row EX-1
