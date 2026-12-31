# Ledgerroom

README.md lines 77–106 recommends append in the business transaction and deduplication at the receiver. ledgerroom/django/store.py lines 109–175 and 218–221 implement read, append and fail-fast drain.

`./run -m pytest -q test_recovery.py::test_event_key test_lab.py::test_delivery test_recovery.py::test_after_append`

One terminal event per stream suffices here. Appending the same event twice left one north record. The same ID worked in south. Changing only the body raised Collision in north. Raising after append removed the whole release on rollback. Raising after the receiver committed a plan left one plan and a retryable outbox entry. A second drain delivered once with one plan and one delivery remaining.

This exercises the default Django outbox and a simulated lost return. Archive receipts, scheduled leases and crash recovery remain untested. The one-event bridge would collide if reused unchanged for multiple transitions of the same record.

1. Keep append on the host connection and encode tenant, stream, event identity and sequence deliberately. Extend the event scheme before adding intermediate transitions.
2. Run drain outside atomic and preserve receiver deduplication even when sender completion seems reliable. A drained event proves planning here, not provider acceptance.
