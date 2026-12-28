# Walkthrough: three changes of version

All of them ran on 28 December 2026 with Python 3.12.3, Django 5.2.20 and PostgreSQL 16.16. You can repeat each from the first
folder of Roomkit, with Python 3.12, Git, access to PyPI and GitHub, and a PostgreSQL that you can make databases on:

```sh
export MAKERROOM_DATABASE=postgres PGHOST=localhost PGUSER=postgres
```

## 1. pip refuses: Backroom 0.1.0b8 with Frontroom

A project has Backroom 0.1.0b8, and somebody wants to add Frontroom `4f14425`.

```sh
python3.12 compatibility/probes/frontroom_backroom/run.py --frontroom 4f14425a41d0caf7888a467dccec005664ea1d99 --backroom 0.1.0b8
```

```text
ERROR: Cannot install django-backroom==0.1.0b8 and frontroom==0.1.0a1 because these package versions have conflicting dependencies.
```

**What it shows:** Frontroom asks for `django-backroom>=0.1.0b9`. **What it doesn't:** that 0.1.0b8 is broken, or that anything
failed while running. No code ran. It's row [RC-2](../../../compatibility/README.md).

**The smallest change:** Backroom 0.1.0b9, and nothing else. The same command with `--backroom 0.1.0b9` works (RC-1). Neither version
of Backroom has a migration that the other lacks, so going back is the package alone, *and* Frontroom has to go too.

**When to stay.** If the project doesn't need Frontroom, 0.1.0b8 can stay until there's a reason. Out of curiosity we installed
0.1.0b8 with `--no-deps` beside the newer Frontroom, and Makerroom's tests passed. That's **not** a reason to do it: those tests know nothing of
what Frontroom needs from 0.1.0b9, and pip will complain about the pair at every later installation. The decision would be: *stay on 0.1.0b8 without Frontroom, until
somebody needs a page that editors write.*

## 2. pip accepts it, and it breaks

Going *back* is a change of version too. A project has Frontroom `2dd068b`, has a problem with it, and goes back to `61cc56b`,
from earlier the same day.

| Look at | Result |
|---|---|
| `pip install` | Works |
| `pip show frontroom` | `0.1.0a1`, as before |
| `manage.py check` | No issues |
| A new site with one form | All tests pass |
| Makerroom, somebody reserves | Works |
| Makerroom, **somebody loses the slot** | Server error |

```sh
python3.12 -m ops.downstream --baseline RC-4 --try frontroom=61cc56bd7749c6f88cb00b47a963381d4764d732 --out build/downstream
```

It runs the failing probe again, and once with the versions that work, in the same place. Then it tries each change alone, and each
package going back alone. Only one changed here, so those are the same runs. The end of what it says, with the versions shortened:

> Verified recovery: the failing combination with only frontroom going back from 61cc56b to 2dd068b works in every probe.

**The first that fails and the last that works.** Try the commit after it:

```sh
python3.12 compatibility/probes/makerroom/run.py --frontroom 8f3fbb9cbb14a5b2ff78a843248749116567ce7b --backroom 0.1.0b9
```

That works. Its title is "A form can say no while saving", and Makerroom's form does exactly that. So the pin has to be `8f3fbb9` or
newer. The metadata can't say so, because the version is the same. **Recovery:** install the list from before and run the workflow again. There's no
migration in between. This is row RC-6, with [the whole output](../../../compatibility/evidence/RC-6.txt).

**What to learn from it:** the version number, pip, the system check and a small probe were all content. Only the workflow of
whoever *loses* showed it.

## 3. The database remembers: Wagtail 7.4.5 to 8.1.1

Frontroom needs Wagtail 8.1, so a site that has 7.4 has to move first. Between them is one migration, a table for API tokens.

```sh
python3.12 compatibility/probes/schema/run.py
```

It makes a database of its own, goes there and back, and deletes it:

| Then | With the old code |
|---|---|
| **Only the package goes back**: it reads pages, also those made by the new code | Works |
| It stores and publishes a page | Works |
| It deletes a user | Works |
| It deletes a user **who has a token** | `IntegrityError`. The old code doesn't know the table, and the database does |
| It's asked to take the table back | "No migrations to apply", exit status 0, **and the table is still there** |
| **The new code** takes it back: `migrate wagtailcore 0097_…` | Then all of it works, and the tokens are lost |

So the way back has an order: first the database with the new code, if at all, and then the package. Leaving the
new table where it is works for a while, until somebody deletes the wrong user. [The whole output](../../../compatibility/evidence/WG-1.txt), row WG-1.

**Not shown:** real content, custom fields, traffic during the change, and a browser. A site with custom code in Wagtail's admin has to look at
that first.

## The decisions, written down

```text
Decision:     stay on Frontroom 2dd068b. Look again when the problem with it is fixed, or when 0.1.0 is released
From, to:     frontroom 2dd068b to 61cc56b, nothing else moved
Tried:        makerroom probe, PostgreSQL 16.16: 5 or 6 of 48 tests fail, depending on who wins the race. With 2dd068b none do
First bad:    61cc56b (older ones weren't tried)   Last good: 8f3fbb9
Way back:     package: the old list, tried. Database: no migration
Lost then:    nothing
Not known:    browsers
```
