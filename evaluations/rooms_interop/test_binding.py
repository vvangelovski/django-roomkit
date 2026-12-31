"""P1 regressions against the host at 43ffb69."""

import pytest
from engineroom import Status
from fieldroom.models import Receipt
from flowroom import Conflict
from flowroom.models import Entry, Instance
from storeroom.models import Revision

from binding import fingerprint
from bridge import DjangoStore
from demo import approve, inspect, purchase
from maintenance import fieldroom as repairs
from maintenance.models import Repair
from procurement import operations


@pytest.mark.parametrize(
    "attack", ["revision", "actor", "typed", "workflow", "seat", "late"]
)
def test_changed_vote(pair, attack, monkeypatch):
    a, b = pair
    row = purchase(a, b)
    assert approve(a, row, 1).ok
    row.refresh_from_db()
    if attack == "revision":
        row.revision += 1
    elif attack == "actor":
        row.first_actor = 99
    elif attack == "typed":
        row.evidence["decision"]["policy"]["version"] = True
    elif attack == "workflow":
        case = Instance.objects.get()
        case.state["facts"]["binding"] = "other"
        case.save()
    elif attack == "seat":
        row.finance = 99
        b.pk = 99
    else:
        original = operations.publish

        def change(*args, **kwargs):
            original(*args, **kwargs)
            type(row).objects.filter(pk=row.pk).update(item="motor")

        monkeypatch.setattr(operations, "publish", change)
    row.save()
    assert approve(b, row, row.revision).status == Status.CONFLICT
    row.refresh_from_db()
    assert not row.released and not Revision.objects.exists()
    assert not DjangoStore().read("north", f"purchase:{row.pk}")


def test_stale_inspection(pair):
    a, _ = pair
    job = Repair.objects.create(tenant="north", asset="mill", technician=a.pk)
    Repair.objects.filter(pk=job.pk).update(asset="fill")
    assert inspect(a, job).status_code == 403
    assert not Receipt.objects.exists()


def test_history(pair):
    a, b = pair
    row = purchase(a, b)
    assert approve(a, row, 1).ok
    Entry.objects.filter(key="buyer").update(actor="99")
    assert approve(b, row, 2).status == Status.CONFLICT


def test_retry_voters(pair):
    a, b = pair
    row = purchase(a, b)
    first = fingerprint(operations.snapshot(row, 1))
    second = fingerprint(operations.snapshot(row, 2))
    assert approve(a, row, 1).ok
    assert approve(b, row, 2, preview=first).status == Status.CONFLICT
    assert approve(b, row, 2, preview=second).ok
    event = operations.recover("north", a, row.pk, 1, first)
    assert operations.recover("north", b, row.pk, 2, second) == event
    with pytest.raises(Conflict):
        operations.recover("north", b, row.pk, 1, first)
    with pytest.raises(Conflict):
        operations.recover("south", a, row.pk, 1, first)
    row.refresh_from_db()
    row.evidence["decision"]["selected"] = []
    row.save()
    with pytest.raises(Conflict):
        operations.recover("north", a, row.pk, 1, first)


def test_maintenance_recovery(pair, monkeypatch):
    a, b = pair
    job = Repair.objects.create(tenant="north", asset="mill", technician=a.pk)
    preview = fingerprint(repairs.snapshot(job, 1, "stop"))
    answers = {"result": "stop", "preview": preview}
    original = repairs.publish

    def alter(*args, **kwargs):
        original(*args, **kwargs)
        Repair.objects.filter(pk=job.pk).update(asset="fill")

    with monkeypatch.context() as patch:
        patch.setattr(repairs, "publish", alter)
        assert inspect(a, job, answers=answers).status_code == 403
    assert not Receipt.objects.exists() and not Entry.objects.exists()
    assert not DjangoStore().read("north", f"repair:{job.pk}")
    assert inspect(a, job, answers=answers).status_code == 200
    event = repairs.recover("north", a, job.pk, 1, preview)
    assert event == repairs.recover("north", a, job.pk, 1, preview)
    for tenant, actor in [("north", b), ("south", a)]:
        with pytest.raises(Conflict):
            repairs.recover(tenant, actor, job.pk, 1, preview)
    job.refresh_from_db()
    job.evidence["decision"]["value"] = "return"
    job.save()
    with pytest.raises(Conflict):
        repairs.recover("north", a, job.pk, 1, preview)


