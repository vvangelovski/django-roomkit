"""Create and reopen a disposable comparison in successive interpreters."""

import json
import os
import subprocess
import sys
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory


def phase(root: Path, write: bool) -> None:
    os.environ["DJANGO_SETTINGS_MODULE"] = "quality_lab.settings"
    import django
    from django.conf import settings
    from django.db import connection

    settings.DATABASES["default"]["NAME"] = root / "history.sqlite3"
    settings.STORAGES["default"] = {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
        "OPTIONS": {"location": str(root / "specs")},
    }
    django.setup()
    from .models import Lot
    from .oracle import audit
    from .scenario import demonstrate
    from .service import adapter

    if write:
        from django.core.management import call_command

        call_command("migrate", run_syncdb=True, verbosity=0, interactive=False)
        demonstrate()
        assert Lot.objects.update(state="damaged") == 2
    else:
        assert Lot.objects.filter(state="damaged").count() == 2
        expected = json.loads(Path(__file__).with_name("expected.json").read_text())
        for mode in ("plain", "rooms"):
            api = adapter(mode)
            events = api.history("north", "PIN-7")
            assert events == expected
            spec = api.read("north", events[0]["spec"])
            states = audit(events, spec)
            assert states[-1] == "released"
            digest = sha256(
                json.dumps(events, sort_keys=True, separators=(",", ":")).encode()
            ).hexdigest()
            print(mode, "reconstructed", states[-1], digest)
    connection.close()


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run with assertions enabled")
    if len(sys.argv) == 1:
        with TemporaryDirectory() as folder:
            for step in ("write", "read"):
                subprocess.run(
                    [sys.executable, "-m", "quality_lab.replay", folder, step],
                    check=True,
                )
    else:
        phase(Path(sys.argv[1]), sys.argv[2] == "write")
