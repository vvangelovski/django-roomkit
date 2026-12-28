"""What the probes share: steps with a limit, and a file that says how far each one got.

A probe installs code that nobody here has read, so it gets no tokens or passwords, except that of the test database.
"""

import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

COLLECTING = Path(__file__).resolve().parent / "collecting"
COLLECTING_WARNINGS = COLLECTING.with_name("collecting_warnings")
PRIVATE = re.compile(r"TOKEN|SECRET|PASSWORD|CREDENTIAL|_KEY|_PAT$|^AWS_|^GH_|^GITHUB_|^ACTIONS_|^GIT_", re.IGNORECASE)
SHA, VERSION = re.compile(r"[0-9a-f]{40}"), re.compile(r"\d[0-9a-z.]*")
SHOW = """
import importlib, json, sys
from importlib.metadata import PackageNotFoundError, distribution
found = {"python": sys.version.split()[0]}
for name, module in (item.split("=") for item in sys.argv[1:]):
    package = distribution(name)
    source = json.loads(package.read_text("direct_url.json") or "{}")
    found[name] = {
        "version": package.version, "file": importlib.import_module(module).__file__,
        "source": source.get("url", "package index"), "commit": source.get("vcs_info", {}).get("commit_id"),
    }
import django
found["Django"]["VERSION"] = list(django.VERSION)
print(json.dumps(found, indent=2))
"""

IMPORTED = ("Django=django", "wagtail=wagtail", "django-backroom=backroom", "frontroom=frontroom")

DATABASE = """
import os, sqlite3
if os.environ.get("MAKERROOM_DATABASE") == "postgres":
    import psycopg
    with psycopg.connect(dbname="postgres", connect_timeout=10) as connection:
        print("Tests use PostgreSQL", connection.execute("SHOW server_version").fetchone()[0])
else:
    print("Tests use SQLite", sqlite3.sqlite_version)
"""


def requirement(name, wanted, repository=None):
    """What pip is asked for: a commit of a repository, a version, or whatever fits the rest."""
    if wanted == "any":
        return name
    if SHA.fullmatch(wanted):
        if repository is None:
            raise ValueError(f"{name} can't be installed from a commit here")
        return f"{name} @ git+https://github.com/{repository}@{wanted}"
    if VERSION.fullmatch(wanted):
        return f"{name}=={wanted}"
    raise ValueError(f"{name}: a full SHA, a version or 'any', because a branch moves")


def pins(path):
    """The lines of a requirements file by package, and those of the files that it names."""
    found = {}
    for line in path.read_text().splitlines():
        if line.startswith("-r "):
            found |= pins(path.parent / line.removeprefix("-r ").strip())
        elif line and not line.startswith("#"):
            found[re.match(r"[\w.-]+", line)[0]] = line
    return found


def add_options(parser, django, wagtail):
    parser.add_argument("--frontroom", required=True, help="a full commit SHA, a version on PyPI, or any")
    parser.add_argument("--backroom", required=True, help="the same")
    parser.add_argument("--django", default=django)
    parser.add_argument("--wagtail", default=wagtail)
    add_common(parser)


def add_common(parser):
    parser.add_argument("--details", action="store_true",
                        help="also show why pip refuses, and write down Django's deprecation warnings during the tests")
    parser.add_argument("--json", type=Path, metavar="FILE", help="write how far each step got")
    parser.add_argument("--timeout", type=float, default=600, metavar="SECONDS", help="for each step")


def requirements(options):
    return {
        "Django": requirement("Django", options.django, "django/django"), "wagtail": requirement("wagtail", options.wagtail),
        "django-backroom": requirement("django-backroom", options.backroom, "vvangelovski/django-backroom"),
        "frontroom": requirement("frontroom", options.frontroom, "vvangelovski/frontroom"),
    }


