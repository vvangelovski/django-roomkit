# Makerroom

A workshop has machines with fixed slots. Members reserve one for themselves, and the workshop's manager for a member.
Both pages call [one function](bookings/services.py), so both follow the same rules, also when they're used at the same
moment.

It's plain Django with no design: an example to read, and a starting point for trying the other packages. It isn't
fit for a public site. [The specification](SPEC.md) has the rules and the tests that prove them.

## Run it

You need Python 3.12. From this folder:

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py seed
python manage.py runserver
```

Then open http://localhost:8000 and log in with the password `demo`:

| | |
|---|---|
| `ada`, `ben` | Members of the North Workshop who may use the laser cutter |
| `cleo` | Also a member, but with a qualification that ends in the middle of the slot |
| `north-manager`, `south-manager` | Each reserves for members of their own workshop |

To see a conflict, open "Reserve" as `ada` in one browser and as `ben` in another, and send both.

## Tests

```sh
python manage.py test
```

This uses SQLite and skips [the races](bookings/tests/test_races.py), because SQLite has no row locks. **Without them, nothing is proven about two people
at the same moment.** With a PostgreSQL that you can create databases on, all of them run:

```sh
MAKERROOM_DATABASE=postgres PGHOST=localhost PGUSER=postgres python manage.py test
```

The tests make a database `test_makerroom` and delete it again. `PGPORT` and `PGPASSWORD` count too, as in `psql`.

## How the race is tested

[The test](bookings/tests/test_races.py) locks the slot, sends a manager's and a member's request on connections of
their own, and waits until PostgreSQL reports that both are blocked. Then it lets go. One gets the slot, and the other
gets the form back with a message.

The same file has a manager who loses the workshop while they reserve or cancel, in both orders.
[racing.py](bookings/tests/racing.py) is the part that holds and waits.

## What to look at

- [services.py](bookings/services.py): the lock, the checks after it, and repeated submissions
- [models.py](bookings/models.py): `SlotClaim` allows one claim for each slot, whatever the code does. `Reservation`
  keeps the history
- [forms.py](bookings/forms.py): the member's form has no field for who it's for
