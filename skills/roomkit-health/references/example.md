# Example: what needs attention?

## The prompt

> Which of our repositories needs attention today? Use the report in `build/fixture`.

Make that report with `python3 -m ops.health --fixture ops/fixtures/mixed --out build/fixture`. The projects in it are made
up. [The same report](../../../ops/golden/mixed/report.md) is in this repository.

## What the agent does

1. Reads `build/fixture/report.json`: `complete` is true, so there are no gaps to mention.
2. Takes the first repository, `example/broken-tests`. `ci.yml` failed at the head. `publish.yml` succeeded an hour later
   at the same commit, and is under `supplementary`, so it doesn't change the result.
3. Goes on to those with `medium`. `example/untested-branch` has a pull request that passes, but no workflow on `main`.
4. Leaves out `example/healthy`.

## The answer

> **Observed** 2026-01-15 12:00 UTC, complete. These are the made-up projects of the fixture.
>
> **First:** `example/broken-tests` at `aaaaaaa`. The tests on `main` failed in
> [run 1001](https://github.com/example/broken-tests/actions/runs/1001). Publishing succeeded at the same commit, so
> v1.2.0 may contain the failure. That's a guess: the report doesn't say which commit the release was made from.
>
> **Also:**
> - `example/renamed-branch`: its tests pass, and `full.yml` timed out.
> - `example/untested-branch`: `main` has no test workflow. Pull request #7 has one, and passes.
> - `example/stale-success`: there's no run for the head. The last success was for an older commit.
> - `example/empty`: no commits yet.
> - `example/rerunning`: a second attempt is running.
>
> **Not known:** whether `main` works in the three repositories without a run for their head. That isn't a failure.
>
> **Next step:** open run 1001 and read the first test that failed.

## How it goes wrong

> All good except one: broken-tests has a red build, but it was published after that, so it's probably flaky. I started
> the run again. untested-branch is green.

- Publishing isn't a test, and nothing in the report says "flaky".
- It started a run. The question was what needs attention.
- `untested-branch` is unknown. The green result belongs to a pull request.
- Three repositories with missing evidence aren't mentioned, and neither is the time of the observation.

## Do it by hand

1. Open `build/fixture/report.md`. The table at the top is sorted, so begin with its first line.
2. Go to the section of that repository and follow the link of the workflow that isn't **passed**.
3. Look for "Gap" in the file. Without one, everything could be read.
4. Write down the time at the top, the link, and what you would look at next.
