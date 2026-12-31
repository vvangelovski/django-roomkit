# Upstream observations for the staged snapshots

The host rehearsal ran against these paths in the original research environment. The revision map also lists rooms-interop, which is the archived host baseline. No staged files were edited. No independent upstream defect was confirmed in the exercised paths.

| Snapshot | Supplied revision | Observation |
|---|---|---|
| fieldroom-sync | 696c76f38313fc2012fe8b13bb555b4fc5b9aded | A breaking command and model transition within v1. Old receipt lookup survived. Old envelopes failed closed. |
| flowroom-prep | 3088d158168a5658cc74c9c69239f5f55a003dd7 | Existing buyer and QA votes resumed. Outer rollback retained both pending approvals. |
| decisionroom-research | d5410cfa160e06f8e30d948e3e406d3b94261eea | Old purchase preview at 500.00 and lot at 1005 µm remained usable under the pinned definition. |
| ledgerroom-m51 | 70a95df437133610a0d0259f28c7af304efa5305 | Replayed one existing pending event after a lost return against unchanged Mailroom. No second plan. Experimental file store excluded. |
| storeroom-recovery | 5e8c57f1f0aa118af8f46590266c4b7bd951238e | Migrated through 0011. Old staged quote finalized after rollback. Two old private specification revisions remained readable. |

## Minimal cases

- Fieldroom contract. The original Repair and Lot without incarnation produced fieldroom.E021. An old body containing only command_id, action_version, base_revision and answers returned HTTP 400 malformed_request. See fieldroom-sync/django-fieldroom/src/fieldroom/checks.py and protocol.py. This matches the documented rollout. A wrong canonical UUID on a fresh intent returned stale_incarnation. Run `./run upgrade_rehearsal.py` and inspect the new upgrade and finish assertions.
- Host-only hazard. With the same primary key, revision, technician and asset, a helper that adds the current lifetime to an old envelope caused the replacement repair to accept the old intent. The server cannot infer this rewrite. Run `./run upgrade_paths.py new -m pytest -q test_upgrade.py::test_never_rebind_complete_legacy_command`. The repaired host expects 400 and no mutation.
- Host-only ID collision. The first repair and lot both used UUID 00000000-0000-4000-8000-000000000001 in one workspace and account. The second returned 409 command_id_reused. Run `./run upgrade_paths.py new -m quality_lab test` for test_shared_device. Distinct resource keys do not split the receipt namespace. This was correct server behavior.
- Recovery boundary. A user recreated with the same primary key in the candidate verification transaction received 404 for the previous receipt and a rotated opaque account ID. The test rolls back the deletion. It does not cover external identity providers, direct SQL deletion or keys recycled before migration.

The other four snapshot observations are compatibility controls, not general upgrade guarantees. For the precise version combinations and limits see [the rehearsal guide](UPGRADE.md).
