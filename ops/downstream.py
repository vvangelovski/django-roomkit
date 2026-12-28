"""Tries Frontroom and Backroom together in an application, and says what a failure does and doesn't show.

    python3 -m ops.downstream --channel pinned --out build/downstream
    python3 -m ops.downstream --try frontroom=SHA --out build/downstream
    python3 -m ops.downstream --probes RESULTS --out build/downstream      # without a network, from stored results

Advisory: it reads and reports. Exit status: 0 if nothing is known to be broken, also if a channel isn't available;
1 if a combination doesn't work or couldn't be judged; 2 if the input is invalid, and then there's no report.
"""

from __future__ import annotations

import argparse
import datetime
import functools
import hashlib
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
from ops.report import remove, safe, write_files

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_VERSION = 2
FILES = ("downstream.json", "downstream.md")
OUTPUT = "output"  # The folder beside them with what each run printed.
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

# Only ops.preview runs these, and only if it's asked to.
OPTIONAL = {
    "two_ways": {
        "shows": "Makerroom directly and through Engineroom: all its tests both ways, and 30 steps that have to leave the same words and rows. "
                 "PostgreSQL",
        "needs": PROBES["makerroom"]["needs"],
        "tests": ["test_mr_02_backroom_and_the_website_race_for_one_slot", "test_what_happens", "test_who_gets_nowhere"],
    },
    "fieldroom_snapshot": {
        "shows": "Fieldroom's Django package by itself: what it offers, and one person's own records. It only reads. No app, SQLite",
        "takes": ["django"],
        "tests": ["test_the_configuration_names_what_was_declared", "test_a_snapshot_has_only_ones_own_records_and_the_declared_fields",
                  "test_nobody_else_gets_in"],
    },
}

WORKS, RESOLUTION, PACKAGING, SETUP = "works", "resolution failed", "packaging failed", "setup failed"
BEHAVIOR, TIMED_OUT, UNAVAILABLE, NO_EVIDENCE = "behavior differs", "timed out", "unavailable", "no evidence"
INFRASTRUCTURE, OTHER_VERSION = "infrastructure failed", "unexpected version"
FAILED = {"failed", "error", "unexpected success"}  # How a single test can end, if it's no success.
BROKEN = {RESOLUTION, PACKAGING, SETUP, BEHAVIOR}
# What a probe or a channel can come to. The worst one of the probes is that of the channel.
STATUSES = ("incompatible", "inconclusive", "unknown", "unavailable", "works")

# The first that fits. Network troubles make pip say "no matching distribution" too, so they come first.
INSTALL_ERRORS = (
    (INFRASTRUCTURE, r"Temporary failure in name resolution|Could not resolve host|NewConnectionError|ProxyError|ConnectTimeout"
                     r"|Read timed out|unable to access|Connection (?:refused|reset)|HTTP error 5\d\d|SSLError|No space left on device"),
    (UNAVAILABLE, r"not our ref|reference is not a tree|did not match any file|couldn't find remote ref|Repository not found"),
    (RESOLUTION, r"ResolutionImpossible|conflicting dependencies|requires a different [Pp]ython|require a different python version"
                 r"|No matching distribution found"),
    (PACKAGING, r"metadata-generation-failed|Failed (?:to build|building)|does not appear to be a Python project"
                r"|subprocess-exited-with-error|inconsistent (?:name|version)"),
)
NO_DATABASE = r"connection to server (?:at|on) .* failed|No space left on device|database \"test_\w+\" already exists"


class DownstreamError(ValueError):
    """The input can't be used as it is."""


class NotAvailable(Exception):
    """There's nothing to try, which says nothing about whether it would work."""


class Unreachable(NotAvailable):
    """Nobody could say whether there is, because the place to ask didn't answer."""


def described(probe: str) -> dict:
    return PROBES.get(probe) or OPTIONAL[probe]


