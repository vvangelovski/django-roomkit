"""Run two serial interpreters against one disposable SQLite host."""

import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def phase(root: Path, begin: bool) -> None:
    import django
    from django.conf import settings
    from django.core.management import call_command

    settings.DATABASES["default"]["NAME"] = root / "lab.db"
    settings.STORAGES["default"] = {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
        "OPTIONS": {"location": str(root / "objects")},
    }
    django.setup()
    from django.contrib.auth.models import User
    from django.db import connection
    from flowroom import Conflict
    from storeroom import documents

    from binding import fingerprint
    from bridge import DjangoStore
    from demo import actors, approve, inspect, purchase
    from maintenance import fieldroom as repairs
    from maintenance.models import Repair
    from procurement import operations
    from procurement.models import Purchase

    if begin:
        # Simulate the original syncdb schema without an applied migration record.
        from django.db.migrations.executor import MigrationExecutor

        old = (
            MigrationExecutor(connection)
            .loader.project_state([("maintenance", "0001_initial")])
            .apps.get_model("maintenance", "Repair")
        )
        with connection.schema_editor() as editor:
            editor.create_model(old)
        old.objects.create(
            tenant="north", asset="legacy", technician=1, result="stop", revision=2
        )
        call_command(
            "migrate",
            "maintenance",
            "0001",
            fake_initial=True,
            verbosity=0,
            interactive=False,
        )
        call_command("migrate", run_syncdb=True, verbosity=0, interactive=False)
        assert Repair.objects.get(asset="legacy").evidence is None
        a, b = actors()
        job = Repair.objects.create(tenant="north", asset="mill", technician=a.pk)
        row = purchase(a, b)
        previews = [
            fingerprint(repairs.snapshot(job, 1, "stop")),
            fingerprint(operations.snapshot(row, 1)),
            fingerprint(operations.snapshot(row, 2)),
        ]
        assert inspect(a, job).status_code == 200
        assert approve(a, row, 1, preview=previews[1]).ok
        (root / "previews.json").write_text(json.dumps(previews))
    else:
        a, b = User.objects.order_by("pk")
        previews = json.loads((root / "previews.json").read_text())
        job = Repair.objects.get(asset="mill")
        row = Purchase.objects.get()
        legacy = Repair.objects.get(asset="legacy")
        assert legacy.evidence is None and legacy.technician == a.pk
        own_preview = fingerprint(repairs.snapshot(legacy, 1, legacy.result))
        assert own_preview != previews[0]
        try:
            repairs.recover("north", a, legacy.pk, 1, own_preview)
        except Conflict:
            pass
        else:
            raise AssertionError("legacy row accepted")
        assert (
            inspect(a, job, answers={"result": "stop", "preview": previews[0]}).json()[
                "revision"
            ]
            == "2"
        )
        assert repairs.recover("north", a, job.pk, 1, previews[0]).kind == "inspected"
        assert not approve(a, row, 1, preview=previews[1]).ok
        assert approve(b, row, 2, preview=previews[2]).ok
        assert operations.recover("north", b, row.pk, 2, previews[2]).kind == "released"
        assert documents.read_bytes("north", f"quote-{row.pk}", 1) == b"rotor quote"
        for stream in (f"repair:{job.pk}", f"purchase:{row.pk}"):
            assert len(DjangoStore().read("north", stream)) == 1
        print(
            "Migrated legacy row, recovered inspection, resumed purchase, verified two terminal events"
        )
    connection.close()


if __name__ == "__main__":
    if len(sys.argv) == 1:
        with TemporaryDirectory() as root:
            for step in ("begin", "resume"):
                subprocess.run([sys.executable, __file__, root, step], check=True)
    else:
        phase(Path(sys.argv[1]), sys.argv[2] == "begin")
