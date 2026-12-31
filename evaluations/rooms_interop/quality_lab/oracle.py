"""Independent, standard-library audit of a bounded inspection history."""

import json
from hashlib import sha256
from pathlib import Path
from typing import Any


def require(condition: bool) -> None:
    if not condition:
        raise ValueError("invalid quality history")


def audit(events: list[dict[str, Any]], spec: list[int]) -> list[str]:
    try:
        return _audit(events, spec)
    except (KeyError, TypeError, IndexError) as exc:
        raise ValueError("invalid quality history") from exc


def _audit(events: list[dict[str, Any]], spec: list[int]) -> list[str]:
    require(isinstance(events, list) and 1 <= len(events) <= 8)
    require(
        isinstance(spec, list) and len(spec) == 2 and all(type(x) is int for x in spec)
    )
    require(0 <= spec[0] <= spec[1] <= 2000)
    head = events[0]
    require(head["kind"] == "receive" and head["limits"] == spec)
    require(all(type(x) is int for x in head["limits"]))
    require(type(head["spec"]) is int and head["spec"] >= 1)
    require(isinstance(head["roles"], list) and len(head["roles"]) == 3)
    require(all(type(role) is int for role in head["roles"]))
    require(head["supplier"] in {"new", "rated"})
    count = 2 if head["supplier"] == "new" else 1
    require(type(head["count"]) is int and head["count"] == count)
    lower, upper = spec
    state = "received"
    states = []
    for revision, event in enumerate(events, 1):
        require(type(event["revision"]) is int and event["revision"] == revision)
        if revision > 1:
            require(type(event["actor"]) is int)
        kind = event["kind"]
        if revision == 1:
            require(len(set(head["roles"])) == 3)
        elif state in ("received", "retest"):
            require(kind == "sample" and event["actor"] == head["roles"][0])
            values = event["values"]
            require(
                isinstance(values, list)
                and len(values) == count
                and all(type(x) is int and 0 <= x <= 2000 for x in values)
            )
            passed = min(values) >= lower and max(values) <= upper
            state = "eligible" if passed else "quarantine"
            require(event["ncr"] == (None if passed else "NCR-1"))
        elif state == "quarantine":
            require(
                kind == "correct"
                and isinstance(event["action"], str)
                and bool(event["action"].strip())
                and event["actor"] == head["roles"][1]
            )
            state = "corrected"
        elif state == "corrected":
            require(
                kind == "prevent"
                and isinstance(event["action"], str)
                and bool(event["action"].strip())
                and event["actor"] == head["roles"][1]
            )
            state = "retest"
        elif state in ("eligible", "review"):
            require(
                kind == "vote"
                and event["actor"] == head["roles"][1 if state == "eligible" else 2]
            )
            state = "review" if state == "eligible" else "released"
        else:
            raise ValueError("transition after release")
        require(event["state"] == state)
        states.append(state)
    return states


if __name__ == "__main__":
    raw = Path(__file__).with_name("expected.json").read_bytes()
    print(audit(json.loads(raw), [995, 1005]))
    print(sha256(raw).hexdigest())
