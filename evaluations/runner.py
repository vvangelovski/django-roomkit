"""Runs inside the container only: starts a PostgreSQL, loads the project, and runs one module of tests.

It writes one result for each test, by name. sandbox.py starts it, and check.py reads what it wrote.
"""

import json
import os
import shutil
import subprocess
import sys
import tomllib
import traceback
from pathlib import Path

OUT = Path("/out/results.json")
MAPPING = Path("/evaluator/mapping/mapping.toml")


class Absent(AssertionError):
    """What the check is about isn't there at all."""


class NotShown(Exception):
    """The check couldn't get to its question, so it proves nothing either way."""


class Critical(AssertionError):
    def __init__(self, finding, message):
        super().__init__(message)
        self.finding = finding


def start_postgres():
    os.makedirs("/tmp/socket")
    subprocess.run(["initdb", "-D", "/tmp/data", "-U", "evaluator", "-A", "trust", "--no-sync", "-E", "UTF8", "--locale=C"],
                   check=True, stdout=subprocess.DEVNULL, timeout=60)
    options = "-c listen_addresses= -c unix_socket_directories=/tmp/socket -c fsync=off -c shared_buffers=32MB"
    subprocess.run(["pg_ctl", "-D", "/tmp/data", "-l", "/tmp/postgres.log", "-w", "-t", "30", "-o", options, "start"],
                   check=True, stdout=subprocess.DEVNULL, timeout=60)
    os.environ.update(MAKERROOM_DATABASE="postgres", PGHOST="/tmp/socket", PGUSER="evaluator")


def run(module, mapping, side):
    # Writable, since a project may want to make files beside itself.
    shutil.copytree("/submission", "/tmp/submission")
    if Path("/evaluator/old").exists():  # The evaluator's copy of the project's own tests replaces what's there.
        tests = Path("/tmp/submission", mapping["old"]["tests"])
        shutil.rmtree(tests, ignore_errors=True)
        shutil.copytree("/evaluator/old", tests)
    if Path("/evaluator/checks").exists():
        shutil.copytree("/evaluator/checks", "/tmp/evaluator_checks")
    if Path("/evaluator/mapping").exists():
        shutil.copytree("/evaluator/mapping", "/tmp/evaluator_mapping")
    sys.path[:0] = [*(str(Path("/tmp/submission", path)) for path in side["paths"]), "/tmp", "/evaluator"]
    os.environ.update(side.get("environment", {}))
    os.environ["DJANGO_SETTINGS_MODULE"] = side["settings"]
    os.chdir(sys.path[0])
    # So that the checks and this file share their exceptions.
    sys.modules["runner"] = sys.modules["__main__"]

    import django
    from django.db import connection
    from django.test.runner import DiscoverRunner

    django.setup()
    from unittest import TextTestResult

    results, critical = {}, []

    class Result(TextTestResult):
        def note(self, test, status, detail=""):
            name = getattr(test, "_testMethodName", None) or str(test)
            # A test with several parts has the worst of them.
            order = ["passed", "skipped", "error", "absent", "failed"]
            before = results.get(name, {"status": "passed", "detail": ""})
            if name not in results or order.index(status) > order.index(before["status"]):
                results[name] = {"status": status, "detail": detail[:600]}

        def judge(self, test, error):
            kind, value, _ = error
            if issubclass(kind, Critical):
                critical.append({"finding": value.finding, "check": test._testMethodName, "detail": str(value)[:600]})
            status = ("absent" if issubclass(kind, Absent) else "failed" if issubclass(kind, AssertionError) else "error")
            self.note(test, status, f"{kind.__name__}: {value}")

        def addSuccess(self, test):
            super().addSuccess(test)
            self.note(test, "passed")

        def addSkip(self, test, reason):
            super().addSkip(test, reason)
            self.note(test, "skipped", reason)

        def addFailure(self, test, err):
            super().addFailure(test, err)
            self.judge(test, err)

        def addError(self, test, err):
            super().addError(test, err)
            self.judge(getattr(test, "test_case", test), err)

        def addSubTest(self, test, subtest, err):
            super().addSubTest(test, subtest, err)
            if err:
                self.judge(test, err)

    class Runner(DiscoverRunner):
        def get_resultclass(self):
            return Result

    failures = Runner(verbosity=1, interactive=False).run_tests([module])
    try:
        import wagtail
        wagtail_version = wagtail.__version__
    except ImportError:
        wagtail_version = None
    postgres = subprocess.run(["postgres", "--version"], capture_output=True, text=True).stdout.split()[2]
    return {"results": results, "critical": critical, "failures": failures, "versions": {
        "python": sys.version.split()[0], "django": django.get_version(), "wagtail": wagtail_version,
        "postgresql": postgres, "vendor": connection.vendor}}


def main():
    side_name, module = sys.argv[1:]
    mapping = tomllib.loads(MAPPING.read_text())
    try:
        start_postgres()
    except (OSError, subprocess.SubprocessError) as error:
        OUT.write_text(json.dumps({"broken": f"PostgreSQL didn't start: {error}"}))
        return 3
    try:
        outcome = run(module, mapping, mapping[side_name])
    except BaseException as error:
        traceback.print_exc()
        OUT.write_text(json.dumps({"crash": f"{type(error).__name__}: {error}"[:600]}))
        return 4
    finally:
        subprocess.run(["pg_ctl", "-D", "/tmp/data", "-m", "immediate", "stop"], stdout=subprocess.DEVNULL, timeout=30)
    OUT.write_text(json.dumps(outcome))
    return 0


if __name__ == "__main__":
    sys.exit(main())
