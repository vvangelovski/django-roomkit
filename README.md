<p><img src="logos/roomkit/icon.svg" width="96" alt="Roomkit logo"></p>

# Roomkit

Guides, agent skills and tested examples for building Django applications with
[Backroom](https://github.com/vvangelovski/django-backroom), [Frontroom](https://github.com/vvangelovski/frontroom),
[Engineroom](https://github.com/vvangelovski/engineroom), [Fieldroom](https://github.com/vvangelovski/fieldroom)
and [Ledgerroom](https://github.com/vvangelovski/ledgerroom). Roomkit tracks all five projects. It also helps when a project needs none of them.

[Get started with all seven projects](examples/makerroom-integrated/GETTING_STARTED.md).
Book a machine, inspect it and deliver a report. The tutorial adds optional
[Storeroom](https://github.com/vvangelovski/storeroom) and
[Mailroom](https://github.com/vvangelovski/mailroom) to the five projects above.
Run `bash compatibility/tutorial.sh` from this directory with Python 3.12 and Git.

[Maintenance lab](examples/maintenance/README.md) starts with Engineroom’s request API. Try one [independent browser client](examples/maintenance/README.md#independent-client-experiment) with that API, explicit Engineroom and plain Django. Add [inspection photos and local notifications](examples/maintenance/README.md#photos-and-notifications) with Storeroom and Mailroom.

Nothing here runs in your application. There is no package to install, and nothing calls an AI service.

## Build a Django application

1. Give your coding agent [the planning skill](skills/roomkit-plan/SKILL.md) and one or two sentences about what you
   need, or fill in [the specification template](templates/SPEC.md) yourself. It's plain Markdown.
2. Compare with a finished one: [Makerroom's](examples/makerroom/SPEC.md), where each rule names the tests that prove it.
3. [Run Makerroom](examples/makerroom/README.md), a small Django project in which staff and members compete for the
   same slot of a machine.
4. To offer something that a project already does in a second place, use
   [the integration skill](skills/roomkit-integrate/SKILL.md). It was written while
   [Makerroom got Backroom and a Wagtail page](examples/makerroom-integrated/README.md).

5. To prove that it holds when two people want the same thing, or send it twice, use
   [the testing skill](skills/roomkit-test/SKILL.md).

6. Before you take a new version of a package, or go back to an old one, use [the upgrade skill](skills/roomkit-upgrade/SKILL.md).

[Part of an AGENTS.md](templates/AGENTS.fragment.md) can go into the instructions of your own project.

## Maintain Django Rooms

Which repository needs attention, and what is the evidence? You need Python 3.12 or newer, and nothing else:

```sh
python3 -m ops.health --fixture ops/fixtures/mixed --out build/fixture   # made-up projects, no network
python3 -m ops.health --live --out build/live                            # reads the five projects from GitHub
```

Both write `report.json` and `report.md`. [This is what one looks like](ops/golden/mixed/report.md), and
[this one](ops/golden/with-downstream/report.md) has the result of [a downstream check](compatibility/README.md#look-for-what-broke) in it, with
`--downstream build/downstream/downstream.json`. The live command
only reads public data. `GITHUB_TOKEN` is optional, and raises the limit of 60 requests an hour.

| Exit status | Meaning |
|---|---|
| 0 | Everything could be read. Tests may still have failed: read the report |
| 1 | Some evidence couldn't be read. The report has the rest, and lists the gaps |
| 2 | The input or the configuration is invalid. There is no new report |

A default branch counts as passed only if every test workflow in [the inventory](ops/inventory.toml) succeeded for its
exact head. A green pull request, an older success or a published release doesn't change that. And a green branch doesn't
show that the packages work together or that a skill helps. The report says apart what was tried, when, and what nobody knows.
[The health skill](skills/roomkit-health/SKILL.md) says how to read a report and what to do next.

[Which versions work together](compatibility/README.md) has the combinations that were tried, and how to repeat that.

## What there is

| Part | State |
|---|---|
| Health report | Works from fixtures and with the five repositories. Shows which combinations were tried, and how many real pairs there are |
| Skills [roomkit-plan](skills/roomkit-plan/SKILL.md), [roomkit-integrate](skills/roomkit-integrate/SKILL.md), [roomkit-test](skills/roomkit-test/SKILL.md), [roomkit-upgrade](skills/roomkit-upgrade/SKILL.md) and [roomkit-health](skills/roomkit-health/SKILL.md) | Written, with worked examples. Not yet compared with work done without them |
| [Downstream check](compatibility/README.md#look-for-what-broke) | Tries the newest packages with two probes, finds the one change that breaks each, and tries the way back. By hand, or on GitHub each Monday |
| [Preview of Django 6.2](compatibility/README.md#the-next-django-before-its-released) | Changes only Django in a combination that works, by hand. [The first one](compatibility/previews/README.md) found nothing that breaks. That's no support |
| Makerroom | Plain Django. Its rules are tested, with races on PostgreSQL |
| [Makerroom with Backroom and Frontroom](examples/makerroom-integrated/README.md) | Two interfaces for one reservation service, with a race between them on PostgreSQL |
| [Makerroom through Engineroom](examples/makerroom-integrated/COMPARISON.md) | An optional way to the same service, compared with the direct one. The advice for Makerroom is to do without |
| [Rooms interoperability](evaluations/rooms_interop/README.md) | Rehearse offline inspections, approvals and document recovery across nine Rooms with pinned public sources. |
| [Evaluation of skills](evaluations/README.md) | Scripts and checks for two tasks: one that compares work with and without a skill, and one with two requests in a row that shows what a later change breaks. Tried with submissions made by hand. No agent has done either yet, and [the plan for the first five pairs](evaluations/pilot/RK-01.md) is fixed |
| Fieldroom | Read-only booking history in Makerroom. [A small probe](compatibility/probes/fieldroom_snapshot/run.py) reads through its Django package |
| Ledgerroom | [Test all five pinned commits](compatibility/README.md#five-projects) with booking and cancellation events |

[The logos](logos/README.md) of Roomkit and the four projects are here too.

[What may come next](ROADMAP.md) is kept apart from this. To change Roomkit, read [AGENTS.md](AGENTS.md).

## License

[MIT](LICENSE)
