# Rooms interoperability lab

Run a maintenance inspection, a procurement approval and a quality hold across nine independently versioned Rooms. The lab uses synthetic users, disposable SQLite databases and private temporary files. Email delivery is simulated. It needs no cloud secrets, paid runs or agent access. Roomkit itself gains no runtime dependencies.

## Reproduce the CI run

From `evaluations/rooms_interop` with Git, Python 3.13 and a POSIX shell:

```sh
python3.13 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
./prepare.sh
./check.sh
```

Preparation downloads [the nine baseline revisions](findings/revisions.txt) and [three replacements](candidate.txt) from public GitHub repositories into Roomkit’s ignored `build/rooms-interop`. It refuses a dirty checkout or mismatched commit. To stage a different set without overwriting previous evidence, export `ROOMS_SOURCES` as a fresh absolute directory before both commands. Once staged, checks run offline. Keep assertions enabled.

The [dedicated workflow](../../.github/workflows/rooms-interop.yml) runs on changes to this suite, weekly and manually. It checks both stacks, restarts, migrations and [six upgrade and rollback processes](UPGRADE.md). Each interpreter verifies all nine imports. No real devices, competing workers, remote storage or production database are exercised. The pinned set is deliberately independent of moving upstream branches.

Use `./run demo.py maintenance` for the baseline or `./run upgrade_paths.py new demo.py procurement` for the candidate. The earlier investigations below are historical, including counts and commit IDs from the original lab.

[Quality lab checks, peer fixes and migration guidance](quality_lab/PHASE3.md)

**Historical host** — See [P1 approval binding](P1.md) for action version 2, migration, recovery and the 34-case regression suite. Run `./run -m pytest -q -p no:cacheprovider test_binding.py test_lab.py test_recovery.py test_bridges.py` and `./run p1_restart.py`.

## Historical lab at 43ffb69

The original findings, limits, hashes and commands below describe that checkpoint. The current host rejects reuse after reassignment even when the previous buyer returns.

Two standalone Django apps share one disposable host. Run from this checkout in the staged offline environment. Each invocation migrates a fresh in-memory SQLite database. Only the restart probe also creates a small separate Store in a new temporary directory. No listeners, real accounts, external storage or delivery.

```sh
./run demo.py maintenance
./run demo.py procurement
./run -m django check
./run -m pytest -q -p no:cacheprovider --tb=short test_lab.py test_recovery.py test_bridges.py
./replay
```

Maintenance records a mill stop through a Fieldroom server command, advances revision 1 to 2 and plans a dispatch. Procurement stages a rotor quote, routes 500.00 to a buyer and finance officer, then publishes the quote and release together. Expect pending at revision 2, released at 3. Both finish at one ready Mailroom delivery. Only the tests simulate a provider. The scoped follow-up form and two staff views are exercised by test_scope.

## Evidence and bounds

See [pins](findings/revisions.txt) in the baseline checkout and the explicit import roots in run. Python 3.13.18, Django 5.2.20, pytest 9.2.0 and Hypothesis 6.179.0. No package installation. DRF 3.18.3 is available but unnecessary for the native Django APIs. Lab models use syncdb, packages use migrations. Settings, test WSGI identities, secret placeholder, memory storage and static fixtures are for local tests only. Never serve this configuration.

Two fresh runs of the three named modules each passed 17 cases. Django checks, Ruff 0.17.8 check and format check passed. mypy 2.5.0 strict checked restart.py only with imports skipped. Run those checks with the lab environment activated.

```sh
ruff check .
ruff format --check .
mypy --cache-dir=/tmp/labtypes --follow-imports=skip --ignore-missing-imports --strict restart.py
git rev-parse b3eeb44^{tree}
sha256sum findings/revisions.txt
(./run demo.py maintenance && ./run demo.py procurement) | sha256sum
```

| Evidence | Digest |
|---|---|
| Code and tests tree before documentation | 71dd7eed0945f44f7e21a0b36a872e3978bd795b |
| Pin manifest SHA-256 | af8f8838627f9c15fc2678225e029fc739e052c7310c482b03ca3256e5d67105 |
| Combined demo stdout SHA-256, two identical runs | efd791a282851e944e19b7c0fcc7414c71b94f9f011e55062fae2bfe03ed4a43 |
| Sorted JSON first vote SHA-256, restart.py begin and resume | 0013039a75d79b375800d0d946ecc9a3871b782a644503e8d46a70c40cb79bfd |

Only the separate Store is persisted between processes. Demo output hashes cover visible summaries. Internal generated IDs and timestamps are excluded. Serial SQLite provides no evidence about competing writers, locks, network crashes or cross-database atomicity. A forced exception or lost return models one failure window. Authentication, workspace membership, the provider and offline device are simulated. No Wagtail site, mobile build, browser, live worker, PostgreSQL, remote object storage or performance investigation. No claim about those integrations.

## Ownership and duplication

| Authority | Copies and reconciliation |
|---|---|
| Host membership and Django user ID | Workspace appears in scopes, receipt namespace, workflow run, document, event and plan. Use verified membership and one canonical actor ID per human. The harness injects both. |
| Repair | Revision and result drive Fieldroom acceptance. Receipt retains command identity and revision. Terminal Ledgerroom event copies result and actor. A historic receipt grants no new access. |
| Purchase | Cents become a decimal fact. First approval copies policy, facts, item, tenant and quote token. Reject divergence. Buyer is also a Flowroom voter and event fact. Assignments are rechecked. |
| Flowroom | Instance and entries track workflow revisions and actor history. Purchase revision can advance independently on reassignment. The terminal event uses stream revision 1 regardless of row revision. |
| Storeroom | Quote token on Purchase points to private bytes. Document key derives from purchase ID. Release event records the published revision. Recovery reuses the upload token. |
| Ledgerroom then Mailroom | Tenant and event ID cross the boundary with a fixed source. Plan fingerprints the event, freezes routes and copies stream to delivery. A provider needs its own stable deduplication identity and confirmation evidence. |

The tested path has no required circular package dependency. Django discovers the host operations and resources, which call the libraries. The host supplies callbacks. Ledgerroom drains into Mailroom after commit. Sending the resulting notification back into the same source would risk a feedback loop, so the lab has no reverse subscription. Flowroom's optional Rooms helpers import some packages lazily and use callbacks for others. A similarly named callback alone does not establish protocol compatibility. No Room source is embedded or changed.

## Findings

Each note gives source paths relative to its pinned checkout unless another checkout is named. Reproducers run from this lab. Recommendations are ranked within each note, with 1 first. Observed failures in deliberately broken hosts are controls, not upstream bug reports.

[Backroom](findings/Backroom.md) · [Frontroom](findings/Frontroom.md) · [Decisionroom](findings/Decisionroom.md) · [Flowroom](findings/Flowroom.md) · [Engineroom](findings/Engineroom.md) · [Ledgerroom](findings/Ledgerroom.md) · [Storeroom](findings/Storeroom.md) · [Mailroom](findings/Mailroom.md) · [Fieldroom](findings/Fieldroom.md)
