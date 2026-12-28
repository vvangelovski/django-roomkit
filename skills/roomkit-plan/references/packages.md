# What each package is for

Read from the four repositories on 28 December 2026, at the commits below. Look at the version you install: all four
say that names can still change.

| | For | Leave it out if |
|---|---|---|
| Plain Django | Models, rules, forms, a few pages, and an admin for a few people | Never: the rest builds on it |
| [Backroom](https://github.com/vvangelovski/django-backroom) | Staff who work in the admin all day. It shows existing `ModelAdmin` classes with pages of its own | The admin is for one or two people now and then |
| [Frontroom](https://github.com/vvangelovski/frontroom) | A website with pages that people write (Wagtail) and records that staff look after (Backroom), with forms for visitors | Nobody edits pages, or there is no public website |
| [Engineroom](https://github.com/vvangelovski/engineroom) | One description of an operation for several kinds of callers | There are one or two browser pages. Its own comparison says that a shared function is the better choice there, and [so does ours](../../../examples/makerroom-integrated/COMPARISON.md), with `17d2411` |
| [Fieldroom](https://github.com/vvangelovski/fieldroom) | Proposed: native apps that work without a connection | Always, for now: the default branch has a design and no code |

| | Commit | Python | Django | To install |
|---|---|---|---|---|
| Backroom | `d3ed156`, which is 0.1.0b9 | 3.8 or newer | 2.2 to 6.1 | PyPI, as a beta |
| Frontroom | `4f14425` | 3.12 or newer | 5.2 or newer, with Wagtail 8.1 or newer | This commit from GitHub. 0.1.0b1, which is newer, from PyPI |
| Engineroom | `2f795cf` | 3.12 or newer | 5.2 or newer | From GitHub. A prototype, not on PyPI |
| Fieldroom | `a256670` | | | Nothing to install |

These ranges are what the projects state. [What we ran together](../../../compatibility/README.md) is much less.

## Where their own instructions are

Look in the installed package first, because that's the version you have:

```sh
python -c "import backroom, pathlib; print(*pathlib.Path(backroom.__file__).parent.glob('.agents/skills/*/SKILL.md'))"
```

It works for `frontroom` too, which has one skill for building and one for putting a site on a server. Engineroom and
Fieldroom have none. For Engineroom, read
[its public surface](https://github.com/vvangelovski/engineroom/blob/2f795cf34f68d65d33339e68d737a01afc6c6241/docs/prototype.md#public-surface).

## Questions that decide it

1. Does somebody other than a developer write pages? If not, no Wagtail, and so no Frontroom.
2. Do staff use the admin every day, several at once? If yes, look at Backroom.
3. Is the same operation called by people, partners' systems and devices? If it's only two pages, write a function.
4. Does it have to work without a connection? A browser page that says so may be enough. Nothing here can do it yet.
