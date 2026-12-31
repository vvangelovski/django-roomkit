# Fieldroom

django-fieldroom/README.md lines 63–104 and docs/adr/0010-receipts.md describe workspace, identity and claim order. See django-fieldroom/src/fieldroom/commands.py lines 17–75 and protocol.py lines 45–72 in the same directory.

`./run -m pytest -q test_lab.py::test_receipt test_bridges.py::test_rooms`

The Django test client posted one inspection. A stale base produced stale_revision without a receipt. Rolling back acceptance restored revision 1 and removed receipt and event. Retrying twice yielded the same revision 2 receipt. Changed answers produced command_id_reused. Another account and another workspace got 404. After reassignment the original actor still retrieved the original receipt while a new command got 404. This is historical acknowledgement, separate from current authorization.

Flowroom's Rooms.fieldroom accepted its six-field offline vote and advanced a Store case. The real Fieldroom parser rejected that dictionary. A command_id alone also failed Flowroom's shape check. A device, offline database, real authentication, photos and multi-database routing are deferred.

1. Bind workspace and account to trusted membership. Keep identifiers stable and avoid recycling record keys. Advance revision on every writer, including reassignment.
2. Translate the Fieldroom versioned command into a domain operation on the server. Keep command UUID, vote key and row revision distinct. Use the same database for receipt and mutation.
