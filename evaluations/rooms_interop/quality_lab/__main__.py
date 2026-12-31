import os
import sys

from demo import setup

if not __debug__:
    raise SystemExit("Run with assertions enabled")
os.environ["DJANGO_SETTINGS_MODULE"] = "quality_lab.settings"

setup()
if sys.argv[1:] in (["test"], ["witness"]):
    import pytest

    raise SystemExit(
        pytest.main(
            [
                "-q",
                *(
                    ["--runxfail", "-k", "host_reload or plain_changed_type"]
                    if sys.argv[1] == "witness"
                    else ["-rx"]
                ),
                "--tb=short",
                "-p",
                "no:cacheprovider",
                "--confcutdir=quality_lab",
                "quality_lab/checks.py",
            ]
        )
    )
if len(sys.argv) == 1:
    from .scenario import demonstrate

    demonstrate()
else:
    raise SystemExit("Expected no arguments, test or witness")
