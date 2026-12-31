# Incoming pin inspection

Phase 1 research only. This opt-in package runs two small receiving workflows in the existing Django host. No source outside quality_lab changed. The pinned Room revisions are in [the host manifest](../findings/revisions.txt).

## Reviewer quick start

From the repository root with Python 3.13, the independent replay needs no installed packages. It checks the hand-written fixture, not the Django adapters.

```sh
python3 -S -m quality_lab.oracle
```

In the staged reviewer environment, no local install or activation is needed. Use the activated lab environment and prepared checkouts. It disables bytecode writes. Run serially, with assertions enabled.

```sh
./run -m quality_lab
./run -m quality_lab test
./run -m quality_lab.replay
```

The first command prints both traces and two planned notifications. The second runs the opt-in checks. Expect **9 passed and 2 strict expected failures**. One passing characterization test deliberately demonstrates an unsafe release under a faulty adapter. The third uses two successive interpreters and a temporary SQLite file plus private document directory. It overwrites the two disposable current states with "damaged" before reopening. Both histories must reconstruct released. Temporary files are cleaned up.

Run the witnesses separately. This deliberately exits nonzero and should show two failures. An unexpected pass in the ordinary suite also fails review.

```sh
./run -m quality_lab witness
```

On another offline machine the full run requires those nine pinned sources and a prepared Python 3.13 interpreter. If starting with only Python, use the standard-library audit above. For full tests with a **preexisting** compatible offline wheelhouse, the following is a setup recipe, unverified outside the staged environment. Supply the actual paths in WHEELS and REFS. No Room package installation is needed.

```sh
python3.13 -m venv .quality-env
.quality-env/bin/python -m pip install --no-index --find-links="$WHEELS" Django==5.2.20 pytest==9.2.0 djangorestframework==3.18.3
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$PWD:$REFS/django-backroom/src:$REFS/frontroom/src:$REFS/decisionroom:$REFS/flowroom:$REFS/engineroom/src:$REFS/ledgerroom:$REFS/storeroom:$REFS/mailroom:$REFS/fieldroom/django-fieldroom/src"
.quality-env/bin/python -m quality_lab test
```

## Expected business behavior

The fixture is synthetic. Sampling counts and limits are examples, not an industrial sampling standard. The oracle in oracle.py uses an independent state machine and min/max comparison. It reads no Django models. expected.json fixes the actors, quantities, decisions and activity order before either implementation runs.

| Revision | Event | Expected disposition |
|---|---|---|
| 1 | Receive PIN-7 from a new supplier under specification 1 | Two readings required. Rated suppliers require one. |
| 2 | Offline readings 995 and 1006 µm against 995–1005 inclusive | NCR-1 and quarantine. Drop the reply, retry the same command and retain one result. |
| 3 | QA records regrinding | Corrected, still blocked |
| 4 | QA adds a tool-wear check | Retest required |
| 5 | Publish specification 2 at 996–1004, then measure 995 and 1005 | Both endpoints pass under pinned version 1. The NCR remains in history. |
| 6 | QA votes | Review pending |
| 7 | Distinct lead votes | Released |

Additional checks include 994 µm on one rated part, incomplete samples, skipped corrective action, early release, wrong tenant, wrong inspector, changed command, stale revision, repeated voting and rollback of inspection and final vote. test_history retries a lost planner acknowledgement, checks seven plans and only two deliveries, and rejects reconstruction under version 2. test_broken_adapter drops the second reading and exposes disagreement between raw values and decision facts.

## Ranked review queue

