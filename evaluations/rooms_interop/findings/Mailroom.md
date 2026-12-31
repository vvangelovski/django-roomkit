# Mailroom

README.md lines 116–181 documents planning, legacy sender semantics and the Ledgerroom adapter. See mailroom/planner.py lines 40–49 and 130–142, mailroom/worker.py lines 177–184 and 237–298.

`./run -m pytest -q test_bridges.py::test_freeze test_lab.py::test_delivery test_lab.py::test_false_sender test_recovery.py::test_event_key`

Redelivery through ledger_sender skipped a replacement resolver designed to fail and retained desk:1. Changed content under one identity raised ValueError. A simulated provider recorded a single effect then raised TimeoutError. The worker held unknown across a second call. Wrong-tenant reconciliation failed. After checking the simulated effect, north confirmation moved the delivery to accepted. A deliberately broken legacy sender returning False also produced accepted without any effect. The negative assertion detected this documented trap.

flowroom/flowroom/rooms.py in the Flowroom checkout calls enqueue with run and idempotency_key. Python signature binding against mailroom.api.enqueue rejected those keywords. This is a callback mismatch. No dispatch lease or real provider was exercised.

1. Translate ambiguous returns into an explicit uncertain outcome and reconcile only against independent evidence. Use stable provider keys and authorize the operator in the host.
2. Prefer the documented ledger_sender where possible. For direct dispatch map tenant, source, event ID, event and routes explicitly. Avoid feeding both paths into the same effect.
