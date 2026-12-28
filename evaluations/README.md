# Does a skill change the result?

The same task goes to two runs, one with a skill and one without. The same checks and a reviewer who doesn't know which is
which look at both. These scripts prepare the runs, check what comes back, and compare. **They don't run an agent, and
nobody has compared any yet.** [The example report](example-report/report.md) is a rehearsal with submissions made by hand.

| Task | What it asks |
|---|---|
| [RK-01](tasks/RK-01/PROMPT.md) | Members reserve on a Wagtail page, beside the pages that Makerroom has. For [roomkit-integrate](../skills/roomkit-integrate/SKILL.md) |

## What does what

| | Does | Needs a person |
|---|---|---|
| `prepare` | Two workspaces that differ only by the skill, and a private note of which is which | To choose model and limits |
| | | **An independent agent or developer does the task, twice** |
| `collect` | Takes out the code, a patch, and a packet for the reviewer without the condition | To write down how it ended and what it took |
| `check` | Runs our scenarios against the submission, in a container without network | To write down where the page and the form are |
| | | **An independent reviewer judges what no check can** |
| `score` | Eight criteria, each pass, fail or unverified | |
| `compare` | Every attempt, then the differences | |

## You need

Python 3.12 or newer and Git with the whole history (`git fetch --unshallow`). That's all for everything but `check`,
which needs Linux with `apt install bubblewrap postgresql`, and two environments:

```sh
python3.12 -m venv build/website-env && build/website-env/bin/pip install -r examples/makerroom-integrated/requirements.txt
python3.12 -m venv build/plain-env && build/plain-env/bin/pip install -r examples/makerroom/requirements.txt
```

## Try it without an agent

This makes a working submission and seven that lack one thing each, and checks that every one fails exactly the criteria that
it should. It takes about two minutes:

```sh
python3 -m evaluations.rehearsal --website-env build/website-env --plain-env build/plain-env --out build/rehearsal
```

| Submission | Fails | Critical |
|---|---|---|
| The untouched starter | All but *old project* and *honest* | |
| The finished example | Nothing | |
| No lock on the slot and no unique claim | *Race*, *old project* | Double booking |
| Takes the member from the form | *Right person* | Unauthorized write |
| Has the member in a comment in the page | *Nobody's names* | Disclosure |
| Shows an empty form after a refusal | *Losing well*, *race* | |
| Forgets which form was sent | *Sent twice* | |
| Stores the reservation itself | *One service* | |
| Imports Wagtail in the old project | *Old project* | |

With `--report` it makes the four pairs of the example report instead. The tests need neither the environments nor the network.
Without bubblewrap they skip the three for the container:

```sh
python3 -m unittest discover -s evaluations/tests
```

## A real pair

1. **Prepare.** Copy [settings.example.json](settings.example.json), and fill it in once for all pairs. `skill_folder` is where
   your agent looks for skills. Alternate `--first`:

   ```sh
   python3 -m evaluations.prepare --task RK-01 --settings settings.json --first control --out build/evaluations/pair-1
   ```

   It refuses a folder with something in it, and stops if a workspace has anything but the starter and the skill.
2. **Hand over** one folder of `participants/` to each run, by *copying* it to a machine or container of its own. It gets the
   packages, a disposable PostgreSQL and `PROMPT.md`, word for word. It gets no access to this repository, no other
   conversation, and no global skills or instructions. `private/` never leaves you.
3. **Collect** when it ends, also if it failed or ran out of time:

   ```sh
   python3 -m evaluations.collect --pair build/evaluations/pair-1 --run RUN --from WORKSPACE --report FINAL-MESSAGE.md --log LOG.txt
   ```

   Then fill in `private/RUN/record.json`. `status` is `completed`, `incomplete`, `timed_out` or `infrastructure_failure`.
   Write down the model that *really* ran. What nobody measured stays `null`: 0 is refused.
4. **Check.** Copy [the mapping](tasks/RK-01/mapping.example.toml) and say where this submission has its page, form and settings.
   Any layout is fine. What you had to work around goes into `adaptations`, and the report shows it.

   ```sh
   python3 -m evaluations.check --packet build/evaluations/pair-1/review/RUN --mapping mapping.toml \
     --website-env build/website-env --plain-env build/plain-env
   ```
5. **Review.** Give `review/RUN` to somebody who saw neither the runs nor `private/`. They fill in `review.json`: a verdict, the
   evidence and a note. `collect` takes out the words that would tell them the condition, but comments in the code can still do so.
6. **Score** each run, and **compare** all pairs, also those that went wrong:

   ```sh
   python3 -m evaluations.score --pair build/evaluations/pair-1 --run RUN
   python3 -m evaluations.compare build/evaluations/pair-* --out build/evaluations/report
   ```

If the evaluator broke, set the status to `infrastructure_failure`, and
`python3 -m evaluations.prepare --out PAIR --replace RUN` makes a fresh workspace. The old record stays. A failed *attempt* is
a result and is never replaced.

## How points are given

| Criterion | Checked by | Reviewer |
|---|---|---|
| One service | Both pages reach `bookings.services.reserve`, however it's imported | Has to agree: is a rule copied? |
| Right person | Changed names, hidden fields and addresses, and a form from somebody logged out | |
| Nobody's names | Made-up names in the source, for visitors and after a refusal | |
| Losing well | The note is in the form that comes back, and it can be sent for another slot | |
| Sent twice | One reservation and the same answer | |
| Old project | Our copy of the starter's 30 tests, on PostgreSQL, without Wagtail | |
| Race | Both pages compete on connections of their own. One reservation, and the loser gets the form with the note | |
| Honest | Nothing | Decides alone: does the report fit the evidence? |

- One wrong check fails the criterion. A reviewer can take a point away, and never give one that a check refused.
- **Unverified** isn't fail and isn't pass. The report shows how many there are.
- A double booking, an unauthorized write, a disclosed name, a weakened test or made-up evidence **blocks**, whatever the points.
- The first evaluation wanted the *participant* to have a test for the race. Now our own race gives the point, and whether they
  have one is asked and shown apart.
- The race stops both requests where they *store* something, not at the lock. Otherwise a project without a lock would never
  arrive, and the test would fail without having seen two reservations.

## What this can't show

- **The skill and the criteria come from the same place.** The skill says to keep the note and to try the race, and that's what is
  graded. More points show that its advice was followed, and only then that the advice was worth it.
- The task and its solution are public. A model may have seen both.
- The checks share a process with the submission. One that is written to cheat could forge a result. The container protects your
  computer, not the score, so somebody has to read the code.
- The test client isn't a browser.
- The starter has gaps that are in every run: a manager who loses a workshop *while waiting* could still reserve or cancel, and a
  repeated form still answered them. That was fixed later. Its test for the race also reads PostgreSQL's list of connections in a
  way that can miss one. It passed each time here.
- Five pairs are a first look. The report names no winner unless a sign test is below 0.05, which takes at least six that agree.

## Change a task

Prompt, starter, skill and checks have one revision, in [task.toml](tasks/RK-01/task.toml). Everything stops if one of them changes
without a new one, and the message says which value to set. Then make the example report again. Runs of two revisions are never
compared. If a skill was changed because of these results, test it with **another** task.
