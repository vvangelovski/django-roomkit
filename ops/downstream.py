"""Tries Frontroom and Backroom together in an application, and says what a failure does and doesn't show.

    python3 -m ops.downstream --channel pinned --out build/downstream
    python3 -m ops.downstream --try frontroom=SHA --out build/downstream
    python3 -m ops.downstream --probes RESULTS --out build/downstream      # without a network, from stored results

Advisory: it reads and reports. Exit status: 0 if nothing is known to be broken, also if a channel isn't available;
1 if a combination doesn't work or couldn't be judged; 2 if the input is invalid.
"""

from __future__ import annotations

import argparse
import datetime
import http.client
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path

from ops.classify import SHA
from ops.evidence import EvidenceError, load_evidence
from ops.report import safe

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_VERSION = 1
CHANNELS = ("pinned", "released", "development")
PACKAGES = {"frontroom": "vvangelovski/frontroom", "backroom": "vvangelovski/django-backroom"}
ON_INDEX = {"frontroom": "frontroom", "backroom": "django-backroom", "django": "Django", "wagtail": "wagtail"}

# Each probe is evidence of its own kind. One doesn't stand in for the other.
PROBES = {
    "frontroom_backroom": {
        "shows": "Publish, view, submit and read by staff, on a new site. Django's test client, SQLite",
        "tests": ["test_both_directions"],
    },
    "makerroom": {
        "shows": "Both pages of Makerroom, with a race for one slot on PostgreSQL. Django's test client, no browser",
        "needs": "MAKERROOM_DATABASE=postgres PGHOST=localhost PGUSER=postgres ",
        "tests": ["test_mr_02_backroom_and_the_website_race_for_one_slot", "test_mr_02_a_member_loses_to_staff_and_is_told"],
    },
}

WORKS, RESOLUTION, PACKAGING, SETUP = "works", "resolution failed", "packaging failed", "setup failed"
BEHAVIOR, TIMED_OUT, UNAVAILABLE, NO_EVIDENCE = "behavior differs", "timed out", "unavailable", "no evidence"
BROKEN = {RESOLUTION, PACKAGING, SETUP, BEHAVIOR}

# The first that fits. Network troubles make pip say "no matching distribution" too, so they come first.
INSTALL_ERRORS = (
    (UNAVAILABLE, r"Temporary failure in name resolution|Could not resolve host|NewConnectionError|ProxyError|ConnectTimeout"
                  r"|Read timed out|unable to access|Connection (?:refused|reset)|HTTP error 5\d\d|SSLError"),
    (UNAVAILABLE, r"not our ref|reference is not a tree|did not match any file|couldn't find remote ref|Repository not found"),
    (RESOLUTION, r"ResolutionImpossible|conflicting dependencies|No matching distribution found|requires a different Python"),
    (PACKAGING, r"metadata-generation-failed|Failed (?:to build|building)|does not appear to be a Python project"
                r"|subprocess-exited-with-error|inconsistent (?:name|version)"),
)


class DownstreamError(ValueError):
    """The input can't be used as it is."""


class NotAvailable(Exception):
    """There's nothing to try, which says nothing about whether it would work."""


# What a probe's result means.


