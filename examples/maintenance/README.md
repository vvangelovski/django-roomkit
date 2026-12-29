# Maintenance lab

Can a technician inspect Press 7 offline and submit once after reconnecting?
Can a manager discover and approve the report without giving technicians
approval rights? This example uses one model, one transaction and two
interchangeable dispatchers. It is a local experiment with synthetic data.

## Try the inspection

Use Python 3.12 and Git. From examples/maintenance run the following.

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
LAB_BACKEND=engine python demo.py
```

Open http://127.0.0.1:8027/ in a fresh browser profile. Wait for Ready,
go offline in developer tools, enter Loose belt and submit. Reopen the same
address offline in that profile. Restore connectivity and retry. Expect
Inspection accepted. Stop the server, clear site data and repeat with
`LAB_BACKEND=plain python demo.py`. Each server starts from scratch.
The manager's approval runs in the contract tests. The UI only handles
the technician's report.

Never expose this server or use real inspection data. It embeds a demo
bearer token. The browser caches the empty shell and stores one submitted
command in localStorage. Unsubmitted typing is volatile. A held command
needs review. Clear site data only to discard the entire demo.

## Repeat the comparison

```sh
python manage.py test jobs.tests.Contract
python -m pip install playwright==1.66.1
python -m playwright install chromium --only-shell
sh verify.sh
```

The first command compares both dispatchers directly. The script also
routes Fieldroom through each dispatcher. Browser tests close and reopen
a tab offline, suppress the first successful response, retry the same UUID
and check the database for one event at widths 390 and 1280. The HTTP
tests cover missing credentials, another workshop, reassignment, stale
revisions, invalid answers and command ID reuse with changed content.

For PostgreSQL install `python -m pip install 'psycopg[binary]'`, export
PGHOST, PGPORT, PGUSER and PGPASSWORD for a disposable instance with
test database creation rights and run the contract command with
LAB_POSTGRES=1 and each LAB_BACKEND. The demo is SQLite only.

## Check the Rust client boundary

With Rust 1.97 or newer, pass a clean Fieldroom checkout at the indicated
revision. The script builds a temporary Cargo project. A Rust process saves
the command in Fieldroom's SQLite store. Another reads it, then the Django
test client submits the recovered command twice and checks one event.

```sh
git clone https://github.com/vvangelovski/fieldroom /tmp/maintenance-fieldroom
git -C /tmp/maintenance-fieldroom checkout c9abd40331346b1a8ac224ae2b7a9b32f79bc3c3
LAB_BACKEND=engine sh rust.sh /tmp/maintenance-fieldroom
```

The Python package uses Roomkit's existing Fieldroom server pin in
[requirements.txt](requirements.txt). The Rust checkout is a separate
client revision. The test harness supplies transport. The browser uses
ordinary HTML and JavaScript with the same Fieldroom HTTP protocol.
Neither path exercises NSH, a native login, camera capture or a real phone.

## What changed when we added a second consumer?

The technician submits through Fieldroom. A second consumer asks which
operations the current actor may perform, including the input key, maximum
length and required flag. It then runs manager approval directly.
[The contract](jobs/tests.py) checks the same decisions before and after
submission. Both dispatchers passed on SQLite and PostgreSQL 16.16 with
Django 5.2.20. Both used five SQL statements including savepoints for
one successful direct inspection in Django TestCase.

| Nonblank lines | [Plain Django](jobs/plain.py) | [Engineroom](jobs/engine.py) |
| --- | ---: | ---: |
| Dispatch through execute | 23 | 48 |
| Added discover function | 16 | 4 |
| Total | 39 | 52 |

Count the nonblank lines before and from `def discover` in each file.
Shared models, policy, forms, Fieldroom transport and tests are excluded.
The plain implementation only describes these two forms. Engineroom
also supplies labels, types and structured errors. The comparison measures
code size and query counts. It cannot establish developer hours saved or
a lower defect rate. The two paths share policy, so a shared policy error
could affect both.

Keep plain Django for small fixed workflows. Try Engineroom when multiple
clients need permission-aware discovery. Fieldroom currently validates
the form before dispatch and the dispatcher validates it again. Measure
that overlap before generalizing an integration. A useful next test is a
third operation with a new input type and a second independently built UI.
