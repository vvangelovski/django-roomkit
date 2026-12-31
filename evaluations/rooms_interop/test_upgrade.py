import pytest
from django.db import IntegrityError, transaction

from demo import inspect
from maintenance.models import Repair


def test_record_lifetime(pair):
    a, _ = pair
    old = Repair.objects.create(tenant="north", asset="lathe", technician=a.pk)
    token = old.incarnation
    Repair.objects.filter(pk=old.pk).delete()
    with pytest.raises(IntegrityError), transaction.atomic():
        Repair.objects.create(
            pk=old.pk, incarnation=token, tenant="north", asset="lathe", technician=a.pk
        )
    fresh = Repair.objects.create(
        pk=old.pk, tenant="north", asset="lathe", technician=a.pk
    )
    assert fresh.incarnation != token
    with pytest.raises(IntegrityError), transaction.atomic():
        Repair.objects.filter(pk=fresh.pk).update(incarnation=token)
    from fieldroom.protocol import Command

    if "incarnation" in Command.__annotations__:
        assert inspect(a, old).json()["error"]["code"] == "stale_incarnation"
    assert inspect(a, fresh).status_code == 200


def test_two_repairs(pair):
    a, _ = pair
    rows = [
        Repair.objects.create(tenant="north", asset=x, technician=a.pk)
        for x in ("motor", "mill")
    ]
    receipts = [inspect(a, row) for row in rows]
    assert [r.status_code for r in receipts] == [200, 200]
    assert receipts[0].json()["command_id"] != receipts[1].json()["command_id"]


def test_never_rebind_complete_legacy_command(pair):
    from fieldroom.protocol import Command

    from binding import fingerprint
    from maintenance.fieldroom import snapshot

    actor, _ = pair
    old = Repair.objects.create(tenant="north", asset="mill", technician=actor.pk)
    wire = {
        "command_id": "00000000-0000-4000-8000-000000000033",
        "action_version": 2,
        "base_revision": "1",
        "answers": {"result": "stop", "preview": fingerprint(snapshot(old, 1, "stop"))},
    }
    if "incarnation" not in Command.__annotations__:
        assert inspect(actor, old, **wire).status_code == 200
        return
    Repair.objects.filter(pk=old.pk).delete()
    replacement = Repair.objects.create(
        pk=old.pk, tenant="north", asset="mill", technician=actor.pk
    )
    assert inspect(actor, replacement, **wire).status_code == 400
    replacement.refresh_from_db()
    assert not replacement.result