def classify(probe: str, result: dict | None, wanted: dict[str, str]) -> dict:
    """The outcome of one probe, why, and which tests failed."""
    if not result or not result.get("stages"):
        return _outcome(NO_EVIDENCE, "The probe left no result.")
    last = result["stages"][-1]
    output = last["output"]
    if last["status"] == "timed_out":
        return _outcome(TIMED_OUT, f"It was stopped at the time limit, during: {last['name']}.")
    if last["status"] == "failed":
        if last["kind"] == "install":
            for outcome, pattern in INSTALL_ERRORS:
                if found := re.search(rf"^.*(?:{pattern}).*$", output, re.MULTILINE):
                    return _outcome(outcome, found[0].strip()[:300])
            return _outcome(NO_EVIDENCE, "The installation failed for a reason that isn't known here. Read its output.")
        if last["kind"] == "tests" and (ran := re.search(r"^Ran (\d+) tests?", output, re.MULTILINE)):
            failed = sorted(set(re.findall(r"^(?:FAIL|ERROR): (test_\w+) \(", output, re.MULTILINE)))
            if failed:
                return _outcome(BEHAVIOR, f"{len(failed)} of {ran[1]} tests failed.", failed)
        return _outcome(SETUP, f"It didn't get past: {last['name']}. {_last_error(output)}".strip())
    if not result.get("complete") or last["kind"] != "tests":
        return _outcome(NO_EVIDENCE, f"The probe ended after: {last['name']}, before any test.")
    if other := _other_source(result.get("installed") or {}, wanted):
        return _outcome(NO_EVIDENCE, other)
    # The whole run passed, so a test that began and wasn't skipped is one that passed. What it logs can hide its "ok".
    missing = [name for name in PROBES[probe]["tests"]
               if not re.search(rf"^{name} \(", output, re.MULTILINE)
               or re.search(rf"^{name} \([^\n]*\)(?:\n[^\n]*)? \.\.\. skipped", output, re.MULTILINE)]
    if missing:
        return _outcome(NO_EVIDENCE, f"Nothing failed, but this didn't run: {', '.join(missing)}.")
    return _outcome(WORKS, re.search(r"^Ran .*$", output, re.MULTILINE)[0] + ".")


def _outcome(outcome: str, reason: str, failed: list[str] | None = None) -> dict:
    return {"outcome": outcome, "reason": reason, "failed_tests": failed or []}


def _last_error(output: str) -> str:
    found = re.findall(r"^(?:[\w.]*(?:Error|Exception)\b.*)$", output, re.MULTILINE)
    return found[-1][:300] if found else ""


def _other_source(installed: dict, wanted: dict[str, str]) -> str | None:
    """Whether something else was installed than what was asked for."""
    for name, value in wanted.items():
        package = installed.get(ON_INDEX[name]) or {}
        if value == "any":
            continue
        if package.get("commit" if SHA.fullmatch(value) else "version") != value:
            return f"{name} {value} was asked for, and {package.get('commit') or package.get('version')} was installed."
    return None


# What to try.


def known_good(rows: list[dict]) -> dict:
    """The newest row of the table in which both packages went through an application and it worked."""
    slugs = set(PACKAGES.values())
    fitting = [row for row in rows if row["status"] == "integration-verified" and set(row["revisions"]) == slugs]
    if not fitting:
        raise DownstreamError("the compatibility table has no row with only Frontroom and Backroom that works")
    row = max(enumerate(fitting), key=lambda item: (item[1]["date"], item[0]))[1]
    version = re.match(r"\d[0-9a-z.]*", row["packages"].get("django-backroom", ""))
    if not version or "wagtail" not in row["packages"]:
        raise DownstreamError(f"{row['id']} doesn't say which Backroom and Wagtail it had")
    return {"row": row["id"], "date": row["date"], "packages": {
        "frontroom": row["revisions"][PACKAGES["frontroom"]], "backroom": version[0],
        "django": row["django"], "wagtail": row["packages"]["wagtail"],
    }}


def latest_release(name: str) -> str:
    request = urllib.request.Request(f"https://pypi.org/pypi/{name}/json", headers={"User-Agent": "roomkit-downstream"})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            version = json.loads(response.read(20_000_000))["info"]["version"]
    except urllib.error.HTTPError as error:
        error.close()
        if error.code == 404:
            raise NotAvailable(f"{name} isn't published on PyPI, and its main branch isn't a release") from None
        raise NotAvailable(f"PyPI answered {error.code} for {name}") from None
    except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError):
        raise NotAvailable(f"PyPI couldn't be read for {name}") from None
    if not re.fullmatch(r"\d[0-9a-z.]*", str(version)):
        raise NotAvailable(f"PyPI gave no usable version for {name}")
    return version


