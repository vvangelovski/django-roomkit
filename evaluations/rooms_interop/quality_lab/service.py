from django.core.exceptions import PermissionDenied
from django.db import transaction

from .models import Lot
from .oracle import audit


def adapter(mode):
    if mode == "rooms":
        from . import rooms

        return rooms
    if mode == "plain":
        from . import plain

        return plain
    raise ValueError(mode)


@transaction.atomic
def append(lot, kind, state, evidence=None, **details):
    lot.state = state
    lot.revision += 1
    lot.save()
    event = {"kind": kind, "state": state, "revision": lot.revision, **details}
    adapter(lot.mode).record(lot, event, evidence)
    check_review(
        Lot.objects.get(pk=lot.pk, tenant=lot.tenant, mode=lot.mode, code=lot.code)
    )


@transaction.atomic
def receive(mode, tenant, code, name, roles, version=1):
    if len(set(roles)) != 3 or len(roles) != 3:
        raise PermissionDenied
    api = adapter(mode)
    limits = api.read(tenant, version)
    count, proof = api.supplier(name)
    lot = Lot(
        mode=mode,
        tenant=tenant,
        code=code,
        supplier=name,
        spec=version,
        count=count,
        inspector=roles[0],
        qa=roles[1],
        lead=roles[2],
    )
    append(
        lot,
        "receive",
        "received",
        proof,
        tenant=tenant,
        code=code,
        supplier=name,
        spec=version,
        limits=limits,
        count=count,
        roles=roles,
    )
    return lot


def sample(lot, actor, values):
    if lot.inspector != actor or lot.state not in ("received", "retest"):
        raise PermissionDenied
    if len(values) != lot.count or any(
        type(x) is not int or not 0 <= x <= 2000 for x in values
    ):
        raise ValueError("invalid sample")
    api = adapter(lot.mode)
    passed, proof = api.measure(values, api.read(lot.tenant, lot.spec))
    append(
        lot,
        "sample",
        "eligible" if passed else "quarantine",
        proof,
        actor=actor,
        values=values,
        ncr=None if passed else "NCR-1",
    )


@transaction.atomic
def act(tenant, actor, pk, revision, kind, text):
    lot = Lot.objects.select_for_update().get(pk=pk, tenant=tenant, qa=actor)
    steps = {("quarantine", "correct"): "corrected", ("corrected", "prevent"): "retest"}
    if lot.revision != revision or (lot.state, kind) not in steps or not text.strip():
        raise PermissionDenied
    append(lot, kind, steps[lot.state, kind], actor=actor, action=text)


def validate_stream(events, tenant, code, read):
    if not events:
        return None
    head = events[0]
    if head.get("tenant") != tenant or head.get("code") != code:
        raise ValueError("foreign quality history")
    if type(head.get("spec")) is not int:
        raise ValueError("invalid specification revision")
    limits = read(tenant, head["spec"])
    audit(events, limits)
    return limits


def check_review(lot):
    try:
        events = adapter(lot.mode).history(lot.tenant, lot.code)
    except (ValueError, KeyError, TypeError) as exc:
        raise PermissionDenied("Unverified lot history") from exc
    if not events:
        raise PermissionDenied("Missing lot history")
    first = events[0]
    if (
        len(events) != lot.revision
        or events[-1]["state"] != lot.state
        or first["roles"] != [lot.inspector, lot.qa, lot.lead]
        or first["spec"] != lot.spec
        or first["supplier"] != lot.supplier
        or first["count"] != lot.count
    ):
        raise PermissionDenied
    return events
