# Quality lab after peer review

The [Phase 1 guide](README.md) records the historical failures at 137e60c. Its expected-failure counts and nonzero witness exit apply only to that snapshot. Current runs have no expected failures. Use the existing offline launcher in the staged environment.

```sh
export PYTHONDONTWRITEBYTECODE=1
python -S -m quality_lab.oracle
./run -m quality_lab witness
./run -m quality_lab test
./run -m quality_lab.replay
./run p1_restart.py
./run -m pytest -q -p no:cacheprovider --tb=short test_binding.py test_lab.py test_recovery.py test_bridges.py
./run -m django check
./run -m django makemigrations maintenance --check --dry-run
ruff check .
ruff format --check .
mypy --strict --cache-dir=/tmp/qualitytypes quality_lab/oracle.py
mypy --strict --follow-imports=skip --ignore-missing-imports --cache-dir=/tmp/qualitytypes quality_lab/oracle.py quality_lab/replay.py binding.py restart.py p1_restart.py
```

The two witnesses are included in the 28 quality checks. The host suite has 37 cases. The restart probes use disposable SQLite and local storage. Both lot histories should reconstruct released with digest `302c39b7196fff64701056ade5ca5d2eba5b701c81a24e12710a067523473193`.

## What changed

- Reads bind the receiving event to the requested tenant and lot code. They load the referenced document revision and reconstruct the allowed disposition sequence, including the NCR, correction, prevention, retest and distinct votes. Invalid history fails before approval. Both adapters recheck the persisted history and projection inside every write transaction. A rejected vote rolls back its Flowroom entry, ledger event and outbox work.
- The Rooms path derives the approved Decisionroom policies from the host and pinned limits. It compares complete decision evidence against newly evaluated facts. A different policy with the same outcome is still rejected. The auditor rejects Boolean IDs and revisions, wrong role cardinality, readings outside 0–2000 µm and blank actions. It now also guards application writes. The hand-written expected.json and fault injections remain separate controls.
- Plain acknowledgements require integer identities, revision and readings before lookup. For the inspection demo an omitted preview uses the command's declared base revision, so refreshing the same repair does not silently change its retry. Retain the original UUID, revision and complete answers including preview across retries. The demo can reconstruct a preview only while the terms and policy remain unchanged.
- Procurement converts integer cents directly to a two-place string. Ambient precision can no longer round 499.99 up to the 500.00 panel threshold.
- The legacy migration probe uses the legacy record's own valid preview. Rollback checks inspect history and pending work before resubmission. Tests use legacy_writes only to seed historical faults and restore validation before any vote. Never bypass these guards for live work.

## Migration and recovery

No database schema or public Room protocol changed. The [existing P1 migration](../P1.md) remains applicable. For persistent copies, pause writers and delivery, retain an independent backup of the database and versioned documents, and validate both adapters' histories before resuming. Keep the approved v1 rules available. History validation now depends on those definitions and the original document, even for an old lot.

Hold inconsistent, unverified or previously released suspect lots for human disposition. Reconcile physical stock, downstream notification state and the original inspection evidence independently. Preserve the journal and receipts. Do not repair them by substituting the latest policy or editing an old decision. Reinspect under a new lot identity when authorized. Review pending purchases created under reduced Decimal precision against original cents and approved terms. Reapproval may be required. Do not resubmit a changed command under a prior UUID.

The bounded lab supports one NCR cycle and at most eight history events. Additional cycles, version registries, automatic repair of old histories and effects already sent are outside this change. A missing document or unavailable storage must stop validation. These checks do not prove integrity against replacement of all trusted data. No claim about simultaneous writers, real devices, Wagtail pages or remote storage and providers.