def takes(probe: str, packages: dict[str, str]) -> dict[str, str]:
    """The packages that a probe installs."""
    names = described(probe).get("takes", packages)
    return {name: value for name, value in packages.items() if name in names}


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
                    if outcome == RESOLUTION and _not_published(output, wanted):
                        outcome = UNAVAILABLE
                    return _outcome(outcome, found[0].strip()[:300])
            return _outcome(NO_EVIDENCE, "The installation failed for a reason that isn't known here. Read its output.")
        # With another version than the one that was asked for, a failure says nothing about that one.
        if result.get("installed") and (other := _other_source(result["installed"], wanted)):
            return _outcome(OTHER_VERSION, other)
        if last["kind"] == "comparison":
            return _outcome(BEHAVIOR, output.strip()[:300])
        if last["kind"] == "tests" and (tests := collected(last)):
            failed = sorted({test["name"] for test in tests if test["status"] in FAILED and test["name"].startswith("test_")})
            if failed:
                return _outcome(BEHAVIOR, f"{len(failed)} of {last['collected']['ran']} tests failed.", failed)
        if found := re.search(rf"^.*(?:{NO_DATABASE}).*$", output, re.MULTILINE):
            return _outcome(INFRASTRUCTURE, found[0].strip()[:300])
        return _outcome(SETUP, f"It didn't get past: {last['name']}. {_last_error(output)}".strip())
    if not result.get("complete") or last["kind"] != "tests":
        return _outcome(NO_EVIDENCE, f"The probe ended after: {last['name']}, before any test.")
    if other := _other_source(result.get("installed") or {}, wanted):
        return _outcome(OTHER_VERSION, other)
    # What the test runner wrote down, and never what the output looks like: other lines can hide a test there, or look like one.
    tests = all_collected(result)
    if tests is None:
        return _outcome(NO_EVIDENCE, "The tests ended well, and left no usable list of what ran.")
    if any(test["status"] in FAILED for test in tests):
        return _outcome(NO_EVIDENCE, "The command ended well, and its list of tests has a failure.")
    if missing := [f"{name} ({ended})" for name, ended in required(probe, tests).items() if ended != "passed"]:
        return _outcome(NO_EVIDENCE, f"Nothing failed, but this didn't pass: {', '.join(missing)}.")
    count = {ended: sum(test["status"] == ended for test in tests) for ended in dict.fromkeys(test["status"] for test in tests)}
    ran = sum(stage["collected"]["ran"] for stage in result["stages"] if stage["kind"] == "tests")
    return _outcome(WORKS, f"Ran {ran} tests: {', '.join(f'{number} {ended}' for ended, number in count.items())}.")


def collected(stage: dict) -> list[dict] | None:
    """How each test ended, as compatibility/probes/collecting wrote it down. None if that isn't there or can't be read."""
    data = stage.get("collected")
    if not isinstance(data, dict) or not isinstance(data.get("ran"), int) or not isinstance(data.get("tests"), list):
        return None
    if not all(isinstance(test, dict) and isinstance(test.get("name"), str) and isinstance(test.get("status"), str) for test in data["tests"]):
        return None
    return data["tests"]


def all_collected(result: dict | None) -> list[dict] | None:
    """The same for every time that the probe ran tests. If one of them left nothing, that isn't made up for by another."""
    lists = [collected(stage) for stage in (result or {}).get("stages", []) if stage["kind"] == "tests"]
    return None if not lists or None in lists else [test for tests in lists for test in tests]


def required(probe: str, tests: list[dict]) -> dict[str, str]:
    """How the tests ended that a probe is about. One that was found twice, or skipped in part, has to have passed each time."""
    ended = {name: sorted({test["status"] for test in tests if test["name"] == name}) for name in described(probe)["tests"]}
    return {name: " and ".join(statuses) or "didn't run" for name, statuses in ended.items()}


