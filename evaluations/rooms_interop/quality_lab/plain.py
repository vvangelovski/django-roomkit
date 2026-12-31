"""Django-only control for the same serial fixtures."""

from django.core.exceptions import PermissionDenied
from django.db import transaction

from .models import Ack, Journal, Lot, Spec
from .service import validate_stream


def publish(tenant, version, limits):
    Spec.objects.create(tenant=tenant, version=version, limits=limits)


def read(tenant, version):
    return Spec.objects.get(tenant=tenant, version=version).limits


def supplier(name):
    return {"new": 2, "rated": 1}[name], None


def measure(values, limits):
    return all(limits[0] <= x <= limits[1] for x in values), None


def record(lot, event, evidence):
    Journal.objects.create(lot=lot, revision=lot.revision, payload=event)


def history(tenant, code):
    events = list(
        Journal.objects.filter(lot__tenant=tenant, lot__code=code, lot__mode="plain")
        .order_by("revision")
        .values_list("payload", flat=True)
    )
    validate_stream(events, tenant, code, read)
    return events


@transaction.atomic
def submit(tenant, actor, pk, key, revision, values):
    from .service import sample

    if (
        any(type(n) is not int for n in (actor, pk, revision))
        or not isinstance(values, list)
        or any(type(x) is not int for x in values)
    ):
        raise ValueError("integer identities, revision and readings required")
    body = {"id": pk, "revision": revision, "values": values}
    scope = {"tenant": tenant, "actor": actor, "command": key}
    prior = Ack.objects.filter(**scope).first()
    if prior:
        if prior.body != body:
            raise ValueError("changed command")
        return prior.revision
    row = Lot.objects.select_for_update().get(
        pk=pk, mode="plain", tenant=tenant, inspector=actor
    )
    if row.revision != revision:
        raise ValueError("stale")
    sample(row, actor, values)
    Ack.objects.create(**scope, body=body, revision=row.revision)
    return row.revision


@transaction.atomic
def vote(tenant, actor, pk, revision):
    from .service import append, check_review

    lot = Lot.objects.select_for_update().get(pk=pk, mode="plain", tenant=tenant)
    check_review(lot)
    if lot.revision != revision or (lot.state, actor) not in {
        ("eligible", lot.qa),
        ("review", lot.lead),
    }:
        raise PermissionDenied
    append(
        lot, "vote", "review" if lot.state == "eligible" else "released", actor=actor
    )
