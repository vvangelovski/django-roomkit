"""One host, disposable SQLite + private files, sequential interpreter boundaries."""

import json
import shutil
import subprocess
import sys
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from uuid import UUID

ROOT = Path(__file__).resolve().parent
BASE = "83c35fd39e72ff8ff44fced17ad733f28a04b91c"
if str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))
from upgrade_paths import environment, verify


def child(path: Path, profile: str, step: str) -> None:
    import django
    from django.conf import settings
    from django.core.management import call_command
    from django.db import connection, transaction

    settings.DATABASES["default"]["NAME"] = path / "db"
    settings.STORAGES["default"] = {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
        "OPTIONS": {"location": str(path / "media")},
    }
    django.setup()
    verify(profile)
    from django.contrib.auth.models import User
    from django.test import Client
    from fieldroom.models import Receipt
    from ledgerroom.django.models import Pending
    from ledgerroom.django.store import DjangoStore
    from mailroom.models import Delivery, Plan
    from storeroom import documents
    from storeroom.models import Revision

    from binding import fingerprint
    from bridge import receive
    from demo import approve, purchase
    from maintenance.fieldroom import snapshot
    from maintenance.models import Repair
    from procurement import operations
    from procurement.models import Purchase
    from quality_lab import rooms, scenario, service
    from quality_lab.models import Lot

    assert Path(str(sys.modules["demo"].__file__)).resolve().parent == Path.cwd()
    if step == "seed":
        call_command("migrate", run_syncdb=True, verbosity=0, interactive=False)
        scenario.actors()
    elif step == "upgrade":
        call_command(
            "migrate",
            "quality_lab",
            "0001",
            fake_initial=True,
            verbosity=0,
            interactive=False,
        )
        call_command("migrate", run_syncdb=True, verbosity=0, interactive=False)
    call_command("check", verbosity=0)
    a, b, c = User.objects.order_by("pk")
    client = Client(**{"lab.workspace": "north", "lab.actor": a})
    store = DjangoStore()

    def post(pair: list[Any]) -> Any:
        return client.post(pair[0], pair[1], content_type="application/json")

    def receipt(pair: list[Any]) -> Any:
        headers = {}
        if "account_id" in pair[1]:
            _, _, _, _, resource, record, _, action = pair[0].split("/")
            content = ["fieldroom.v1", resource, record, action, pair[1]]
            raw = json.dumps(
                content, sort_keys=True, ensure_ascii=False, separators=(",", ":")
            )
            headers["Fieldroom-Intent"] = sha256(raw.encode()).hexdigest()
        return client.get(
            "/field/v1/commands/" + pair[1]["command_id"], headers=headers
        )

    def compose(resource: str, pk: int, key: int, answers: dict[str, str]) -> list[Any]:
        action = "inspect" if resource == "repairs" else "measure"
        body = {
            "command_id": str(UUID(int=key, version=4)),
            "action_version": 2 if resource == "repairs" else 1,
            "base_revision": "1",
            "answers": answers,
        }
        if profile == "new":
            current = client.get("/field/v1/resources/" + resource).json()
            assert current["workspace"] == "north" and current["account"]["id"] == str(
                a.pk
            )
            original = next(x for x in current["records"] if x["id"] == str(pk))
            assert original["revision"] == "1"
            body["incarnation"] = original["incarnation"]
            body["workspace"] = current["workspace"]
            body["account_id"] = current["account"]["id"]
        return [f"/field/v1/resources/{resource}/{pk}/actions/{action}", body]

    def repair_cmd(row: Any, key: int) -> list[Any]:
        return compose(
            "repairs",
            row.pk,
            key,
            {"result": "stop", "preview": fingerprint(snapshot(row, 1, "stop"))},
        )

    evidence = path / "original.json"
    device = path / "reviewed.json"
    if step == "seed":
        done, pending = [
            Repair.objects.create(tenant="north", asset=x, technician=a.pk)
            for x in ("mill", "pump")
        ]
        accepted = repair_cmd(done, 11)
        assert post(accepted).status_code == 200

        def lose(event: Any) -> None:
            receive(event)
            raise TimeoutError

        try:
            store.drain(lose, limit=1)
        except TimeoutError:
            pass
        assert Plan.objects.count() == Delivery.objects.count() == 1
        order = purchase(a, b)
        assert approve(a, order, 1).ok
        rooms.publish("north", 1, [995, 1005])
        lots = [
            service.receive("rooms", "north", code, "rated", [a.pk, b.pk, c.pk])
            for code in ("P1", "P2")
        ]
        assert (
            post(compose("lots", lots[0].pk, 12, {"readings": "1005"})).status_code
            == 200
        )
        assert scenario.approve(b, lots[0].pk, 2).ok
        rooms.publish("north", 2, [996, 1004])
        evidence.write_text(
            json.dumps(
                {
                    "done": accepted,
                    "repair": repair_cmd(pending, 13),
                    "lot": compose("lots", lots[1].pk, 14, {"readings": "995"}),
                    "finance": fingerprint(operations.snapshot(order, 2)),
                },
                sort_keys=True,
            )
        )
    else:
        saved = json.loads(evidence.read_text())
        order = Purchase.objects.get()
        pending = Repair.objects.get(asset="pump")
        first, second = Lot.objects.order_by("pk")
        if profile == "new":
            # Legacy receipts retain their slot, but cannot prove record lifetime.
            assert receipt(saved["done"]).status_code == 404
            assert (
                Receipt.objects.get(
                    command_id=saved["done"][1]["command_id"]
                ).incarnation
                is None
            )
        else:
            assert receipt(saved["done"]).json()["revision"] == "2"
        assert rooms.read("north", 1) == [995, 1005] and rooms.read("north", 2) == [
            996,
            1004,
        ]
        uri = "/field/v1/commands/" + saved["done"][1]["command_id"]
        for workspace, user in (("south", a), ("north", b)):
            assert (
                Client(**{"lab.workspace": workspace, "lab.actor": user})
                .get(uri)
                .status_code
                == 404
            )
        if step == "upgrade":
            for model in (Repair, Lot):
                assert (
                    len(set(model.objects.values_list("incarnation", flat=True))) == 2
                )
            for command in ("done", "repair", "lot"):
                assert (
                    post(saved[command]).json()["error"]["code"] == "malformed_request"
                )
            assert receipt(saved["repair"]).status_code == 404
            assert not pending.result and second.state == "received"
            # Simulate separate human review of fresh snapshots, not a rewrite of queued commands.
            device.write_text(
                json.dumps(
                    [
                        repair_cmd(pending, 23),
                        compose("lots", second.pk, 24, {"readings": "995"}),
                    ]
                )
            )
        elif step == "verify":
            for pair in json.loads(device.read_text()):
                ack = receipt(pair)
                assert ack.status_code == 200 and ack.json() == post(pair).json()
                assert ack.json()["revision"] == "2"
                pair[1]["base_revision"] = "2"
                assert post(pair).json()["error"]["code"] == "command_id_reused"
            # Retire an account only inside a rolled-back synthetic transaction.
            with transaction.atomic():
                User.objects.filter(pk=a.pk).delete()
                successor = User.objects.create(pk=a.pk, username="successor")
                other = Client(**{"lab.workspace": "north", "lab.actor": successor})
                assert other.get(uri).status_code == 404
                assert (
                    other.get("/field/v1/manifest")
                    .json()["account"]["id"]
                    .startswith("fr:")
                )
                transaction.set_rollback(True)
            assert receipt(saved["done"]).status_code == 404
            assert store.drain(receive, limit=1) == 0
            assert (
                order.released
                and pending.result == "stop"
                and first.state == "released"
            )
            assert (
                operations.recover("north", b, order.pk, 2, saved["finance"]).kind
                == "released"
            )
            assert rooms.history("north", "P2")[-1]["state"] == "eligible"
        else:
            assert (
                not order.released and order.revision == 2 and first.state == "review"
            )
            assert (
                store.drain(receive, limit=1) == 1
                and Plan.objects.count() == Delivery.objects.count() == 1
            )
            if profile == "new":
                queued = json.loads(device.read_text())
                wrong = json.loads(device.read_text())[0]
                wrong[1]["incarnation"] = str(UUID(int=99))
                assert post(wrong).json()["error"]["code"] == "stale_incarnation"
            else:
                queued = [saved["repair"], saved["lot"]]
                assert post(saved["done"]).json() == receipt(saved["done"]).json()

            def finish() -> None:
                for pair in queued:
                    assert post(pair).status_code == 200
                assert approve(b, order, 2, preview=saved["finance"]).ok
                assert scenario.approve(c, first.pk, 3).ok

            with transaction.atomic():
                finish()
                transaction.set_rollback(True)
            assert Receipt.objects.count() == 2 and Revision.objects.count() == 2
            assert Pending.objects.count() == 4 and Plan.objects.count() == 1
            assert receipt(queued[0]).status_code == 404
            assert (
                not store.read("north", f"purchase:{order.pk}")
                and len(rooms.history("north", "P1")) == 3
            )
            assert not Repair.objects.get(pk=pending.pk).result
            assert not Purchase.objects.get().released
            finish()
            assert (
                documents.read_bytes("north", f"quote-{order.pk}", 1) == b"rotor quote"
            )
            assert rooms.history("north", "P1")[-1]["state"] == "released"
            assert Receipt.objects.count() == 4

            def deliver(event: Any) -> None:
                (rooms.receive if event.stream.startswith("lot:") else receive)(event)

            assert store.drain(deliver, limit=8) == 8
            assert Plan.objects.count() == 9 and Delivery.objects.count() == 4
    connection.close()
    print("verified", profile, step, flush=True)


