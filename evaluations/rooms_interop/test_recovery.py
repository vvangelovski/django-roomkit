from dataclasses import replace
from hashlib import sha256

import pytest
from decisionroom import Matrix
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.db import transaction
from engineroom import Status
from ledgerroom import Collision, Event
from mailroom.models import Delivery, Plan
from storeroom import documents
from storeroom.models import Upload

from bridge import DjangoStore, receive
from demo import approve, purchase
from procurement import operations


def test_drift(pair, monkeypatch):
    a, b = pair
    row = purchase(a, b)
    assert approve(a, row, 1).ok
    draft = operations.policy.document
    draft["version"] = 2
    draft["rules"][0]["when"][0][2] = "500.01"
    candidate = Matrix(draft).publish()
    assert candidate.evaluate({"amount": "500"}) == "buyer"
    monkeypatch.setattr(operations, "policy", candidate)
    assert approve(b, row, 2).status == Status.CONFLICT
    row.refresh_from_db()
    assert row.revision == 2 and not row.released
    assert DjangoStore().read("north", f"purchase:{row.pk}") == ()


def test_lost_write(pair, monkeypatch):
    data = b"x"
    values = {
        "tenant": "north",
        "key": "quote",
        "request": "one",
        "expected": 0,
        "size": 1,
        "digest": sha256(data).hexdigest(),
    }
    with transaction.atomic(), pytest.raises(RuntimeError):
        documents.reserve(**values)
    token = documents.reserve(**values).pk
    save = default_storage.save

    def drop(*args, **kwargs):
        save(*args, **kwargs)
        raise TimeoutError

    with monkeypatch.context() as patch:
        patch.setattr(default_storage, "save", drop)
        with pytest.raises(TimeoutError):
            documents.write("north", token, ContentFile(data))
    assert Upload.objects.get().state == "writing"
    assert documents.reserve(**values).pk == token
    with pytest.raises(documents.Conflict):
        documents.write("north", token, ContentFile(data))
    for _ in range(2):
        rev = documents.finalize(
            "north", token, authorize=lambda doc, _: doc.key == "quote"
        )
        assert rev.number == 1
    assert documents.read_bytes("north", "quote", 1) == data


def test_event_key(pair):
    store = DjangoStore()
    event = Event("north", "job", 1, "one", "done", "{}")
    changed = replace(event, body='{"changed":true}')
    for item in (event, event, replace(event, tenant="south")):
        store.append(item)
        receive(item)
    with pytest.raises(Collision):
        store.append(changed)
    with pytest.raises(ValueError, match="Conflicting event"):
        receive(changed)
    assert store.read("north", "job") == (event,)
    assert set(Plan.objects.values_list("tenant", flat=True)) == {"north", "south"}
    assert Delivery.objects.count() == 2


def test_revoked_vote(pair):
    a, b = pair
    row = purchase(a, b)
    assert approve(a, row, 1).ok
    rows = type(row).objects.filter(pk=row.pk)
    rows.update(buyer=b.pk, revision=3)
    assert approve(b, row, 3).status == Status.CONFLICT
    assert not rows.get().released
    rows.update(buyer=a.pk, revision=4)
    # P1 supersedes the revision-agnostic restoration at 43ffb69.
    assert approve(b, row, 4).status == Status.CONFLICT
    assert not rows.get().released


@pytest.mark.parametrize(
    "change", [{"item": "motor"}, {"quote": "00000000-0000-4000-8000-000000000000"}]
)
def test_substitution(pair, change):
    a, b = pair
    row = purchase(a, b)
    assert approve(a, row, 1).ok
    type(row).objects.filter(pk=row.pk).update(**change, revision=3)
    assert approve(b, row, 3).status == Status.CONFLICT
    assert not type(row).objects.get().released


def test_after_append(pair, monkeypatch):
    from flowroom.models import Entry
    from storeroom.models import Revision

    a, b = pair
    row = purchase(a, b)
    assert approve(a, row, 1).ok
    original = operations.publish

    def interrupt(*args, **kwargs):
        original(*args, **kwargs)
        raise RuntimeError("interrupt after append")

    with monkeypatch.context() as patch:
        patch.setattr(operations, "publish", interrupt)
        with pytest.raises(RuntimeError, match="interrupt after append"):
            approve(b, row, 2)
    row.refresh_from_db()
    assert row.revision == 2 and not row.released
    assert not Revision.objects.exists() and Entry.objects.count() == 2
    assert not DjangoStore().read("north", f"purchase:{row.pk}")
    assert approve(b, row, 2).ok
    assert Revision.objects.count() == 1 and Entry.objects.count() == 3
