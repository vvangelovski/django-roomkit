# Maintenance lab

Can a technician inspect Press 7 offline and submit once after reconnecting?
Can a manager discover and approve the report without giving technicians
approval rights? This example uses one model, one transaction and three
interchangeable dispatchers. It is a local experiment with synthetic data.

## Try the inspection

Use Python 3.12 and Git. From examples/maintenance run the following.

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python demo.py
```

The default is the [request API](jobs/simple.py). For a complete online
walkthrough, open [Operations desk](http://127.0.0.1:8027/desk/) in two tabs.

1. As Technician, enter a finding and select Inspect.
2. In both tabs switch to Manager. In the first, enter a reason, choose a
   priority and select Request repair.
3. In the second tab select Approve. The stale submission should be
   refused. Check that the new revision and requested work appear.
4. In the first tab switch to Technician and inspect again. In the other
   tab refresh, then approve. Revision 5 should have no actions.

Restart the server to reset the example. To try the original offline
Fieldroom client open http://127.0.0.1:8027/ in a fresh browser profile. Wait for Ready,
go offline in developer tools, enter Loose belt and submit. Reopen the same
address offline in that profile. Restore connectivity and retry. Expect
Inspection accepted. Stop the server, clear site data and repeat with
`LAB_BACKEND=plain python demo.py` or `LAB_BACKEND=engine python demo.py`. Each server starts from scratch.
The offline client handles technician reports. The desk requires a connection.

Never expose this server or use real inspection data. It embeds a demo
bearer token. The browser caches the empty shell and stores one pending submission
per order in IndexedDB. Unsubmitted typing is volatile. A held command
needs review. Clear site data only to discard the entire demo.

## Photos and notifications

Stop the first demo. In the same virtual environment, run

```sh
python -m pip install -r requirements-rooms.txt
LAB_ROOMS=1 python demo.py
```

1. Open [the technician client](http://127.0.0.1:8027/) in a fresh browser profile.
   Wait for Ready. Go offline, enter a finding, attach a synthetic JPEG or PNG
   (up to 512 KiB and 4 million pixels) and submit.
2. Reload offline. Confirm the photo is saved with the pending submission.
   Reconnect and choose Retry inspection. Expect Inspection accepted.
3. Open [the desk](http://127.0.0.1:8027/desk/), switch to Manager and check
   for Delivered locally. Download the photo and compare it with the original.
   Request repair to send a local notice back to the technician.

Storeroom stages bytes on reconnect. The inspection transaction publishes the
verified revision and queues a Mailroom notification together. A rollback can
leave unpublished bytes, with no queued notification. A lost acknowledgement
can be retried with the same command. The demo runs a local receiver after
commit. A lost dispatch reply can be confirmed by matching the notice,
delivery key, shop, event and recipient. If the read fails too, the worker
holds the attempt until a later observation confirms it. No email or external
API call leaves the demo. See the [delivery benchmark](delivery.md).

Use synthetic data only. The browser stores pending data unencrypted in
IndexedDB. Restarting the demo loses server files and records. Use a fresh
profile for each run so pending commands never cross demo sessions.

With Chromium and Playwright installed as below, run `sh verify-rooms.sh`
to exercise offline reload, lost acknowledgement, replay and download on
all three implementations. For transaction tests install
`python -m pip install 'psycopg[binary]==3.3.11'`, configure PGHOST, PGUSER
and PGPASSWORD for a disposable PostgreSQL instance with database creation
rights, then run `sh verify-postgres.sh`. Both scripts use in-memory file storage.

## Replay maintenance history

Use a fresh Python 3.12 environment in this directory.

```sh
python -m pip install -r requirements-ledger.txt
sh verify-ledger.sh
LAB_LEDGER=1 LAB_ROOMS=1 LAB_TEAM=1 python demo.py
```

On the desk, choose Manager, reassign Press 7 with a shift change reason,
then switch to Relief and submit an inspection. Switch back to Manager and
escalate to Supervisor. Check History after each step. Only current viewers
see the order. The latest 20 changes show the actor, optional handoff reason,
photo reference and current Mailroom attempt count. Free-text findings and
photo bytes stay out of the ledger. Actor IDs and storage references still
require access controls.

Each transition writes an event in the same transaction as the job,
photo publication and delivery plan. Job revision 2 maps to stream revision 1.
The full stream rebuilds a summary independently of the job table. The
projection covers status, assignments and evidence references, not the
original notes or file contents. The lab leaves Ledgerroom's outbox pending.
Mailroom alone handles the synthetic notification. No archive is configured.
Start with fresh fixtures. There is no automatic backfill.

For PostgreSQL use the disposable database settings above and run
`LAB_POSTGRES=1 sh verify-ledger.sh`. Leave LAB_LEDGER unset to compare
the original implementation. Use separate environments for the two pin sets.

## Two orders and a change of shift

Run `LAB_ROOMS=1 LAB_TEAM=1 python demo.py` in a fresh browser profile.
Load the technician page online. Go offline and submit Press 7, then
choose Press 9 and submit a second report. Reload offline. Reconnect
and retry them in reverse order. Each report keeps its own photo,
revision and command id. Only submitted orders survive an offline reload.
A failed upload retries the whole file. After a successful upload the
browser reuses its receipt. A stale command stays on the device for review.

Restart with fresh site data. On the desk as Manager, choose Reassign for
Press 7. As Relief, inspect it. As Manager, escalate it. The old manager
loses access and Supervisor can approve. The rotation, job revision,
event and notification plan commit together. The demo preassigns both
successors. It does not implement a staff directory.

The [Fieldroom adapter](jobs/fieldroom.py) opts only inspect into mobile
discovery. The other operations stay on the desk. The two alternative
dispatchers keep the manual adapter. The independent browser uses no
Engineroom code.

### Measure discovery

Run `python manage.py test jobs.test_scale.Scale` for SQLite or use
`sh verify-postgres.sh` above. The test compares every description for
1,000 orders and limits batch discovery to two queries. One local
PostgreSQL 16 run measured 1,000 queries in 1.45 seconds individually
and one query in 0.036 seconds batched. Timings depend on the host.
Fieldroom snapshots retain their separate 250-record limit.

### Compare replay decisions

Run `rustup target add wasm32-unknown-unknown` then `sh wasm.sh` in the
browser test environment. This compiles [the Rust decision](replay.rs)
and repeats the same three browser suites with its WebAssembly export.
Both paths use IndexedDB and browser HTTP. The native Rust test below
uses the same decision function and SQLite with a Django transport harness.
It does not run an NSH screen or establish mobile transport parity.

## Independent client experiment

[Operations desk](jobs/desk.html) is a static browser client. It imports no
Django, Engineroom or Fieldroom code. All three dispatchers use the same
[HTTP adapter](jobs/desk.py). These routes belong to the demo. Engineroom
does not publish records automatically.

| Relative URL under /desk/ | Contract |
| --- | --- |
| GET profiles | Demo identity labels and public test tokens. Never deploy this endpoint. |
| GET records | Scoped records with id, title, state, details, revision and currently available operations. Each operation supplies key, version and inputs. |
| POST records/{id} | Send action, version, revision and data as JSON. The server derives actor and workspace from a bearer token, checks authority again and returns a status. |

The client handles text, choices and operations without inputs. It uses
labels when present and falls back to field keys. Unknown field types
disable the affected action. Validation errors keep the form open.
A conflict refreshes the record without replaying the write. If a reply
is lost the operator must refresh and verify the result before retrying.

[Browser tests](jobs/test_desk.py) start with a Fieldroom report. After
two manager tabs load, the test temporarily replaces the real priority
field's choices on the server. On refresh the unchanged client offers
Same shift and submits its new value. The test verifies the stored event,
stale approval refusal, reinspection, approval and workshop isolation.
The same test runs against each dispatcher. No browser responses are stubbed
in this experiment.

This demonstrates that one HTTP client can use all three implementations.
Plain Django supplies its own form descriptions. The Engineroom adapters
use built-in discovery. All three still need application code for HTTP,
record presentation, authentication and policy. The request API batches operation discovery.
The comparison below measures discovery alone. Rendering dispatch and
evidence details can still query per order.

## Repeat the comparison

```sh
python manage.py test jobs.tests.Contract jobs.test_desk.Desk
python -m pip install playwright==1.66.1
python -m playwright install chromium --only-shell
sh verify.sh
```

The first command compares all three dispatchers directly. The script also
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
git -C /tmp/maintenance-fieldroom checkout 531841d197fa724d8ef9b0266805d2016759fa1d
sh rust.sh /tmp/maintenance-fieldroom
```

