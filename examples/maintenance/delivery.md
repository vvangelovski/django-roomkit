# Dispatch after a lost reply

Run from examples/maintenance with the optional lab requirements installed.
The ordinary demo and integration tests still work with the pinned Mailroom.
The comparison needs the sibling Mailroom checkout with the experimental
Receipt API. Put it first on the import path for this command only.

```sh
for backend in plain engine simple; do
    PYTHONPATH="../../../mailroom" LAB_ROOMS=1 LAB_BACKEND="$backend" \
        python manage.py test jobs.delivery_benchmark jobs.test_rooms.Integration
done
```

Each case submits the same inspection twice with one command ID. The lab
must persist one event. A separate in-memory receiver records every applied
effect without deduplication, outside the Django transaction. Each strategy
faces the same seven scenarios. A separate two-destination test checks that
a delayed CRM acknowledgement leaves the local notice intact.

| Fault | One on-commit callback | Retrying event outbox | Mailroom |
| --- | --- | --- | --- |
| Normal | 1 | 1 | 1 |
| Throttled before acceptance | 0 | 1 | 1 after backoff |
| Reply lost after acceptance | 1 | 2 | 1 confirmed by receipt |
| Worker stopped after acceptance | 1 | 2 | 1 confirmed after lease expiry |
| Receipt delayed | 1 | 2 | 1 confirmed on second sweep |
| Only a newer write is visible | 1 | 2 | 1 held |
| Timeout before write | 0 | 1 | 0 held |

Counts are effects at the receiver. These are deliberate fault cases, not
traffic frequencies. On Python 3.12.9, Django 5.2.20 and SQLite all three
dispatchers produced the same counts. The callback missed two writes.
The outbox repeated four. Mailroom confirmed three uncertain attempts
automatically, held two for investigation and falsely accepted none.
One held call still needs a write. The receiver journal distinguishes it
from the held call that succeeded. A worker cannot infer that distinction
from a timeout or a missing receipt.

The callback gets one try. The outbox polls Event rows without a Notice
acknowledgement twice. Neither baseline reads remote receipts. A receiver
that deduplicates or an outbox with its own reconciliation could behave
differently. The test advances due times and models worker loss with an
exception before acknowledgement. It does not kill an OS process.

Each JSON line reports calls, effects, duplicates, missing effects, false
acceptances, final state, SQL query count and elapsed milliseconds for
the test path including command replay and verification. These timings
exclude real provider latency and retry waits. Use them for diagnostics
only. Before live use, measure time to resolution and manual interventions
per 1,000 deliveries on representative traffic. Review held attempts
against independent provider records before authorizing a retry.
