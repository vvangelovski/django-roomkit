import json
from inspect import signature

import pytest
from decisionroom.tables import Rule, Table, publish
from django.test import RequestFactory
from engineroom import available_operations
from fieldroom.protocol import ProtocolError, parse_command
from flowroom import Conflict, Rooms, Store, Team
from mailroom.api import enqueue
from mailroom.models import Delivery
from mailroom.planner import ledger_sender

from bridge import DjangoStore, receive
from demo import approve, purchase
from procurement.operations import panel


def test_discovery(pair):
    a, b = pair
    row = purchase(a, b)
    request = RequestFactory().get("/")
    request.user = a
    request.workspace = "south"
    assert available_operations(request, row) is None
    request.workspace = "north"
    assert [op["key"] for op in available_operations(request, row)] == ["approve"]
    assert approve(a, row, 1).ok
    assert available_operations(request, row) == []
    request.user = b
    assert [op["key"] for op in available_operations(request, row)] == ["approve"]


def test_freeze(pair):
    a, b = pair
    row = purchase(a, b, 49999)
    assert approve(a, row, 1).ok
    (event,) = DjangoStore().read("north", f"purchase:{row.pk}")
    receive(event)
    ledger_sender(lambda _: pytest.fail("rerouted"))(event)
    assert Delivery.objects.get().target == "desk:1"
    with pytest.raises(TypeError):
        signature(enqueue).bind(run="one", idempotency_key=("one", 1))


def test_rooms():
    table = publish(
        Table("buy", 1, "units", "flag", 2, (Rule("any", 0, 2, None, "buyer"),))
    )
    with Store() as db:
        rooms = Rooms(db)
        state = rooms.decisionroom(
            "one", panel, table, {"units": 1, "flag": False}, now=0
        )
        assert state.data["facts"]["route"] == "buyer"
        desk = Team({"buyer": frozenset(["ada"])}).desk(db, now=0)
        assert rooms.backroom(desk, "ada", "buyer")[0]["run"].raw == "one"
        assert not rooms.backroom(desk, "ben", "buyer")
        cmd = {
            "key": "vote",
            "run": "one",
            "expected": 1,
            "seat": "buyer",
            "path": "review",
            "now": 1,
        }
        with pytest.raises(ProtocolError):
            parse_command(json.dumps(cmd).encode())
        list(rooms.fieldroom(desk, "ada", [cmd]))
        assert db.get("one").revision == 2
        with pytest.raises(Conflict):
            list(rooms.fieldroom(desk, "ada", [{"command_id": "id"}]))
