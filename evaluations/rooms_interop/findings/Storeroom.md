# Storeroom

README.md lines 56–96 describes uncertain writes. storeroom/documents.py lines 135–153, 192–220 and 244–270 separate byte storage, verification and publication.

`./run -m pytest -q test_recovery.py::test_lost_write test_lab.py::test_release test_recovery.py::test_after_append`

One byte sufficed. Reserve inside atomic failed. The private memory backend saved the byte, then a local wrapper raised TimeoutError. The upload remained writing. Repeating reserve recovered its token. A second write conflicted. Finalizing twice yielded revision 1 and the original byte. On a purchase, rollback removed the published revision and retry reused the staged bytes. Another tenant could not read it. Denied authorization failed even for an already published token.

The wrapper simulates a lost return at the original name. A backend rename with a lost response may leave untracked bytes. Remote durability, scanning, cleanup and concurrent overwrites are inconclusive.

1. Retain the request key before staging and recover the same token. Keep reserve and write outside atomic. Recheck purchase terms and authorization when finalizing inside release.
2. Pin tenant, document key and revision for subsequent reads. Plan explicit orphan review for renamed objects before using a remote backend.
