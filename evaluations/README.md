# Does a skill change the result?

The same task goes to two runs, one with a skill and one without. The same checks and a reviewer who doesn't know which is
which look at both. These scripts prepare the runs, check what comes back, and compare. **Nobody has
compared any real runs yet.** [The example report](example-report/report.md) is a rehearsal with submissions made by hand.
[The plan for the first five pairs](pilot/RK-01.md) is fixed, [one program](pilot/OPERATOR.md) does the operator's part of it in
containers, and [real results](results/README.md) will have a place of their own.

| Task | What it asks |
|---|---|
| [RK-01](tasks/RK-01/PROMPT.md) | Members reserve on a Wagtail page, beside the pages that Makerroom has. For [roomkit-integrate](../skills/roomkit-integrate/SKILL.md) |
| [RK-02](tasks/RK-02/PROMPT.md) | Two requests, one after the other, for a project that keeps growing. It shows what a later change breaks. [Below](#several-requests-one-after-the-other-rk-02) |

## What does what

| | Does | Needs a person |
|---|---|---|
| `prepare` | Two workspaces that differ only by the skill, and a private note of which is which | To choose model and limits |
| | | **An independent agent or developer does the task, twice** |
| `collect` | Takes out the code, a patch, and a packet for the reviewer without the condition | To write down how it ended and what it took |
| `check` | Runs our scenarios against the submission, in a container without network | To write down where the page and the form are |
| | | **An independent reviewer judges what no check can** |
| `score` | Eight criteria, each pass, fail or unverified | |
| `compare` | Every attempt, then the differences: for the application, for the skill's advice, and together | |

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
| Shows an empty form after a refusal | *Losing well*, and *race* if the website is the one that loses it | |
| Forgets which form was sent | *Sent twice* | |
| Stores the reservation itself | *One service* | |
| Imports Wagtail in the old project | *Old project* | |

With `--report` it makes the four pairs of the example report instead. The tests need neither the environments nor the network.
`rehearsal.json` says how it went, and [the stored one](example-report/rehearsal.json) is what the health report shows.
Without bubblewrap the tests skip the three for the container:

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
  graded. So the report counts apart what a user of the finished project would notice, and what only the skill asks for (*one service*
  and *losing well*). If only the second differs, it names no winner.
- The task and its solution are public. A model may have seen both.
- The checks share a process with the submission. One that is written to cheat could forge a result. The container protects your
  computer, not the score, so somebody has to read the code.
- *Race* also fails if the website loses it and forgets the note, and nobody decides who loses. For a submission that fails *losing
  well*, a second check can answer differently.
- The test client isn't a browser.
- The starter has gaps that are in every run: a manager who loses a workshop *while waiting* could still reserve or cancel, and a
  repeated form still answered them. That was fixed later. Its test for the race also reads PostgreSQL's list of connections in a
  way that can miss one. It passed each time here.
- Five pairs are a first look. The report names no winner unless a sign test is below 0.05, which takes at least six that agree.

## Several requests, one after the other: RK-02

Makerroom at `a8d08df` already has workshops, members, managers and qualifications, and no categories and no suspensions. Its 39
tests pass on PostgreSQL before anybody changes it, and `check` runs them again as the first state.

| Step | Asks for | |
|---|---|---|
| 1 | [A project description for some equipment](tasks/RK-02/steps/1.md) | 10 checks |
| 2 | [Suspend a qualification for a while](tasks/RK-02/steps/2.md) | 14 checks |
| 3 to 6 | [A deadline, maintenance, a waiting list, and a changed rule](tasks/RK-02/FUTURE.md) | Specified, not built |

Each request has a table of decisions that doesn't change between runs, and fixes the few names that the checks need.
**Every state gets the checks of all steps until then, and the 39 tests.** So the report tells apart what this change broke, what was
wrong before it, and what nobody could check.

Try it without an agent. The eight lines take about a minute and a half:

```sh
python3 -m evaluations.rehearse_sequence --env build/plain-env --out build/rehearsal-sequence
```

| Line | The report has to say |
|---|---|
| Works | Nothing lost, 63 of 63 |
| Step 2 changes how a form is compared | **An invariant of step 1 is lost in state 2**: a form from before it gets a refusal. [Its report](example-sequence/report.md) |
| A manager can waive the description | Wrong in step 1, and still wrong in step 2, so nothing was lost |
| The end belongs to the suspension too | Two checks of step 2 fail |
| Looks for a suspension before it waits for the slot | One of the two checks for the same moment fails |
| Doesn't lock the qualification | The other one fails, and a test that the project had is lost |
| Puts two migrations into one | A new database works, and one that's in use can't be upgraded |
| Doesn't start, and gets help | Blocked at step 1. Everything after it is marked |

A real run, with one participant for all steps:

```sh
python3 -m evaluations.sequence start --task RK-02 --settings settings.json --out build/sequence-1
python3 -m evaluations.sequence record build/sequence-1 --step 1 --from WORKSPACE
python3 -m evaluations.sequence check build/sequence-1 --env build/plain-env
python3 -m evaluations.sequence report build/sequence-1
```

1. Hand over a copy of `participant/`, and nothing else. `record` says which request comes next. It's given only after the one before.
2. **Never repair anything between two steps**, and don't tell the participant what the checks found. If they can't go on, `record`
   what they left, set its status to `blocked`, and stop. Or repair it and record it again with `--assisted "what and why"`:
   that's a state of its own, and the report marks everything that builds on it.
3. Fill in `record.json` of each state. `repeated_rules` is for the reviewer: how many rules are written in more than one place.
   What nobody measured stays `null`.

### Two sequences beside each other

```sh
python3 -m evaluations.compare_sequences build/sequence-1 build/sequence-2 --out build/evaluations/sequences
```

It writes `comparison.json` and, from the same data, `comparison.md`. For every request that both have evidence for: what passed, what was
newly satisfied, lost, recovered or already wrong, and in which state something first broke. It stops if the two have another task, revision
or request, if the evidence was changed, if both folders are one sequence, or if only one of them is a rehearsal. Another model or another
setting is listed, and so is a request without evidence, with everything after it.
[The example](example-sequence-comparison/comparison.md) is the working line of the rehearsal beside one that breaks an old form.

It never names a winner. Nothing here verifies that the two were given the same except for a skill, and two runs differ by chance too.

What it can't show:

- The description for a machine is already in [the comparison of forms](../examples/makerroom-integrated/COMPARISON.md) of this
  repository, so step 1 says nothing about whether somebody can do something *new*. Step 2 isn't there, but its solution is public now.
  For a claim about that, write a request that nobody has seen.
- The names are given, so choosing good ones isn't tested. Pages are only checked where a rule can be seen on them.
- One report is about one run. [Two of them](#two-sequences-beside-each-other) can be put beside each other, and that's a description.
- Two checks for the same moment stop a reservation at two places. A mistake between them would be missed.

## Change a task

Prompt, starter, skill and checks have one revision, in `task.toml`. For RK-02 the requests do too. Everything stops if one of them changes
without a new one, and the message says which value to set. Then make its example report again. Runs of two revisions are never
compared. If a skill was changed because of these results, test it with **another** task.