1. **Q3, high impact if a host supplies the wrong rule. Injected lab fault.** Run checks.py test_wrong_policy_injection. One rated part at 1006 fails under document 1. Temporarily widening the adapter's upper bound to 1006 produces a self-consistent passing decision. Even after restoring the adapter, both approvals succeed. rooms.py lines 78–100 replay the embedded policy and check the extrema, while service.py lines 90–102 compare projection fields. Neither compares that policy to the pinned document at approval. oracle.audit detects the contradiction after release. Review whether to require a pre-vote and final comparison against approved limits, policy identity and version. This demonstrates a missing host check under injection. There is no evidence of spontaneous upstream policy replacement.
2. **Q1, retry friction in the existing demo helper. Observed.** demo.py lines 18–39 fixes the default base revision and UUID while rebuilding the preview from the current revision. Inspect one mill, reload it, and call inspect with defaults again. The second response is 409 command_id_reused. test_original_preview retains the original preview and gets the same 200 receipt. The real server rejects a changed body as documented. Review command capture in the demo before changing Fieldroom. This is a helper limitation if callers already retain the exact envelope as [P1](../P1.md) requires.
3. **Q2, plain control receipt equivalence. Observed.** plain.py lines 37–54 uses Python container equality before validating new readings. Retry a single 995 as 995.0. It returns revision 2 even though a fresh float is invalid. No second write occurred. The wire control changes the text from 995 to 995.0 and Fieldroom rejects the changed command. Review type-strict comparison in the comparator. This is not a Room defect.

No fixes were applied to the prior host. Q1 and Q2 are the unmasked failing witnesses. Q3 is a passing characterization with explicit fault injection, unsuitable as a desired safety invariant.

## Comparison and boundaries

| Path | Plain Django | Rooms path and friction |
|---|---|---|
| Receive and measure | Supplier map and all-values range check | Decisionroom category and integer policies, explicit min/max facts and replayable decision receipts. The host still checks count, units and document alignment. |
| Inspection | Transactional Python service and Ack row | Fieldroom offline Action through Django Client. Numeric readings use bounded text because native form support is limited. The caller retains command UUID, action version and base revision. |
| Disposition | Explicit revision and seat checks in transaction.atomic | Engineroom scoped execute plus Flowroom quorum through the existing binding.cast helper. Requires distinct business and workflow revisions and reconstructing the original pre-vote history. |
| Documents and evidence | Spec JSON and Journal keyed by lot and revision | Storeroom reserve/write outside atomic, finalize and read by pinned revision. Ledgerroom DjangoStore per transition. Mailroom ledger_sender freezes the two notification routes. Plain control has no equivalent durable sender. |
| Views | Classic Django admin rendering | Backroom renders the same registered changelist. Frontroom PublicFormMixin accepts the scoped lot and rejects the same ID with no eligible choices. Wagtail is absent. No page rendering or supplier sign-in claim. |

Both implementations run in one configured process and share the Lot projection, receiving, CAPA and event shape in service.py. The plain adapter itself imports no Room. Separate histories use different persistence and independently calculated outcomes. The shared lifecycle means equal results alone cannot rule out common errors. Compare both to expected.json. Physical source sizes at 9299a78 are 71 lines for plain.py and 192 for rooms.py plus fieldroom.py and operations.py, excluding 102 shared service lines, models, admin, helpers and test code. These totals describe the implementation surface only. The Rooms side includes additional interfaces and capabilities.

The offline queue is simulated by repeating an in-process POST. Staff identity and workspace are trusted fixtures. Mailroom stops at planning. No live device, external delivery, Wagtail, simultaneous writers, PostgreSQL, remote storage or throughput tests. SQLite cannot establish row-lock guarantees. The auditor is bounded to eight events and this single NCR cycle. It reconstructs disposition, not a tamper-proof regulatory archive. The plain journal needs the lot identity row even when its state is damaged.

## Evidence and regression commands

- Fixture bytes SHA-256 `dcb0e29080165710aa9758fec61f23e0070d479c1bbcd8d585f3dfaace2862ec`.
- Both normalized histories, sorted compact JSON SHA-256 `302c39b7196fff64701056ade5ca5d2eba5b701c81a24e12710a067523473193`.
- Code before this guide at 9299a78, tree `dc9f4225e7bba371df7b058a21f4fecfe54eedf3`.

```sh
export PYTHONDONTWRITEBYTECODE=1
./run -m pytest -q -p no:cacheprovider --tb=short test_binding.py test_lab.py test_recovery.py test_bridges.py
ruff check quality_lab
ruff format --check quality_lab
mypy --strict --cache-dir=/tmp/qualitytypes quality_lab/oracle.py
mypy --strict --follow-imports=skip --ignore-missing-imports --cache-dir=/tmp/qualitytypes quality_lab/oracle.py quality_lab/replay.py
```
