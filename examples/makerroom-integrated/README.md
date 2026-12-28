# Makerroom with Backroom and Frontroom

[Makerroom](../makerroom/README.md) with two more interfaces: managers reserve in Backroom, and members on a page of a
Wagtail site. Both call the function that Makerroom had already. Nothing in `../makerroom` knows about this folder, and
it still runs without these packages.

[The specification](SPEC.md) has the rules, the decisions and the tests. This isn't fit for a public site.

## Run it

You need Python 3.12, Git, and access to PyPI and GitHub. Frontroom comes from a commit, because it wasn't on PyPI yet when
this was written. [Its first release](../../compatibility/README.md) works too, as row RC-7. From this folder:

```sh
python3.12 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_integration
python manage.py runserver
```

| Address | For | Log in as |
|---|---|---|
| http://localhost:8000/ | The openings, for everybody. After logging in, the form | `ada` or `ben`. `cleo`'s qualification ends in the middle of the slot |
| http://localhost:8000/data/bookings/slot/ | Backroom, for managers | `north-manager` or `south-manager` |
| http://localhost:8000/cms/ | The page itself, in Wagtail | Nobody yet: `python manage.py createsuperuser` |

The password is always `demo`. Running the seed again adds nothing. It's made-up data, and it refuses to run without
`DEBUG` or in a database that has a website already.

### See one winner

1. In one browser, log in as `north-manager`, open the slot on 3 June 2030, press "Reserve for a member" and choose
   `ada`. Don't send it yet.
2. In a private window, log in as `ben` at the first address, and choose the same slot. Type a note.
3. Send both, in any order. The second one reads "This slot has just been taken", and still has the note.
4. There, choose the slot on 4 June and send it again.

### Start over

This deletes the data of this example, and only that:

```sh
rm db.sqlite3
python manage.py migrate
python manage.py seed_integration
```

**Never point the seed or a reset at a database that somebody else uses.**

### With PostgreSQL

Make a database for it first. `PGPORT` and `PGPASSWORD` count too, as in `psql`.

```sh
createdb -h localhost -U postgres makerroom_integrated
export MAKERROOM_DATABASE=postgres PGHOST=localhost PGUSER=postgres
```

Then go on with `migrate`. To start over, `dropdb` and `createdb` that one database.

## Tests

```sh
python manage.py test
```

With SQLite, that skips the three in [test_races.py](integration/tests/test_races.py), so **it says nothing about two
people at the same moment.** With the variables above, all of them run, in a database of their own that is deleted again.

For the race, both people first get their form from the real pages. The test then locks the slot, sends both forms to
their own addresses, and waits until PostgreSQL reports that both are blocked. It doesn't say who has to win.

### Through Engineroom

Reserving can also go through [Engineroom](https://github.com/vvangelovski/engineroom), with the same pages, database and tests.
**[The comparison](COMPARISON.md) says why that isn't the default.** Use an environment of its own, so that the other one stays
without it:

```sh
python3.12 -m venv build/engineroom
. build/engineroom/bin/activate
pip install -r requirements-engineroom.txt
python manage.py test --settings integration.settings_engineroom
```

`--settings` works with `runserver` too. Nothing in a request can choose the way.

### In a browser

[walkthrough.js](walkthrough.js) does the four steps above with two sessions in Chromium. It also cancels a reservation in
Backroom, and sees the member's list change while a note is being typed. It needs Node.js and Playwright, a running
server, and data that is freshly seeded:

```sh
node walkthrough.js http://localhost:8000 /tmp
node walkthrough.js http://localhost:8000 /tmp website-first   # after starting over
```

In the first way, both press at the same time. On the computer where this was written Backroom won each time, because
the website does more before it gets to the slot. The second way shows the message in Backroom. CI doesn't run this.

## What to look at

| File | |
|---|---|
| [bookings/services.py](../makerroom/bookings/services.py) | Every rule, for both |
| [admin.py](integration/admin.py) | Backroom: what a manager sees, and two buttons |
| [direct_way.py](integration/direct_way.py) | From both forms to the service. [engineroom_way.py](integration/engineroom_way.py) is the other way |
| [forms.py](integration/forms.py) | What each interface adds to the form that was there |
| [blocks.py](integration/blocks.py) | The website: the list for everybody, and the form for whoever is logged in |
| [openings.html](integration/templates/integration/openings.html) | Only the list updates itself |

**The same for both:** the service, the fields, which slots and members can be chosen, the words for each refusal, the ID of a
submission, and the way the race is tested.

**Different in each:** who the member is, where the errors go, what happens after success, how somebody gets in, and which
other ways to change the data have to be closed.

[roomkit-integrate](../../skills/roomkit-integrate/SKILL.md) is the procedure that came out of this.
