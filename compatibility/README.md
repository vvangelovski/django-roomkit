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

To add a row, run it from a commit, save the output in `evidence/`, and say in `limitations` what it doesn't show.