The Python package uses the lab Fieldroom server pin in
[requirements.txt](requirements.txt). The Rust checkout is the same
revision. The test harness supplies transport. The browser uses
ordinary HTML and JavaScript with the same Fieldroom HTTP protocol.
Neither path exercises NSH, a native login, camera capture or a real phone.

## What did the simpler API save?

This historical comparison ends at dd9eb69, before the two handoff operations.
All implementations take the same authenticated Django request. The test
fixture supplies a trusted workspace and loads the users before measurement.
The two-operation [baseline](https://github.com/vvangelovski/django-roomkit/commit/5508b3156e46498b38ec6ba0c8286c04a8223456)
uses this same calling convention. The older explicit adapter used 52 lines
with separate actor and shop arguments.

| Dispatcher | Inspect and approve | With request_repair | Net change |
| --- | ---: | ---: | ---: |
| [Plain Django](jobs/plain.py) | 39 | 46 | +7 |
| [Explicit Engineroom](jobs/engine.py) | 56 | 65 | +9 |
| [Request-based Engineroom](jobs/simple.py) | 26 | 31 | +5 |

Count nonblank lines after formatting. With full Git history, run this
from examples/maintenance to compare both snapshots.

```sh
for f in jobs/plain.py jobs/engine.py jobs/simple.py; do
    echo "$f"
    git show "5508b31:examples/maintenance/$f" | grep -cv '^$'
    git show "dd9eb69:examples/maintenance/$f" | grep -cv '^$'
done
```

These counts include the execute and discovery wrappers. They exclude
the shared models, authorization rules, transaction, forms, tests and client.
The plain adapter describes only the input types needed here. Engineroom
also returns labels and structured errors. Neither line counts nor query
counts measure developer hours or defect rates.

## Exercise a repair loop

A manager may approve a reported job immediately or request a repair.
The latter requires a reason and a choice of normal or urgent priority.
The event retains both. Approval stays blocked until a technician reports
again. [The tests](jobs/tests.py) verify the following sequence.

| Revision | State | Next step |
| --- | --- | --- |
| 1 | open | Technician inspects |
| 2 | reported | Manager requests a repair |
| 3 | repair_requested | Technician reinspects |
| 4 | reported | Manager approves |
| 5 | closed | Neither role has actions |

The mixed-client test retries the original Fieldroom command at revision 3.
It receives the original receipt for revision 2 and leaves the repair open.
The subsequent inspection uses a fresh command ID. The original contract test calls the dispatcher directly for manager actions.
The desk exercises those actions through HTTP. There is no external
notification or real repair dispatch in this demo.

In local runs with Python 3.12.9, Django 5.2.20, SQLite and PostgreSQL 16.16,
each dispatcher used five SQL statements including savepoints for a direct
successful inspection and five for a direct repair request. This excludes
discovery, authentication, Fieldroom receipts and HTTP transport.
Run the contract tests to see the measured counts.

For this workflow the request API removes the explicit context and exposure
setup. Use explicit exposures when different interfaces require different
actors, fields or operations. The lab alone cannot establish a benefit for
applications that do not need discovery or multiple clients.
