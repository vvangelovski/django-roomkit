# Engineroom

README.md lines 10–50 and src/engineroom/simple.py lines 141–185 distinguish discovery and execution. src/engineroom/apps.py discovers operations.py at setup.

`./run -m pytest -q test_bridges.py::test_discovery test_lab.py::test_release test_recovery.py::test_after_append`

For a single purchase, foreign discovery returned None and execution UNAVAILABLE. Finance before buyer was FORBIDDEN. Discovery through the original stale instance went from approve to empty for the buyer, then showed approve for finance. An old finance revision conflicted. Repeated release failed without another event. An injected exception after append rolled back workflow, row, quote revision and event. Retrying succeeded.

This request adapter uses RequestFactory with trusted workspace and user. No HTTP authentication or DRF serializer was tested. A stale revision response alone cannot tell a caller whether a prior reply was lost.

1. Recheck scope, seat and revision inside the service transaction as procurement/operations.py does. Keep discovery advisory.
2. Resolve uncertain execution by reading business state and terminal event. Add a scoped operation receipt if identical response replay is required.