def rehearse() -> None:
    with TemporaryDirectory() as directory:
        root = Path(directory)
        old = root / "original"
        # Recreate the old host from hash-pinned shared files plus frozen overrides.
        baseline = ROOT / "baseline"
        for name, digest in json.loads((baseline / "files.json").read_text()).items():
            source = baseline / (name + ".in")
            data = (source if source.exists() else ROOT / name).read_bytes()
            if sha256(data).hexdigest() != digest:
                raise RuntimeError(f"Host {BASE} fixture drift: {name}")
            target = old / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)

        def run(folder: str, profile: str, step: str) -> None:
            host = ROOT if profile == "new" else old
            subprocess.run(
                [
                    sys.executable,
                    "-c",
                    "import runpy,sys; runpy.run_path(sys.argv[1],run_name='__main__')",
                    str(Path(__file__).resolve()),
                    str(root / folder),
                    profile,
                    step,
                ],
                cwd=host,
                env=environment(profile, host),
                check=True,
            )

        seed = root / "seed"
        seed.mkdir()
        run("seed", "old", "seed")
        for branch in ("mixed", "candidate", "restore"):
            shutil.copytree(seed, root / branch)
        run("mixed", "mixed", "finish")
        run("candidate", "new", "upgrade")
        run("candidate", "new", "finish")
        run("candidate", "new", "verify")
        run("restore", "old", "finish")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    if len(sys.argv) == 1:
        rehearse()
    else:
        child(Path(sys.argv[-3]), sys.argv[-2], sys.argv[-1])
