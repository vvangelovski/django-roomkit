# Flowroom

docs/02-procurement.md lines 15–46 covers stable commands, docs/55-actions.md lines 1–16 the shared database alternative. See flowroom/store.py lines 185–216, flowroom/django.py lines 47–113 and flowroom/graph.py around line 684.

`./replay` and `./run -m pytest -q test_lab.py::test_identity test_lab.py::test_release test_recovery.py::test_revoked_vote`

One actor in two seats raised Conflict. Giving that human IDs 1 and 01 completed the pure quorum. An independent separation assertion caught the alias. In Django a changed buyer blocked finance until the assignment was restored. Rolling back release left two entries, start and first vote. Retrying yielded three. The run key includes the tenant because the host selects it.

Separate-store control in restart.py committed a vote while the surrounding Django repair insert rolled back. A fresh interpreter saw revision 2, returned an identical snapshot on retry, rejected altered identity and completed on the second seat. This demonstrates independent commits. No concurrent loss or crash was induced.

1. Use flowroom.django for shared rollback and supply a current seat check. Keep command time, key and expected workflow revision stable on retries.
2. Treat flowroom/rooms.py lines 10–75 as individual contracts. Decision and Backroom projections worked. Fieldroom and Mailroom need host mappings as detailed in their notes.
