"""Host-only approval contracts. A digest identifies a preview, never a principal."""

import json
from hashlib import sha256
from typing import Any

from flowroom import Conflict
from flowroom import django as workflow
from flowroom.models import Entry, Instance

Evidence = dict[str, Any]


def canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def identical(actual: object, expected: object) -> None:
    try:
        if canonical(actual) == canonical(expected):
            return
    except (TypeError, ValueError):
        pass
    raise Conflict("Approval evidence changed")


def fingerprint(snapshot: Evidence) -> str:
    return sha256(canonical(snapshot).encode()).hexdigest()


def bind(
    row: Any,
    revision: int,
    starter: int,
    terms: Evidence,
    policy: Any,
    facts: Evidence,
    flow: Any,
) -> Evidence:
    decision = policy.decide(facts)
    return {
        "schema": 1,
        "starter": starter,
        "tenant": row.tenant,
        "record": row._meta.label_lower,
        "id": row.pk,
        "revision": revision,
        "terms": terms,
        "policy_version": policy.document["version"],
        "decision": decision.evidence,
        "workflow": flow.document,
    }


def run_key(snapshot: Evidence) -> str:
    return f"{snapshot['tenant']}:{snapshot['record']}:{snapshot['id']}"


def verify_case(flow: Any, snapshot: Evidence, votes: list[tuple[str, int]]) -> None:
    """Reconstruct the only valid state from pinned inputs and approved seats."""
    facts = {"binding": fingerprint(snapshot)}
    expected = flow.start(now=0, **facts)
    starter = str(snapshot["starter"])
    history = [
        (
            "start",
            starter,
            1,
            {"action": "start", "now": 0, "facts": facts},
            expected.data,
        )
    ]
    for step, (seat, actor) in enumerate(votes, 1):
        expected = flow.apply(
            expected, "vote", now=step, path="review", seat=seat, actor=str(actor)
        )
        request = {
            "action": "vote",
            "expected": step,
            "now": step,
            "args": {"path": "review", "seat": seat, "actor": str(actor)},
            "target": None,
        }
        history.append((seat, str(actor), step + 1, request, expected.data))
    case = Instance.objects.select_for_update().filter(pk=run_key(snapshot)).first()
    if case is None:
        raise Conflict("Missing workflow")
    entries = (
        Entry.objects.filter(instance=case)
        .order_by("revision")
        .values_list("key", "actor", "revision", "request", "result")
    )
    identical(list(entries[: len(history) + 1]), history)
    identical(case.definition, flow.document)
    identical(case.revision, expected.revision)
    identical(case.state, expected.data)


def cast(flow: Any, snapshot: Evidence, votes: list[tuple[str, int]]) -> bool:
    run = run_key(snapshot)
    seat, actor = votes[-1]
    if len(votes) == 1:
        if Instance.objects.filter(pk=run).exists():
            raise Conflict("Workflow already exists")
        workflow.start(
            run, flow, actor=str(actor), now=0, binding=fingerprint(snapshot)
        )
    verify_case(flow, snapshot, votes[:-1])

    def authorized(identity: str, instance: Any, command: Evidence) -> bool:
        return (
            instance.pk == run and str(dict(votes)[command["args"]["seat"]]) == identity
        )

    try:
        state = workflow.send(
            run,
            "vote",
            actor=str(actor),
            authorize=authorized,
            key=seat,
            expected=len(votes),
            now=len(votes),
            path="review",
            seat=seat,
        )
    except PermissionError as exc:
        raise Conflict("Seat changed") from exc
    verify_case(flow, snapshot, votes)
    return bool(state.status == "completed")


def advance(row: Any, **updates: Any) -> None:
    """Never overwrite changed terms, including same-revision edits."""
    original = {
        field.attname: getattr(row, field.attname)
        for field in row._meta.concrete_fields
    }
    if original["evidence"] is None:
        del original["evidence"]
        original["evidence__isnull"] = True
    changed = (
        type(row)
        .objects.filter(**original)
        .update(revision=row.revision + 1, **updates)
    )
    if changed != 1:
        raise Conflict("Changed before commit")
    row.refresh_from_db()
