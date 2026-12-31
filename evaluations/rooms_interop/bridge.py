import json

from ledgerroom import Event
from ledgerroom.django.store import DjangoStore
from mailroom.api import Route
from mailroom.planner import ledger_sender


def expected_event(record, kind, **facts):
    stream = f"{record._meta.model_name}:{record.pk}"
    return Event(
        record.tenant,
        stream,
        1,
        f"{stream}:1",
        kind,
        json.dumps(facts, sort_keys=True),
    )


def publish(record, kind, **facts):
    DjangoStore().append(expected_event(record, kind, **facts))


def verify_event(record, kind, **facts):
    from flowroom import Conflict

    expected = expected_event(record, kind, **facts)
    if DjangoStore().read(record.tenant, expected.stream) != (expected,):
        raise Conflict("Missing or altered terminal event")
    return expected


def routes(event):
    return [Route("v1", "dispatch", "record", "desk:1", {"stream": event.stream})]


receive = ledger_sender(routes)
