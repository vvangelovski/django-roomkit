# Decisionroom

README.md lines 23–63 covers evidence and a one-cent change. decisionroom/matrix.py lines 523–545 implements decision and replay. decisionroom/tables.py lines 79–107 provides the separate Table receipt used by Flowroom.

`./run -m pytest -q test_lab.py::test_policy test_recovery.py::test_drift test_recovery.py::test_substitution test_bridges.py::test_rooms`

Expected integer cents below 50000 to need only the buyer. Compared the real decimal DSL with that oracle over a bounded Hypothesis domain of 49999 through 50001, at most three examples. Replay matched. The separate integer/boolean Table produced buyer through Rooms.decisionroom. Its format differs from the DSL evidence stored by the host.

At 500.00, changing the threshold to 500.01 after vote one returned OK in the original host. Commit 739f0c7 rejected changed evidence. Changing rotor to motor for the same price still returned OK before 4bd9cea. The policy never saw item or quote. Both substitutions now conflict before publication. These are host binding defects. The tests inject a candidate in memory, without a policy registry rollout.

1. Persist the approved terms alongside immutable decision evidence. Stop on drift and require an explicit review path. The lab only stops.
2. Choose a receipt format explicitly. Budget for repeated policy documents and version changes even when the outcome stays constant.
