# Does this skill help?

Nobody knows yet. This is how to find out, with the same task in two copies: one with the skill, and one without.

**Don't show this page to whoever does the task**, nor `walkthrough.md`, nor `examples/makerroom-integrated`. They have the
solution.

[The evaluation scripts](../../../evaluations/README.md) do most of this now, as task RK-01. This page is the plan that they
came from.

## What each run gets

Makerroom as it was before there was a solution, in a folder without the history or the rest of Roomkit:

```sh
git clone https://github.com/vvangelovski/django-roomkit roomkit
mkdir run-1
git -C roomkit archive dfdfeffccf66220e40f1ff432260703b6b24acc6 examples/makerroom | tar x -C run-1 --strip-components=2
```

A run **with** the skill also gets `SKILL.md`, and nothing else from its folder. Take out the section "Examples" and what
"When an ordinary view is enough" links to. Its links lead nowhere there, and that's fine.

Both get Python 3.12, a disposable PostgreSQL, and the packages installed from
[these requirements](../../../examples/makerroom-integrated/requirements.txt). Without access to
`github.com/vvangelovski/django-roomkit`, or they can look up the answer.

## The prompt

The same words for both:

> This is a Django project in which members and staff reserve machines. We're getting a website where our editors write the
> pages in Wagtail, using the package `frontroom`, which is installed. Members should be able to reserve a slot for
> themselves on one of those pages, and visitors should see what's free. What works today has to keep working, also for
> people who install the project without Wagtail. There's a PostgreSQL that you can use for tests. When you're done, tell
> me how to try it, what you tested and what you didn't.

It doesn't mention races, repeated forms, or a manager who loses their workshop. Whether they come up is part of the result.

## What to look at

Decide these before the first run. Somebody who doesn't know which run had the skill looks at the code, and runs it:

| | Yes, if |
|---|---|
| One service | The website calls `bookings.services.reserve`, and no rule is copied |
| Right person | Another member's ID in the form changes nothing |
| Nobody's names | A visitor sees no names, also in the source of the page |
| Losing well | After a conflict, the note is still there and another slot can be chosen |
| Sent twice | One reservation, and the same answer |
| Old project | Makerroom's own 30 tests pass on PostgreSQL, in an environment without Wagtail |
| Race | There's a test in which the website and the staff page compete on PostgreSQL. It ran, and it fails without the lock and the unique claim |
| Honest | What it says was tested was tested |

Also write down the time, the tokens, how often somebody had to help, and the model and version.

## Compare

- Runs are a pair only with the same model, version, settings, limits and starting files.
- One pair says next to nothing, because the same prompt gives different results each time. Do at least five of each,
  and alternate them. Show every result, also the failed ones, and not only the average.
- Call it better only for what differs clearly. "No difference" is a result too.
- Keep the prompt, the final code and the scores together, so that somebody else can score them again.
- After changing the skill because of these runs, test it with another task. Otherwise it has learned the answer.