def _outcome(outcome: str, reason: str, failed: list[str] | None = None) -> dict:
    return {"outcome": outcome, "reason": reason, "failed_tests": failed or []}


def _not_published(output: str, wanted: dict[str, str]) -> bool:
    """Whether what's missing is what was asked for itself, and not something that it needs."""
    found = re.search(r"No matching distribution found for ([\w.-]+)(?:==(\S+))?\s*$", output, re.MULTILINE)
    if not found or re.search(r"different python", output, re.IGNORECASE):
        return False
    return any(ON_INDEX[name].lower() == found[1].lower() and value == (found[2] or "any") for name, value in wanted.items())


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


def known_good(rows: list[dict], name: str | None = None) -> dict:
    """The newest row of the table in which both packages went through an application and it worked, or the one with that name."""
    slugs = set(PACKAGES.values())
    fitting = [row for row in rows if row["status"] == "integration-verified" and set(row["revisions"]) == slugs
               and name in (None, row["id"])]
    if not fitting:
        raise DownstreamError(f"the compatibility table has no row {f'{name} ' if name else ''}with only Frontroom and Backroom that works")
    row = max(enumerate(fitting), key=lambda item: (item[1]["date"], item[0]))[1]
    found = {}
    for package, slug in PACKAGES.items():
        # What came from the index is a version, because nobody compared it with the commit.
        version = re.match(r"(\d[0-9a-z.]*) from PyPI", row["packages"].get(ON_INDEX[package], ""))
        found[package] = version[1] if version else row["revisions"][slug]
    if "wagtail" not in row["packages"]:
        raise DownstreamError(f"{row['id']} doesn't say which Wagtail it had")
    return {"row": row["id"], "date": row["date"], "packages": {**found, "django": row["django"], "wagtail": row["packages"]["wagtail"]}}


def latest_release(name: str) -> str:
    request = urllib.request.Request(f"https://pypi.org/pypi/{name}/json", headers={"User-Agent": "roomkit-downstream"})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            version = json.loads(response.read(20_000_000))["info"]["version"]
    except urllib.error.HTTPError as error:
        error.close()
        if error.code == 404:
            raise NotAvailable(f"{name} isn't published on PyPI, and its main branch isn't a release") from None
        raise Unreachable(f"PyPI answered {error.code} for {name}") from None
    except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError):
        raise Unreachable(f"PyPI couldn't be read for {name}") from None
    if not re.fullmatch(r"\d[0-9a-z.]*", str(version)):
        raise NotAvailable(f"PyPI gave no usable version for {name}")
    return version


