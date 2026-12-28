---
name: roomkit-upgrade
description: Use when a Django project should move to another version of a dependency, or one has already gone wrong - "can we update Wagtail?", "pip says conflicting dependencies", "it broke after the update", "can we go back?" - to find out what really changes, try one change at a time in a copy, check a workflow that people use, rehearse going back with the database, and decide with evidence, which can be to stay. Not for writing a new feature, and never for changing production.
---

# Should this project take the new version, and can it go back?

The result is a decision with its evidence: upgrade, stay, or not known yet. It comes with a way back that was tried, and a list
of what wasn't.

## You need

- The project in a copy, with its tests running, and a database that you can throw away, of the kind that production has.
- What's installed *in production*, not only what the requirements say.
- One workflow that people would miss. If nobody can name one, ask.

Don't touch production, its settings or its database, and don't update anything that nobody asked about.

## Steps

1. **Take stock.** `python -m pip freeze`, the file with the pins, what each package asks for (`python -m pip show`, its metadata), and
   anything installed from a commit, a folder or a fork. Also what limits you: Python, the database, the hosting.
   - Which combinations has anybody *run*? For Backroom, Frontroom and Engineroom, look in
     [the compatibility table](../../compatibility/README.md). A range in the metadata is a wish and not a test.
   - A package from a commit can change without its version changing. Compare commits.
2. **Get a passing start.** Run the tests and the workflow with the old versions, and write down what's skipped. If something fails
   now, stop: afterwards nobody could tell what the upgrade did. Keep the exact list of versions. That's half of the way back.
3. **Read what changed** between the two versions: the changelog, and the *migrations* (`manage.py migrate --plan` with the new
   one, in the copy). Look for templates you override, URLs and private functions that you use.
4. **Change one thing** in a new environment. Look at what pip changed besides that: compare both lists from `pip freeze`. If other
   packages moved too, pin them where they were, or say that you're testing all of them.
5. **Look at what kind of failure it is.**

   | What you see | It is | It isn't |
   |---|---|---|
   | `ResolutionImpossible`, `requires a different Python` | A refusal by pip. No code ran | A bug, or proof that it wouldn't work |
   | `Failed building`, `metadata-generation-failed` | A problem of the package or your computer | A change in behavior |
   | An error on starting or in `manage.py check` | Something that you use is gone or has moved | About the database |
   | A test or the workflow fails | A change in behavior, if the old versions pass *in the same place* | Proof of whose fault it is |
   | No network, a release that doesn't exist | Nothing. Try again, or say so | A regression |

   [More of these](references/troubleshooting.md)
6. **Try the smallest thing first, then the real one.** The nearest probe, the project's tests, and the workflow *including a
   refusal*: a wrong form, a lost race, somebody without the right. What works for the first person is what most tests look at.
   A small probe that passes doesn't replace the workflow.
7. **If it fails, find the one change.** Go back to the start that works and change one package at a time, and then one version or
   commit at a time. Name the first that fails and the last that works. Don't call it anybody's fault yet.
8. **Rehearse going back**, in the copy. These are two different things:
   - **The package.** Install the old list and run the workflow again. It's quick, and changes nothing in the database.
   - **The database.** If the new version migrated: does the old code still read, *write and delete* with the new tables? Make something with the
     new code that the old one doesn't know, and delete what it belongs to. To take the tables back you need the **new** code
     (`migrate <app> <old migration>`). The old one says "No migrations to apply" and exits with 0. Look at what's lost, and
     say whether a backup is the only way.
9. **Decide**, and stop there. A person does the upgrade.

## Staying is an answer

Stay if the new version fixes nothing that you have, and

- a package you need refuses it, and forcing it (`--no-deps`, an override) would leave you as the only one who tests that pair, or
- the workflow fails, and the fix isn't released, or
- there's no way back that you have tried, and no time in which it could fail.

Write down **until when**: which release, fix or date makes you look again. A pin without that is forgotten. If the version you have no
longer gets security fixes, staying isn't free, and that belongs in the decision.

[An example of each](references/walkthrough.md): pip refuses, pip accepts what breaks, and a database that remembers.

## Hand over

```text
Decision:     upgrade | stay until … | not known, because …
From, to:     exact versions and commits, also of what else moved
Tried:        command, result, database. What was skipped
First bad:    … Last good: …
Way back:     package: … Database: … Tried on: …
Lost then:    …
Not known:    browsers, traffic during the change, …
```

## Check it

- [ ] The old versions passed in the same place, on the same day.
- [ ] One thing changed, or the list says what else did.
- [ ] The workflow ran, with a refusal in it. A successful installation isn't evidence.
- [ ] Every failure has its kind, and a refusal by pip isn't called a regression.
- [ ] Both ways back were tried, or the decision says that there was no migration.
- [ ] What was skipped is written down.
- [ ] Production, and packages that nobody asked about, are as they were.

## References

- [Walkthrough with three real cases](references/walkthrough.md). You can follow it by hand
- [Troubleshooting](references/troubleshooting.md)
- [A second task, to see whether this skill works elsewhere](references/evaluation.md). Nobody has measured that yet
- [Which instructions each package has](../roomkit-plan/references/packages.md#where-their-own-instructions-are). For moving from Django's admin
  to Backroom and back, Backroom has [a guide of its own](https://github.com/vvangelovski/django-backroom/blob/v0.1.0b9/docs/guides/going-back.md)
