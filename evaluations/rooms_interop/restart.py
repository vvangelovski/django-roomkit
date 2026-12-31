"""Contrast a separately committed Store with Django's transaction."""

import json
import sys
from hashlib import sha256
from pathlib import Path

from django.db import transaction
from flowroom import Conflict, Store

from demo import setup


def run(phase: str, path: Path) -> None:
    setup()
    from maintenance.models import Repair
    from procurement.operations import panel

    case = "north:case"

    def first(db: Store, actor: str = "1") -> str:
        state = db.send(
            case,
            "vote",
            key="a",
            expected=1,
            now=1,
            path="review",
            seat="buyer",
            actor=actor,
        )
        assert state.revision == 2 and state.status == "running"
        return sha256(json.dumps(state.data, sort_keys=True).encode()).hexdigest()

    with Store(path) as db:
        if phase == "begin":
            with transaction.atomic():
                Repair.objects.create(asset="test", technician=1, tenant="north")
                db.start(case, panel, now=0)
                digest = first(db)
                transaction.set_rollback(True)
            assert not Repair.objects.exists()
            assert db.get(case).revision == 2
        else:
            assert phase == "resume"
            assert db.get(case).revision == 2
            digest = first(db)
            try:
                first(db, "2")
            except Conflict:
                pass
            else:
                raise AssertionError("altered replay accepted")
            assert len(db.history(case)) == 2
            final = db.send(
                case,
                "vote",
                key="b",
                expected=2,
                now=2,
                path="review",
                seat="finance",
                actor="2",
            )
            assert final.status == "completed"
        print(digest)


if __name__ == "__main__":
    run(sys.argv[1], Path(sys.argv[2]))