def test_copied_preview(pair):
    a, b = pair
    job = Repair.objects.create(tenant="north", asset="mill", technician=a.pk)
    for field, value in [("tenant", "south"), ("pk", job.pk + 1)]:
        source = Repair.objects.get(pk=job.pk)
        setattr(source, field, value)
        copied = fingerprint(repairs.snapshot(source, 1, "stop"))
        assert (
            inspect(a, job, answers={"result": "stop", "preview": copied}).status_code
            == 403
        )
    row = purchase(a, b)
    for field, value in [("tenant", "south"), ("pk", row.pk + 1)]:
        source = type(row).objects.get(pk=row.pk)
        setattr(source, field, value)
        assert (
            approve(
                a, row, 1, preview=fingerprint(operations.snapshot(source, 1))
            ).status
            == Status.CONFLICT
        )
    assert not Entry.objects.exists() and not Receipt.objects.exists()


def test_stage_retry(pair):
    a, b = pair
    row = purchase(a, b)
    token = row.quote
    operations.stage(row, b"rotor quote")
    assert row.quote == token
    assert approve(a, row, 1).ok
    with pytest.raises(Conflict):
        operations.stage(row, b"rotor quote")


@pytest.mark.parametrize("attack", ["item", "cent", "forged"])
def test_same_revision_change(pair, attack):
    a, b = pair
    row = purchase(a, b)
    assert approve(a, row, 1).ok
    row.refresh_from_db()
    if attack == "cent":
        row.cents -= 1
    else:
        row.item = "motor"
    if attack == "forged":
        row.evidence = operations.snapshot(row, 1)
    row.save()
    assert approve(b, row, 2).status == Status.CONFLICT
    assert not Revision.objects.exists()


def test_late_policy(pair, monkeypatch):
    from decisionroom import Matrix

    a, b = pair
    row = purchase(a, b)
    assert approve(a, row, 1).ok
    draft = operations.policy.document
    draft["rules"][0]["when"][0][2] = "500.01"
    candidate = Matrix(draft).publish()
    original = operations.publish

    def drift(*args, **kwargs):
        original(*args, **kwargs)
        monkeypatch.setattr(operations, "policy", candidate)

    monkeypatch.setattr(operations, "publish", drift)
    assert approve(b, row, 2).status == Status.CONFLICT
    assert not Revision.objects.exists()
    assert not DjangoStore().read("north", f"purchase:{row.pk}")


def test_inspection_policy(pair, monkeypatch):
    from decisionroom import Matrix

    a, _ = pair
    job = Repair.objects.create(tenant="north", asset="mill", technician=a.pk)
    preview = fingerprint(repairs.snapshot(job, 1, "pass"))
    draft = repairs.policy.document
    draft["version"] = 2
    with monkeypatch.context() as patch:
        patch.setattr(repairs, "policy", Matrix(draft).publish())
        assert (
            inspect(a, job, answers={"result": "pass", "preview": preview}).status_code
            == 403
        )
    assert (
        inspect(a, job, answers={"result": "pass", "preview": preview}).status_code
        == 200
    )
    job.refresh_from_db()
    assert job.evidence["decision"]["value"] == "return"


@pytest.mark.parametrize("cents", [49999, 50000, 50001])
def test_decimal_context(pair, cents):
    from decimal import localcontext

    row = purchase(*pair, cents)
    expected = operations.snapshot(row, 1)
    assert expected["decision"]["value"] == ("buyer" if cents < 50000 else "panel")
    with localcontext() as ctx:
        ctx.prec = 4
        assert operations.snapshot(row, 1) == expected
