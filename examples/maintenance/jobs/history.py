"""Only call timeline after applying the desk's current visibility rules."""

import json
from ledgerroom import Event
from ledgerroom.django.store import DjangoStore
from ledgerroom.projections import Projection
from ledgerroom.streams import read_page
from mailroom.models import Delivery


def stream(job):
    return f"maintenance/{job.pk}"


def append(job, event, photo):
    job.refresh_from_db()
    data = dict(
        action=event.action,
        actor=event.actor,
        tech=job.tech,
        manager=job.manager,
        revision=job.revision,
        state=job.state,
        delivery=str(event.pk),
        photo=photo,
        priority=event.priority,
    )
    if event.action in ("reassign", "escalate"):
        data["reason"] = event.reason or "unspecified"
    DjangoStore().append(
        Event(
            job.shop,
            stream(job),
            job.revision - 1,
            f"maintenance/{event.pk}",
            "maintenance.v1",
            json.dumps(data),
        )
    )


def fold(state, event):
    if event.kind != "maintenance.v1":
        raise ValueError("Unknown maintenance event")
    change = json.loads(event.body)
    return dict(
        count=state.get("count", 0) + 1,
        last=change,
        photo=change["photo"] or state.get("photo"),
    )


summary = Projection("maintenance", 1, dict, fold)


def timeline(job):
    store = DjangoStore()
    head = store.projection_head(job.shop, stream(job))
    page = read_page(
        store, job.shop, stream(job), after=max(0, head - 20), head=head, limit=20
    )
    changes = [json.loads(event.body) for event in page.events]
    deliveries = {
        row.plan.event_id: row
        for row in Delivery.objects.select_related("plan").filter(
            plan__tenant=job.shop,
            plan__source="maintenance",
            plan__event_id__in=[change["delivery"] for change in changes],
        )
    }
    lines = ["Latest 20 changes"] if head > 20 else []
    for change in changes:
        delivery = deliveries.get(change["delivery"])
        dispatch = "No delivery record"
        if delivery:
            unit = "attempt" if delivery.attempts == 1 else "attempts"
            dispatch = f"{delivery.state} ({delivery.attempts} {unit})"
        detail = change.get("reason") or change["priority"]
        photo = change["photo"]
        ref = f" · {photo['key']} v{photo['number']}" if photo else ""
        lines.append(
            f"r{change['revision']} {change['action']} by #{change['actor']} {detail}{ref} · {dispatch}"
        )
    return " / ".join(lines) or "No recorded changes"
