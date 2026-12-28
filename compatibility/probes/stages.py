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
PRIVATE = re.compile(r"TOKEN|SECRET|PASSWORD|CREDENTIAL|_KEY|_PAT$|^AWS_|^GH_|^GITHUB_|^ACTIONS_|^GIT_", re.IGNORECASE)
SHA, VERSION = re.compile(r"[0-9a-f]{40}"), re.compile(r"\d[0-9a-z.]*")
SHOW = """
import importlib, json, sys
from importlib.metadata import PackageNotFoundError, distribution
found = {"python": sys.version.split()[0]}
for name, module in (("Django", "django"), ("wagtail", "wagtail"), ("django-backroom", "backroom"), ("frontroom", "frontroom")):
    package = distribution(name)
    source = json.loads(package.read_text("direct_url.json") or "{}")
    found[name] = {
        "version": package.version, "file": importlib.import_module(module).__file__,
        "source": source.get("url", "package index"), "commit": source.get("vcs_info", {}).get("commit_id"),
    }
print(json.dumps(found, indent=2))
"""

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


def add_options(parser, django, wagtail):
    parser.add_argument("--frontroom", required=True, help="a full commit SHA, a version on PyPI, or any")
    parser.add_argument("--backroom", required=True, help="the same")
    parser.add_argument("--django", default=django)
    parser.add_argument("--wagtail", default=wagtail)
    parser.add_argument("--json", type=Path, metavar="FILE", help="write how far each step got")
    parser.add_argument("--timeout", type=float, default=600, metavar="SECONDS", help="for each step")


def requirements(options):
    return {
        "Django": requirement("Django", options.django), "wagtail": requirement("wagtail", options.wagtail),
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
            file = Path(folder) / "tests.json"
            return self.step(name, "tests", python, "manage.py", "test", *arguments, "-v", "2", "--testrunner", "roomkit_tests.Runner",
                             cwd=cwd, env={"PYTHONPATH": str(COLLECTING), "ROOMKIT_TESTS_FILE": str(file)}, collected=file)

    def step(self, name, kind, *command, cwd=None, env=None, collected=None):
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
        self.save()
        if status != "ok":
            sys.exit(f"Failed at: {name}" if status == "failed" else f"Stopped at the time limit: {name}")
        return output

    def installed(self, python):
        self.result["installed"] = json.loads(self.step("what is imported", "setup", python, "-c", SHOW))
        self.save()

    def database(self, python):
        self.step("database", "setup", python, "-c", DATABASE)

    def finish(self):
        self.result["complete"] = True
        self.save()
        print("Works.")