class Stages:
    def __init__(self, probe, options, cwd, database):
        self.options, self.cwd = options, cwd
        self.result = {"probe": probe, "complete": False, "installed": None, "stages": []}
        # A probe that brings its own database mustn't find yours: a new Frontroom site uses PGDATABASE if it's there.
        ours = re.compile(r"^(PG[A-Z]+|MAKERROOM_DATABASE)$")
        self.environment = {name: value for name, value in os.environ.items()
                            if (database if ours.match(name) else not PRIVATE.search(name))}

    def save(self):
        if self.options.json:
            self.options.json.write_text(json.dumps(self.result, indent=2) + "\n")

    def tests(self, name, python, *arguments, cwd):
        """Runs a project's tests, and keeps how each of them ended as well as the output."""
        with tempfile.TemporaryDirectory(prefix="roomkit-tests-") as folder:
            file, warnings = Path(folder) / "tests.json", None
            environment = {"PYTHONPATH": str(COLLECTING), "ROOMKIT_TESTS_FILE": str(file)}
            if self.options.details:
                warnings = Path(folder) / "warnings"
                warnings.mkdir()
                environment |= {
                    "PYTHONPATH": f"{COLLECTING}{os.pathsep}{COLLECTING_WARNINGS}", "ROOMKIT_WARNINGS_FOLDER": str(warnings),
                    "ROOMKIT_WARNINGS_PROJECT": str(self.cwd.resolve()),
                    "PYTHONWARNINGS": "always::DeprecationWarning,always::PendingDeprecationWarning"}
            return self.step(name, "tests", python, "manage.py", "test", *arguments, "-v", "2", "--testrunner", "roomkit_tests.Runner",
                             cwd=cwd, env=environment, collected=file, warnings=warnings)

    def step(self, name, kind, *command, cwd=None, env=None, collected=None, warnings=None):
        """Runs a command, shows its output and keeps the end of it. Any failure ends the probe."""
        print(f"== {name}", flush=True)
        started, status = time.monotonic(), "ok"
        process = subprocess.Popen(
            [str(part) for part in command], cwd=cwd or self.cwd, env={**self.environment, **(env or {})}, text=True, errors="replace",
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)
        try:
            output, _ = process.communicate(timeout=self.options.timeout)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            output, _ = process.communicate()
            status = "timed_out"
        if status == "ok" and process.returncode:
            status = "failed"
        print(output, end="", flush=True)
        self.result["stages"].append({
            "name": name, "kind": kind, "status": status, "exit": process.returncode,
            "seconds": round(time.monotonic() - started, 1), "output": output[-500_000:],
        })
        if collected:
            self.result["stages"][-1]["collected"] = json.loads(collected.read_text(encoding="utf-8")) if collected.exists() else None
        if warnings and (files := list(warnings.glob("*.json"))):
            self.result["stages"][-1]["warnings"] = [item for file in files for item in json.loads(file.read_text(encoding="utf-8"))]
        self.save()
        if status != "ok":
            sys.exit(f"Failed at: {name}" if status == "failed" else f"Stopped at the time limit: {name}")
        return output

    def install(self, python, *wanted):
        # Quiet, pip says that there's a conflict, and not whose limit it is.
        self.step("install", "install", python, "-m", "pip", "install", "--disable-pip-version-check",
                  *(["--progress-bar", "off"] if self.options.details else ["--quiet"]), *wanted)

    def installed(self, python, packages=IMPORTED):
        # Without warnings, because they'd be in front of the answer. Django 6.2 warns about reading its VERSION as a tuple.
        self.result["installed"] = json.loads(self.step("what is imported", "setup", python, "-W", "ignore", "-c", SHOW, *packages))
        self.save()
        self.step("resolved packages", "setup", python, "-m", "pip", "freeze")

    def differs(self, name, problem):
        """Two runs that went well and didn't do the same."""
        self.result["stages"].append({"name": name, "kind": "comparison", "status": "failed", "exit": 1, "seconds": 0, "output": problem})
        self.save()
        sys.exit(problem)

    def database(self, python):
        self.step("database", "setup", python, "-c", DATABASE)

    def finish(self):
        self.result["complete"] = True
        self.save()
        print("Works.")