def head_of(slug: str) -> str:
    try:
        result = subprocess.run(["git", "ls-remote", f"https://github.com/{slug}", "HEAD"], capture_output=True, text=True,
                                timeout=60, check=False, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    except (OSError, subprocess.TimeoutExpired):
        raise NotAvailable(f"the head of {slug} couldn't be read") from None
    sha = result.stdout.partition("\t")[0]
    if result.returncode or not SHA.fullmatch(sha):
        raise NotAvailable(f"the head of {slug} couldn't be read")
    return sha


def resolve(channel: str, good: dict, release: Callable = latest_release, head: Callable = head_of) -> dict[str, str]:
    """Exact versions for a channel, before anything is installed."""
    if channel == "pinned":
        return dict(good["packages"])
    if channel == "released":
        # What fits this Frontroom is for its own metadata and pip to say.
        found = {"frontroom": release(ON_INDEX["frontroom"])}
        release(ON_INDEX["backroom"])
        return {**found, "backroom": "any", "django": "any", "wagtail": "any"}
    return {**good["packages"], **{name: head(slug) for name, slug in PACKAGES.items()}}


# Running and comparing.


def command(probe: str, packages: dict[str, str]) -> list[str]:
    parts = ["python3.12", f"compatibility/probes/{probe}/run.py"]
    for name, value in packages.items():
        parts += [f"--{name}", value]
    return [*parts, "--loose"] if probe == "makerroom" and packages["backroom"] == "any" else parts


class Runner:
    """Runs a probe once for each combination, however often it's asked for."""

    def __init__(self, timeout: float, python: str = sys.executable) -> None:
        self.timeout, self.python, self.done = timeout, python, {}

    def __call__(self, probe: str, packages: dict[str, str]) -> dict | None:
        key = (probe, *sorted(packages.items()))
        if key not in self.done:
            print(f"Trying {probe} with {', '.join(f'{n} {v[:12]}' for n, v in packages.items())}", flush=True)
            with tempfile.TemporaryDirectory(prefix="roomkit-downstream-") as folder:
                target = Path(folder) / "result.json"
                parts = [self.python, *command(probe, packages)[1:], "--json", str(target), "--timeout", str(self.timeout)]
                subprocess.run(parts, cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
                self.done[key] = json.loads(target.read_text()) if target.exists() else None
        return self.done[key]


class Stored:
    """Results of earlier runs, for tests and for looking at a report again."""

    def __init__(self, folder: Path) -> None:
        try:
            self.items = json.loads((folder / "probes.json").read_text(encoding="utf-8"))
            self.channels = json.loads((folder / "channels.json").read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise DownstreamError(f"{folder} can't be read: {error}") from error

    def __call__(self, probe: str, packages: dict[str, str]) -> dict | None:
        return next((item["result"] for item in self.items if item["probe"] == probe and item["packages"] == packages), None)

    def head(self, slug: str) -> str:
        return self._answer(slug)

    def release(self, name: str) -> str:
        return self._answer(name)

    def _answer(self, name: str) -> str:
        found = self.channels.get(name, {"error": f"{name} couldn't be read"})
        if "error" in found:
            raise NotAvailable(found["error"])
        return found["value"]


def attempt(run: Callable, probe: str, packages: dict[str, str]) -> dict:
    result = run(probe, packages)
    installed = {name: {key: value for key, value in item.items() if key != "file"} if isinstance(item, dict) else item
                 for name, item in ((result or {}).get("installed") or {}).items()}
    imported = {name: re.sub(r"^.*?/(?=env/)", "", item["file"]) for name, item in ((result or {}).get("installed") or {}).items()
                if isinstance(item, dict)}
    return {
        "probe": probe, "shows": PROBES[probe]["shows"], "packages": packages, **classify(probe, result, packages),
        "installed": installed, "imported_from": imported, "database": _database(result),
        "stages": [{key: stage[key] for key in ("name", "status", "seconds")} for stage in (result or {}).get("stages", [])],
        "command": PROBES[probe].get("needs", "") + " ".join(command(probe, packages)),
    }


def _database(result: dict | None) -> str | None:
    output = "\n".join(stage["output"] for stage in (result or {}).get("stages", []) if stage["name"] == "database")
    found = re.search(r"^Tests use (.+)$", output, re.MULTILINE)
    return found[1] if found else None


def examine(channel: str, good: dict, run: Callable, resolver: Callable) -> dict:
    finding = {"channel": channel, "last_known_good": good, "packages": None, "probes": [], "comparison": [], "changes": []}
    try:
        packages = resolver()
    except NotAvailable as error:
        return {**finding, "status": "unavailable", "statement": f"Not tried: {error}. This is no regression."}
    finding["packages"] = packages
    finding["probes"] = [attempt(run, probe, packages) for probe in PROBES]
    broken = [item for item in finding["probes"] if item["outcome"] in BROKEN]
    if not broken:
        unsure = [item for item in finding["probes"] if item["outcome"] != WORKS]
        if not unsure:
            return {**finding, "status": "works", "statement": "Everything that the probes look at works."}
        status = "unavailable" if all(item["outcome"] == UNAVAILABLE for item in unsure) else "unknown"
        return {**finding, "status": status, "statement": "This shows no regression, and it doesn't show that all of it works. "
                + " ".join(f"{item['probe']}: {item['outcome']}." for item in unsure)}

    first = broken[0]
    different = [name for name in packages if packages[name] != good["packages"][name]]
    if not different:
        return {**finding, "status": "unknown", "statement":
                f"The known good versions of {good['row']} don't work here ({first['probe']}: {first['outcome']}). Look at the "
                "environment, the probe and the packages that aren't pinned before you suspect a project."}
    baseline = attempt(run, first["probe"], good["packages"])
    finding["comparison"].append(baseline)
    if baseline["outcome"] != WORKS:
        return {**finding, "status": "unknown", "statement":
                f"{first['probe']}: {first['outcome']}. The known good versions didn't work either in this run "
                f"({baseline['outcome']}), so this doesn't show a regression."}
    # One change at a time from what works. The other packages stay as they were.
    for name in different:
        one = {**good["packages"], name: packages[name]}
        result = first if one == packages else attempt(run, first["probe"], one)
        if result is not first:
            finding["comparison"].append(result)
        finding["changes"].append({"package": name, "from": good["packages"][name], "to": packages[name],
                                   "outcome": result["outcome"]})
    alone = [item for item in finding["changes"] if item["outcome"] in BROKEN]
    if len(alone) == 1:
        change = alone[0]
        text = (f"Changing only {change['package']} from {change['from'][:12]} to {change['to'][:12]} is enough: {change['outcome']}. "
                f"Going back to {change['from'][:12]} works. That's where to look first. It doesn't say which side has to change.")
    elif alone:
        text = f"{len(alone)} changes fail each on its own: {', '.join(item['package'] for item in alone)}."
    elif all(item["outcome"] == WORKS for item in finding["changes"]):
        text = "No change fails alone, so it's the combination."
    else:
        text = "The changes couldn't all be tried alone, so it isn't known which one it is."
    return {**finding, "status": "incompatible", "statement": f"{first['probe']}: {first['outcome']}. {text}"}


def build(channels: list[str], rows: list[dict], run: Callable, observed_at: str, *, release: Callable = latest_release,
          head: Callable = head_of, custom: dict[str, str] | None = None) -> dict:
    good = known_good(rows)
    findings = [examine(name, good, run, lambda name=name: resolve(name, good, release, head)) for name in channels]
    if custom:
        findings.append(examine("chosen", good, run, lambda: {**good["packages"], **custom}))
    return {"schema_version": SCHEMA_VERSION, "observed_at": observed_at, "advisory": True, "findings": findings}


# Showing it.


def to_markdown(report: dict) -> str:
    lines = ["# Do they still work together?", "",
             f"Observed at {report['observed_at']} (UTC). Advisory: nothing here blocks or changes anything.", "",
             "| Channel | Result | |", "|---|---|---|"]
    lines += [f"| {item['channel']} | {item['status']} | {safe(item['statement'])} |" for item in report["findings"]]
    for item in report["findings"]:
        good = item["last_known_good"]
        lines += ["", f"## {item['channel'].capitalize()}", "", f"**{item['status']}**. {safe(item['statement'])}", "",
                  f"Last known good: row {good['row']} of {good['date']}, with {_named(good['packages'])}."]
        if item["changes"]:
            lines += ["", "| Only this changed | From | To | Result |", "|---|---|---|---|"]
            lines += [f"| {c['package']} | {safe(c['from'])} | {safe(c['to'])} | {c['outcome']} |" for c in item["changes"]]
        for title, attempts in (("Tried", item["probes"]), ("For comparison", item["comparison"])):
            for tried in attempts:
                lines += ["", f"### {title}: {tried['probe']}, {tried['outcome']}", "", safe(tried["reason"]), "",
                          f"{tried['shows']}."]
                if tried["failed_tests"]:
                    lines += ["", "Failed:", "", *(f"- {safe(name)}" for name in tried["failed_tests"])]
                if tried["installed"]:
                    lines += ["", "Installed: " + ", ".join([*_installed(tried["installed"]), safe(tried["database"] or "unknown database")]) + "."]
                lines += ["", "```sh", tried["command"], "```"]
    return "\n".join(lines) + "\n"


def _named(packages: dict[str, str]) -> str:
    return ", ".join(f"{name} {safe(value)}" for name, value in packages.items())


def _installed(installed: dict) -> list[str]:
    return [f"{name} {safe(item['version'])}" + (f" at {item['commit']}" if item["commit"] else f" from the {item['source']}")
            if isinstance(item, dict) else f"{name} {safe(item)}" for name, item in installed.items()]


def load_findings(path: Path) -> dict:
    """For the health report."""
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
        if report["schema_version"] != SCHEMA_VERSION:
            raise DownstreamError(f"{path} has schema {report['schema_version']}, and this reads {SCHEMA_VERSION}")
        return {"observed_at": str(report["observed_at"]), "findings": [
            {"channel": str(item["channel"]), "status": str(item["status"]), "statement": str(item["statement"]),
             "changed": [str(change["package"]) for change in item["changes"] if change["outcome"] in BROKEN]}
            for item in report["findings"]]}
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise DownstreamError(f"{path} can't be used: {error}") from error


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python3 -m ops.downstream", description=__doc__.partition("\n")[0])
    parser.add_argument("--channel", action="append", choices=CHANNELS, default=[], help="can be given more than once")
    parser.add_argument("--try", dest="custom", action="append", default=[], metavar="PACKAGE=VERSION",
                        help="change this in the known good combination: frontroom, backroom, django or wagtail")
    parser.add_argument("--probes", type=Path, metavar="FOLDER", help="use stored results; needs no network")
    parser.add_argument("--timeout", type=float, default=600, metavar="SECONDS", help="for each step of a probe")
    parser.add_argument("--out", type=Path, required=True, metavar="FOLDER", help="where downstream.json and downstream.md go")
    options = parser.parse_args(argv)
    try:
        custom = {}
        for item in options.custom:
            name, _, value = item.partition("=")
            if name not in ON_INDEX or not re.fullmatch(r"[0-9a-f]{40}|\d[0-9a-z.]*", value):
                raise DownstreamError(f"{item!r} isn't one of {', '.join(ON_INDEX)} with a version or a full SHA")
            custom[name] = value
        rows = load_evidence((options.probes or ROOT / "compatibility") / "evidence.toml")
        now = datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        channels = options.channel or ([] if custom else list(CHANNELS))
        if options.probes:
            stored = Stored(options.probes)
            report = build(channels, rows, stored, stored.channels["observed_at"], release=stored.release, head=stored.head,
                           custom=custom)
        else:
            if sys.version_info[:2] != (3, 12):
                raise DownstreamError("the probes were written for Python 3.12: python3.12 -m ops.downstream …")
            report = build(channels, rows, Runner(options.timeout), now, custom=custom)
        options.out.mkdir(parents=True, exist_ok=True)
        (options.out / "downstream.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
        (options.out / "downstream.md").write_text(to_markdown(report), encoding="utf-8", newline="\n")
    except (DownstreamError, EvidenceError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    for item in report["findings"]:
        print(f"{item['channel']}: {item['status']}. {item['statement']}")
    print(f"Wrote {options.out / 'downstream.md'}")
    return int(any(item["status"] in ("incompatible", "unknown") for item in report["findings"]))


if __name__ == "__main__":
    sys.exit(main())