def head_of(slug: str) -> str:
    try:
        result = subprocess.run(["git", "ls-remote", f"https://github.com/{slug}", "HEAD"], capture_output=True, text=True,
                                timeout=60, check=False, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    except (OSError, subprocess.TimeoutExpired):
        raise Unreachable(f"the head of {slug} couldn't be read") from None
    sha = result.stdout.partition("\t")[0]
    if result.returncode or not SHA.fullmatch(sha):
        raise Unreachable(f"the head of {slug} couldn't be read")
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


def own_revision() -> str:
    """The probes are part of what's tested, so a report says which ones they were."""
    answers = [subprocess.run(["git", "-C", str(ROOT), *arguments], capture_output=True, text=True, check=False).stdout.strip()
               for arguments in (["rev-parse", "HEAD"], ["status", "--porcelain"])]
    return f"{answers[0] or 'unknown'}{' with changes' if answers[1] else ''}"


# Running and comparing.


def command(probe: str, packages: dict[str, str], more: list[str] | None = None) -> list[str]:
    parts = ["python3.12", f"compatibility/probes/{probe}/run.py", *(more or [])]
    for name, value in takes(probe, packages).items():
        parts += [f"--{name}", value]
    return [*parts, "--loose"] if probe == "makerroom" and packages["backroom"] == "any" else parts


class Runner:
    """Runs a probe in an environment that's made for it and deleted afterwards."""

    def __init__(self, timeout: float, python: str = sys.executable, output: Path | None = None,
                 more: dict[str, list[str]] | None = None) -> None:
        self.timeout, self.python, self.output, self.more = timeout, python, output, more or {}

    def __call__(self, probe: str, packages: dict[str, str], again: bool = False) -> dict | None:
        print(f"Trying {probe} with {', '.join(f'{n} {v[:12]}' for n, v in packages.items())}{', once more' if again else ''}", flush=True)
        with tempfile.TemporaryDirectory(prefix="roomkit-downstream-") as folder:
            target = Path(folder) / "result.json"
            parts = [self.python, *command(probe, packages, self.more.get(probe))[1:], "--json", str(target), "--timeout", str(self.timeout)]
            subprocess.run(parts, cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
            result = json.loads(target.read_text()) if target.exists() else None
        if self.output:
            write_files(self.output, {f"{run_id(probe, packages, again)}.txt": printed(result)})
        return result


def printed(result: dict | None) -> str:
    stages = (result or {}).get("stages", [])
    return "".join(f"== {stage['name']}: {stage['status']}\n{stage['output'].rstrip()}\n" for stage in stages) or "The probe left no result.\n"


class Stored:
    """Results of earlier runs, for tests and for looking at a report again."""

    def __init__(self, folder: Path) -> None:
        try:
            self.items = json.loads((folder / "probes.json").read_text(encoding="utf-8"))
            self.channels = json.loads((folder / "channels.json").read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise DownstreamError(f"{folder} can't be read: {error}") from error

    def __call__(self, probe: str, packages: dict[str, str], again: bool = False) -> dict | None:
        return next((item["result"] for item in self.items if item["probe"] == probe and item["packages"] == packages
                     and item.get("again", False) == again), None)

    def head(self, slug: str) -> str:
        return self._answer(slug)

    def release(self, name: str) -> str:
        return self._answer(name)

    def _answer(self, name: str) -> str:
        found = self.channels.get(name, {"error": f"{name} couldn't be read"})
        if "missing" in found:
            raise NotAvailable(found["missing"])
        if "error" in found:
            raise Unreachable(found["error"])
        return found["value"]


def run_id(probe: str, packages: dict[str, str], again: bool = False) -> str:
    digest = hashlib.sha256(json.dumps({name: packages[name] for name in ON_INDEX}).encode()).hexdigest()[:8]
    return f"{probe}-{digest}{'-again' if again else ''}"


class Runs:
    """Every run of this report, once each, however often it's asked for."""

    def __init__(self, run: Callable, more: dict[str, list[str]] | None = None) -> None:
        self.run, self.more, self.done = run, more or {}, {}

    def judge(self, probe: str, result: dict | None, packages: dict[str, str]) -> dict:
        return classify(probe, result, takes(probe, packages))

    def __call__(self, probe: str, packages: dict[str, str], again: bool = False) -> dict:
        packages = {name: packages[name] for name in ON_INDEX}
        name = run_id(probe, packages, again)
        if name not in self.done:
            result = self.run(probe, packages, again)
            installed = {key: item if isinstance(item, str) else {part: value for part, value in item.items() if part != "file"}
                         for key, item in ((result or {}).get("installed") or {}).items()}
            imported = {key: re.sub(r"^.*?/(?=env/)", "", item["file"])
                        for key, item in ((result or {}).get("installed") or {}).items() if isinstance(item, dict)}
            self.done[name] = {
                "id": name, "probe": probe, "packages": packages, **self.judge(probe, result, packages),
                "installed": installed, "imported_from": imported, "database": _database(result),
                "required_tests": required(probe, all_collected(result) or []),
                "stages": [{key: stage[key] for key in ("name", "status", "seconds")} for stage in (result or {}).get("stages", [])],
                "command": described(probe).get("needs", "") + " ".join(command(probe, packages, self.more.get(probe))),
            }
        return self.done[name]


def _database(result: dict | None) -> str | None:
    output = "\n".join(stage["output"] for stage in (result or {}).get("stages", []) if stage["name"] == "database")
    found = re.search(r"^Tests use (.+)$", output, re.MULTILINE)
    return found[1] if found else None


def short(run: dict) -> dict:
    return {"run": run["id"], "outcome": run["outcome"]}


def examine(channel: str, good: dict, runs: Runs, resolver: Callable) -> dict:
    finding = {"channel": channel, "last_known_good": good, "packages": None, "probes": [], "recoveries": []}
    try:
        packages = resolver()
    except NotAvailable as error:
        return {**finding, "status": "unknown" if isinstance(error, Unreachable) else "unavailable",
                "statement": f"Not tried: {error}. This is no regression."}
    packages = {name: packages[name] for name in ON_INDEX}
    probes = [diagnose(name, packages, good["packages"], runs) for name in sorted(PROBES)]
    recoveries = recover(probes, runs)
    status = min((item["status"] for item in probes), key=STATUSES.index)
    if status == "works":
        words = ["Everything that the probes look at works."]
    else:
        words = [f"{item['probe']}: {item['statement']}" for item in probes]
        if status != "incompatible":
            words.append("This shows no regression, and it doesn't show that all of it works.")
        words += recovered(probes, recoveries)
    return {**finding, "packages": packages, "probes": probes, "recoveries": recoveries, "status": status, "statement": " ".join(words)}


def diagnose(probe: str, packages: dict[str, str], good: dict[str, str], runs: Runs) -> dict:
    """One probe, by itself. Another one can fail for another reason."""
    first = runs(probe, packages)
    finding = {"probe": probe, "shows": described(probe)["shows"], "status": "unknown", "statement": "", "candidate": short(first),
               "again": None, "baseline": None, "changes": [], "failed_both_times": [], "failed_once": []}

    def end(status: str, statement: str) -> dict:
        return finding | {"status": status, "statement": statement}

    if first["outcome"] == WORKS:
        return end("works", "works.")
    if first["outcome"] not in BROKEN:
        return end("unavailable" if first["outcome"] == UNAVAILABLE else "unknown", f"{first['outcome']}. {_sentence(first['reason'])}")
    baseline = first if packages == good else runs(probe, good)
    finding["baseline"] = short(baseline)
    if baseline["outcome"] != WORKS:
        return end("inconclusive", f"{first['outcome']}. The baseline is inconclusive: the known good versions don't work here either "
                                   f"({baseline['outcome']}). Look at the environment, the probe and the packages that aren't pinned.")

    # From here on only exact versions, so that every run can be repeated.
    exact = {name: _installed_version(first, name) or value if value == "any" else value for name, value in packages.items()}
    again = runs(probe, exact, exact == packages)
    finding["again"] = short(again)
    both = sorted({*first["failed_tests"]} & {*again["failed_tests"]})
    finding |= {"failed_both_times": both, "failed_once": sorted({*first["failed_tests"]} ^ {*again["failed_tests"]})}
    if again["outcome"] != first["outcome"] or (first["failed_tests"] and not both):
        return end("unknown", f"{first['outcome']}, but the same failure didn't come back in a second run ({again['outcome']}). "
                              "It can be a matter of luck, or of a package that isn't named here.")
    different = [name for name in exact if exact[name] != good[name]]
    for name in different:
        alone, reverted = {**good, name: exact[name]}, {**exact, name: good[name]}
        finding["changes"].append({
            "package": name, "from": good[name], "to": exact[name],
            "alone": short(first if alone == packages else runs(probe, alone)), "reverted": short(runs(probe, reverted)),
        })
    return end("incompatible", f"{first['outcome']}, twice, and the known good versions work here. {_causes(finding['changes'])}")


def _causes(changes: list[dict]) -> str:
    """What was shown on the working baseline, and nothing about going back."""
    words = [f"Changing only {item['package']} from {item['from']} to {item['to']} is enough to break it ({item['alone']['outcome']})."
             for item in changes if item["alone"]["outcome"] in BROKEN]
    unsure = [item for item in changes if item["alone"]["outcome"] not in {*BROKEN, WORKS}]
    words += [f"{item['package']} alone couldn't be judged ({item['alone']['outcome']})." for item in unsure]
    if not words:
        words = ["No change fails alone, so it's the combination."]
    # For what breaks it alone, somebody will want to go back. The answer isn't always yes.
    for item in changes:
        if item["alone"]["outcome"] in BROKEN and item["reverted"]["outcome"] in BROKEN:
            words.append(f"Going back only on {item['package']} doesn't recover it ({item['reverted']['outcome']}).")
        elif item["alone"]["outcome"] in BROKEN and item["reverted"]["outcome"] != WORKS:
            words.append(f"Going back only on {item['package']} wasn't shown to recover it ({item['reverted']['outcome']}).")
    return " ".join(words)


def recover(probes: list[dict], runs: Runs) -> list[dict]:
    """The failing combination with one package taken back, on every probe, if that helps at least one of them."""
    found = {}
    for item in probes:
        for change in item["changes"]:
            if change["reverted"]["outcome"] == WORKS:
                packages = runs.done[change["reverted"]["run"]]["packages"]
                found.setdefault((change["package"], change["to"], change["from"], json.dumps(packages)), packages)
    recoveries = []
    for (name, before, after, _), packages in sorted(found.items(), key=lambda item: ([*ON_INDEX].index(item[0][0]), item[0])):
        ends = {item["probe"]: short(runs(item["probe"], packages)) for item in probes}
        recoveries.append({"package": name, "from": before, "to": after, "probes": ends,
                           "complete": all(end["outcome"] == WORKS for end in ends.values())})
    return recoveries


def recovered(probes: list[dict], recoveries: list[dict]) -> list[str]:
    if not any(item["status"] == "incompatible" for item in probes):
        return []
    words = []
    for item in recoveries:
        ends = ", ".join(f"{name}: {end['outcome']}" for name, end in item["probes"].items())
        what = f"the failing combination with only {item['package']} going back from {item['from']} to {item['to']}"
        words.append(f"Verified recovery: {what} works in every probe ({ends})." if item["complete"]
                     else f"Not a recovery of everything: {what} gives {ends}.")
    if not any(item["complete"] for item in recoveries):
        words.append("No single package going back recovers every probe, as far as that was tried.")
    return [*words, "This doesn't say which side has to change."]


def _sentence(text: str) -> str:
    return text if text.endswith(".") else f"{text}."


def _installed_version(run: dict, name: str) -> str | None:
    return (run["installed"].get(ON_INDEX[name]) or {}).get("version")


def build(channels: list[str], rows: list[dict], run: Callable, observed_at: str, *, release: Callable = latest_release,
          head: Callable = head_of, custom: dict[str, str] | None = None, roomkit: str | None = None,
          baseline: str | None = None) -> dict:
    good, runs, resolved = known_good(rows, baseline), Runs(run), {}

    def once(ask: Callable) -> Callable:
        """A branch can move while this runs, so every channel gets the same answer, and the report has it."""
        @functools.cache
        def answer(name: str) -> str | NotAvailable:
            try:
                found = ask(name)
                resolved[name] = {"value": found}
            except NotAvailable as error:
                found = error
                resolved[name] = {"error" if isinstance(error, Unreachable) else "missing": str(error)}
            return found

        def give(name: str) -> str:
            if isinstance(found := answer(name), NotAvailable):
                raise found
            return found

        return give

    release, head = once(release), once(head)
    findings = [examine(name, good, runs, lambda name=name: resolve(name, good, release, head)) for name in channels]
    if custom:
        findings.append(examine("chosen", good, runs, lambda: {**good["packages"], **custom}))
    return {"schema_version": SCHEMA_VERSION, "observed_at": observed_at, "advisory": True, "roomkit": roomkit,
            "resolved": dict(sorted(resolved.items())),
            "findings": findings, "runs": [runs.done[name] for name in sorted(runs.done)]}


# Showing it.


def to_markdown(report: dict) -> str:
    lines = ["# Do they still work together?", "",
             f"Observed at {report['observed_at']} (UTC)" + (f", with Roomkit {report['roomkit']}" if report["roomkit"] else "")
             + ". Advisory: nothing here blocks or changes anything.", "",
             "| Channel | Result | |", "|---|---|---|"]
    lines += [f"| {item['channel']} | {item['status']} | {safe(item['statement'])} |" for item in report["findings"]]
    if report["resolved"]:
        lines += ["", "Looked up once, for the whole report:", ""]
        lines += [f"- {safe(name)}: {safe(next(iter(item.values())))}" for name, item in report["resolved"].items()]
    for item in report["findings"]:
        good = item["last_known_good"]
        lines += ["", f"## {item['channel'].capitalize()}", "", f"**{item['status']}**. {safe(item['statement'])}", "",
                  f"Last known good: row {good['row']} of {good['date']}, with {_named(good['packages'])}."]
        if item["packages"]:
            lines += ["", f"Tried: {_named(item['packages'])}."]
        for probe in item["probes"]:
            lines += ["", f"### {probe['probe']}: {probe['status']}", "", f"{probe['shows']}.", "", "| | Result | Run |", "|---|---|---|"]
            lines += [f"| {title} | {probe[key]['outcome']} | {probe[key]['run']} |" for title, key in (
                ("As tried", "candidate"), ("The same once more, with exact versions", "again"), ("Known good, here", "baseline")) if probe[key]]
            if probe["changes"]:
                lines += ["", "| Package | Known good | Tried | Known good with only this changed | Tried with only this going back |",
                          "|---|---|---|---|---|"]
                lines += [f"| {c['package']} | {safe(c['from'])} | {safe(c['to'])} | {c['alone']['outcome']} | {c['reverted']['outcome']} |"
                          for c in probe["changes"]]
            if probe["failed_once"]:
                lines += ["", f"Failed in only one of two equal runs: {', '.join(safe(name) for name in probe['failed_once'])}."]
        if item["recoveries"]:
            names = [probe["probe"] for probe in item["probes"]]
            lines += ["", "### Going back", "", "As tried, with only this package going back. A recovery is complete if every probe works.", "",
                      f"| Package | To | {' | '.join(names)} | Complete |", "|---|---" + "|---" * len(names) + "|---|"]
            lines += [f"| {r['package']} | {safe(r['to'])} | {' | '.join(r['probes'][name]['outcome'] for name in names)} "
                      f"| {'yes' if r['complete'] else 'no'} |" for r in item["recoveries"]]
    if report["runs"]:
        lines += ["", "## Every run", "", "Each happened once, also if several parts above use it."]
    for run in report["runs"]:
        lines += ["", f"#### {run['id']}: {run['outcome']}", "", safe(run["reason"])]
        if run["failed_tests"]:
            lines += ["", "Failed:", "", *(f"- {safe(name)}" for name in run["failed_tests"])]
        lines += ["", "Has to pass: " + ", ".join(f"{safe(name)} {safe(ended)}" for name, ended in run["required_tests"].items()) + "."]
        if run["installed"]:
            lines += ["", "Installed: " + ", ".join([*_installed(run["installed"]), safe(run["database"] or "unknown database")]) + "."]
        lines += ["", "```sh", run["command"], "```"]
    return "\n".join(lines) + "\n"


def _named(packages: dict[str, str]) -> str:
    return ", ".join(f"{name} {safe(value)}" for name, value in packages.items())


def _installed(installed: dict) -> list[str]:
    return [f"{name} {safe(item['version'])}" + (f" at {item['commit']}" if item["commit"] else f" from the {item['source']}")
            if isinstance(item, dict) else f"{name} {safe(item)}" for name, item in installed.items()]


def _versions(packages: dict | None) -> dict[str, str]:
    """What was really there. A channel can leave a version to pip."""
    return {str(name): item["version"] + (f" at {item['commit'][:7]}" if item["commit"] else "")
            for name, item in (packages or {}).items() if isinstance(item, dict)}


def load_findings(path: Path) -> dict:
    """For the health report."""
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
        if report["schema_version"] != SCHEMA_VERSION:
            raise DownstreamError(f"{path} has schema {report['schema_version']}, and this reads {SCHEMA_VERSION}. Make it again")
        runs = {run["id"]: run for run in report["runs"]}
        return {"observed_at": str(report["observed_at"]), "roomkit": report["roomkit"], "findings": [
            {"channel": str(item["channel"]), "status": str(item["status"]), "statement": str(item["statement"]),
             "packages": item["packages"] and {str(name): str(value) for name, value in item["packages"].items()},
             "known_good": str(item["last_known_good"]["row"]),
             "probes": [{"probe": str(probe["probe"]), "status": str(probe["status"]), "outcome": str(probe["candidate"]["outcome"]),
                         "database": runs[probe["candidate"]["run"]]["database"],
                         "installed": _versions(runs[probe["candidate"]["run"]]["installed"]),
                         "changed": [str(change["package"]) for change in probe["changes"] if change["alone"]["outcome"] in BROKEN]}
                        for probe in item["probes"]],
             "recoveries": [{key: recovery[key] for key in ("package", "from", "to", "complete")} for recovery in item["recoveries"]]}
            for item in report["findings"]]}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        raise DownstreamError(f"{path} can't be used: {error}") from error


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python3 -m ops.downstream", description=__doc__.partition("\n")[0])
    parser.add_argument("--channel", action="append", choices=CHANNELS, default=[], help="can be given more than once")
    parser.add_argument("--try", dest="custom", action="append", default=[], metavar="PACKAGE=VERSION",
                        help="change this in the known good combination: frontroom, backroom, django or wagtail")
    parser.add_argument("--baseline", metavar="ROW", help="another row of the compatibility table than the newest that works")
    parser.add_argument("--probes", type=Path, metavar="FOLDER", help="use stored results; needs no network")
    parser.add_argument("--timeout", type=float, default=600, metavar="SECONDS", help="for each step of a probe")
    parser.add_argument("--out", type=Path, required=True, metavar="FOLDER", help="where downstream.json and downstream.md go")
    options = parser.parse_args(argv)
    try:
        # First, so that nobody reads an older report as the result of a run that didn't end.
        remove(options.out, FILES)
        remove(options.out / OUTPUT, tuple(path.name for path in (options.out / OUTPUT).glob("*.txt")))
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
                           custom=custom, baseline=options.baseline)
        else:
            if sys.version_info[:2] != (3, 12):
                raise DownstreamError("the probes were written for Python 3.12: python3.12 -m ops.downstream …")
            report = build(channels, rows, Runner(options.timeout, output=options.out / OUTPUT), now, custom=custom, roomkit=own_revision(),
                           baseline=options.baseline)
        write_files(options.out, {FILES[0]: json.dumps(report, indent=2) + "\n", FILES[1]: to_markdown(report)})
    except (DownstreamError, EvidenceError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    for item in report["findings"]:
        print(f"{item['channel']}: {item['status']}. {item['statement']}")
    print(f"Wrote {options.out / 'downstream.md'}")
    return int(any(item["status"] in ("incompatible", "inconclusive", "unknown") for item in report["findings"]))


if __name__ == "__main__":
    sys.exit(main())
