"""Tries the packages with the next Django before it's released, and changes nothing else.

    python3.12 -m ops.preview --django latest --out build/preview
    python3.12 -m ops.preview --django SHA --baseline RC-7 --out build/preview

It's apart from ops.downstream, whose channels are about versions that people can use today. Advisory: it reads and reports. Exit
status: 0 if what was tried works, or if there's nothing to try; 1 if something doesn't work or couldn't be judged; 2 if the
input is invalid, and then there's no report.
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
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path

from ops import downstream as d
from ops.classify import SHA
from ops.downstream import DownstreamError, NotAvailable, Runner, Unreachable
from ops.evidence import EvidenceError, load_evidence
from ops.report import remove, safe, write_files

SCHEMA_VERSION = 1
FILES = ("preview.json", "preview.md")
OUTPUT = "preview-output"  # Not the folder of ops.downstream, so that neither takes away what the other left.

# What this is about. Once it's released, see "When Django 6.2 is out" in compatibility/README.md.
SERIES = "6.2"
SOURCE = "https://github.com/django/django"
PRERELEASE = re.compile(rf"{re.escape(SERIES)}(a|b|rc)(\d+)")
RELEASE = re.compile(rf"{re.escape(SERIES)}(\.\d+)?")
OWN_DJANGO = re.compile(r"/roomkit-probe-[^/]+/env/lib/python[\d.]+/site-packages/django/__init__\.py$")

MOST_WARNINGS = 20  # In each list of a report.
STALE_DAYS = 30
# What a probe or a finding can come to, the worst first.
STATUSES = ("regression", "blocked", "install failed", "inconclusive", "unknown", "unavailable", "works")
FINE = ("works", "unavailable")
MORE = {"engineroom": "two_ways", "fieldroom": "fieldroom_snapshot"}  # The probe that needs a commit of each.
NAMES = {"django": "Django", "wagtail": "Wagtail"}


# Which Django.


def read_releases() -> dict:
    request = urllib.request.Request("https://pypi.org/pypi/Django/json", headers={"User-Agent": "roomkit-preview"})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return dict(json.loads(response.read(20_000_000))["releases"])
    except urllib.error.HTTPError as error:
        error.close()
        raise Unreachable(f"PyPI answered {error.code} for Django") from None
    except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError):
        raise Unreachable("PyPI couldn't be read for Django") from None


def read_heads() -> dict[str, str]:
    try:
        result = subprocess.run(["git", "ls-remote", SOURCE, "refs/heads/main", f"refs/heads/stable/{SERIES}.x"], capture_output=True,
                                text=True, timeout=60, check=False, env={**os.environ, "GIT_TERMINAL_PROMPT": "0"})
    except (OSError, subprocess.TimeoutExpired):
        raise Unreachable("Django's branches couldn't be read") from None
    if result.returncode:
        raise Unreachable("Django's branches couldn't be read")
    return {name.removeprefix("refs/heads/"): sha for sha, name in (line.split("\t") for line in result.stdout.splitlines())}


def newest_prerelease(releases: dict) -> str | None:
    found = [(match[1], int(match[2]), version) for version, files in releases.items()
             if (match := PRERELEASE.fullmatch(version)) and _usable(files)]
    return max(found)[2] if found else None  # a, b and rc are in the order of the alphabet.


def _usable(files: list[dict]) -> bool:
    return any(not file.get("yanked") for file in files)


def check_choice(asked: str) -> None:
    if asked != "latest" and not SHA.fullmatch(asked) and not PRERELEASE.fullmatch(asked):
        raise DownstreamError(f"{asked!r} isn't latest, a prerelease of Django {SERIES} such as {SERIES}a1, or a full SHA of django/django")


def resolve(asked: str, releases: Callable, heads: Callable) -> dict:
    """One exact Django for the whole report. A branch moves, so it's looked at once."""
    if asked != "latest":
        return {"value": asked, "from": "django/django, as asked for" if SHA.fullmatch(asked) else "PyPI, as asked for"}
    known = releases()
    if released := sorted(version for version, files in known.items() if RELEASE.fullmatch(version) and _usable(files)):
        raise NotAvailable(f"Django {released[-1]} is released, so there's nothing to preview. Try the release: "
                           f"python3.12 -m ops.downstream --try django={released[-1]}")
    if version := newest_prerelease(known):
        return {"value": version, "from": "PyPI"}
    branches = heads()
    for name in (f"stable/{SERIES}.x", "main"):
        if SHA.fullmatch(branches.get(name, "")):
            return {"value": branches[name], "from": f"django/django {name}"}
    raise Unreachable("Django's branches couldn't be read")


# What a run shows.


def redact(text: str) -> str:
    """Without what belongs to the computer or the person. What's inside a probe's own folder stays readable."""
    text = re.sub(r"(?<=://)[^/\s@]+@", "", text)
    text = re.sub(r"\b(?:gh[a-z]_\w{20,}|github_pat_\w+)", "(token)", text)
    text = re.sub(r"(?i)\b(\w*(?:password|secret|token|api_?key)\w*\s*[=:]\s*)\S+", r"\1(left out)", text)
    text = re.sub(r"/\S*?/roomkit-(?:probe|tests|downstream)-[^/\s\"']+/", "", text)
    return re.sub(r"(?<![\w.:/])/(?:home|root|tmp|Users|private|var/folders|github|opt)/(?:[^\s\"'():,]*/)?", ".../", text)


def clean(result: dict | None) -> dict | None:
    """The same result, with every text in it redacted."""
    def walk(value: object) -> object:
        if isinstance(value, dict):
            return {key: walk(item) for key, item in value.items()}
        if isinstance(value, list):
            return [walk(item) for item in value]
        return redact(value) if isinstance(value, str) else value

    return walk(result)


def objection(probe: str, packages: dict[str, str], result: dict | None, candidate: str, commits: dict[str, str]) -> tuple[str, str] | None:
    """Why this isn't a run of what it says, although it was installed. pip's word isn't enough: this is what Python imported."""
    installed = (result or {}).get("installed")
    if not installed:
        return None
    django = installed.get("Django") or {}
    if not OWN_DJANGO.search(str(django.get("file"))):
        return d.OTHER_VERSION, "Django was imported from somewhere else than the probe's own environment."
    if packages["django"] == candidate:
        version = django.get("VERSION")
        if not isinstance(version, list) or len(version) < 2:
            return d.NO_EVIDENCE, "The probe didn't say which Django it imported."
        if ".".join(map(str, version[:2])) != SERIES:
            return d.OTHER_VERSION, f"This is about Django {SERIES}, and {'.'.join(map(str, version))} was imported."
    for name, package in (("engineroom", "engineroom"), ("fieldroom", "django-fieldroom")):
        if probe == MORE[name] and (installed.get(package) or {}).get("commit") != commits[name]:
            return d.OTHER_VERSION, f"{name} {commits[name]} was asked for, and something else was installed."
    return None


def arguments(commits: dict[str, str]) -> dict[str, list[str]]:
    """What the probes get beside the packages."""
    more = {probe: ["--details"] for probe in (*d.PROBES, *d.OPTIONAL)}
    return more | {MORE[name]: [f"--{name}", sha, "--details"] for name, sha in commits.items() if sha}


class PreviewRuns(d.Runs):
    """Also keeps every installed package and the warnings of each run, and believes only the Django that was imported."""

    def __init__(self, run: Callable, candidate: str, commits: dict[str, str], output: Path | None = None) -> None:
        super().__init__(self._run, arguments(commits))
        self.probe, self.candidate, self.commits, self.output = run, candidate, commits, output
        self.freezes, self.warnings, self.objections, self.limits = {}, {}, {}, {}

    def _run(self, probe: str, packages: dict[str, str], again: bool) -> dict | None:
        raw = self.probe(probe, packages, again)
        name = d.run_id(probe, packages, again)
        self.objections[name] = objection(probe, packages, raw, self.candidate, self.commits)
        result = clean(raw)
        stages = (result or {}).get("stages", [])
        self.freezes[name] = next((frozen(stage["output"]) for stage in (raw or {}).get("stages", []) if stage["name"] == "resolved packages"), {})
        self.limits[name] = blockers(stages[-1]["output"]) if stages and stages[-1]["kind"] == "install" else []
        lists = [stage.get("warnings") for stage in stages if stage["kind"] == "tests"]
        self.warnings[name] = None if not lists or None in lists else [item for items in lists for item in items]
        if self.output:
            write_files(self.output, {f"{name}.txt": d.printed(result)})
        return result and {**result, "id": name}

    def judge(self, probe: str, result: dict | None, packages: dict[str, str]) -> dict:
        if result and (found := self.objections[result["id"]]):
            return {"outcome": found[0], "reason": found[1], "failed_tests": []}
        return super().judge(probe, result, packages)


def frozen(output: str) -> dict[str, str]:
    """What pip freeze printed, by name."""
    found = re.findall(r"^([\w.-]+)(?:==| @ )(\S+)$", output, re.MULTILINE)
    return {name.lower().replace("_", "-"): redact(value) for name, value in found}


def moved_along(before: dict[str, str], after: dict[str, str], asked: list[str]) -> list[str]:
    """What pip changed by itself between two runs, beside the packages that were meant to change."""
    own = {d.ON_INDEX[name].lower() for name in asked}
    return [f"{name} {before.get(name, 'not there')} to {after.get(name, 'not there')}" for name in sorted({*before, *after} - own)
            if before.get(name) != after.get(name)] if before and after else []


def grouped(warnings: list[dict]) -> dict[tuple, dict]:
    """By package and message. The name of a class and a version in the text change with Django, and it's still the same warning."""
    found = {}
    for item in sorted(warnings, key=lambda item: (item["package"], item["file"], item["line"])):
        key = (item["package"], re.sub(r"Django ?\d+(?:\.\d+)?", "Django", item["message"]))
        group = found.setdefault(key, {"class": item["class"], "package": item["package"], "message": item["message"][:200],
                                       "first": f"{item['file']}:{item['line']}", "places": set(), "times": 0})
        group["places"].add((item["file"], item["line"]))
        group["times"] += item["count"]
    return {key: {**group, "places": len(group["places"])} for key, group in found.items()}


def compare_warnings(control: list[dict] | None, candidate: list[dict] | None) -> dict | None:
    if control is None or candidate is None:
        return None
    old, new = grouped(control), grouped(candidate)
    lists = {"only_preview": [new[key] for key in sorted(new.keys() - old.keys())], "both": [new[key] for key in sorted(new.keys() & old.keys())],
             "only_control": [old[key] for key in sorted(old.keys() - new.keys())]}
    return {**{name: items[:MOST_WARNINGS] for name, items in lists.items()},
            "kinds": {name: len(items) for name, items in lists.items()}}


def blockers(output: str) -> list[dict]:
    """The packages whose own limits are in the way, as pip lists them when it gives up. With another Wagtail, it isn't always about Django."""
    found = re.findall(r"^\s+(\S+) (\S+) depends on (.+)$", output.partition("The conflict is caused by:")[2], re.MULTILINE)
    return [{"package": name, "version": version, "constraint": limit.strip()} for name, version, limit in dict.fromkeys(found)]


# Putting it together.


def examine(name: str, good: dict, changes: dict[str, str], runs: PreviewRuns, names: list[str]) -> dict:
    control, packages = good["packages"], {**good["packages"], **changes}
    changed = {key: {"from": control[key], "to": value} for key, value in changes.items()}
    probes, along, warnings, blocked = [], {}, {}, []
    for probe in names:
        before = runs(probe, control)
        found = d.diagnose(probe, packages, control, runs) | {"baseline": d.short(before)}
        after = runs(probe, packages)
        limits = runs.limits[after["id"]] if after["outcome"] == d.RESOLUTION else []
        blocked += [item for item in limits if item not in blocked]
        along[probe] = moved_along(runs.freezes[before["id"]], runs.freezes[after["id"]], list(changes))
        warnings[probe] = compare_warnings(runs.warnings[before["id"]], runs.warnings[after["id"]])
        probes.append(found | _verdict(found, after, limits, along[probe]))
    status = min((item["status"] for item in probes), key=STATUSES.index)
    if status == "works" and any(item["baseline"]["outcome"] != d.WORKS for item in probes):
        status = "inconclusive"
    recoveries = []
    if any(item["status"] == "regression" for item in probes):
        recoveries = _going_back(probes, control, packages, runs) if len(changes) == 1 else d.recover(probes, runs)
    return {"name": name, "status": status, "statement": _statement(status, probes, recoveries, changed), "changed": changed,
            "packages": packages, "blocked_by": blocked, "probes": probes, "recoveries": recoveries, "moved_along": along, "warnings": warnings}


def _verdict(found: dict, after: dict, limits: list[dict], along: list[str]) -> dict:
    """What ops.downstream found, in the words of a preview: not every combination that doesn't work is a mistake in somebody's code."""
    if found["status"] != "incompatible":
        return {}
    if after["outcome"] == d.RESOLUTION:
        who = "; ".join(f"{item['package']} {item['version']} asks for {item['constraint']}" for item in limits) or after["reason"].rstrip(".")
        return {"status": "blocked", "statement": f"can't be installed together, and nothing was forced. {who}. Nothing is known about "
                                                  "how it would behave."}
    if after["outcome"] == d.PACKAGING:
        return {"status": "install failed", "statement": f"a package couldn't be built, twice. {after['reason'].rstrip('.')}. That alone says nothing "
                                                         "about whose mistake it is."}
    words = found["statement"]
    if along:
        words += f" Other packages moved along ({', '.join(along[:10])}), so Django alone wasn't shown to be the reason."
    return {"status": "regression", "statement": words}


def _going_back(probes: list[dict], control: dict, packages: dict, runs: PreviewRuns) -> list[dict]:
    """The exact Django from before, in new environments, after the failure. The control ran earlier and doesn't count here."""
    ends = {item["probe"]: d.short(runs(item["probe"], control, True)) for item in probes}
    return [{"package": "django", "from": packages["django"], "to": control["django"], "probes": ends,
             "complete": all(end["outcome"] == d.WORKS for end in ends.values())}]


def _statement(status: str, probes: list[dict], recoveries: list[dict], changed: dict) -> str:
    if status == "works":
        words = ["Everything that the probes look at works, here and at this commit or prerelease. It isn't support for a release that doesn't exist yet."]
    else:
        words = [f"{item['probe']}: {item['statement']}" for item in probes]
        words += [f"The control of {item['probe']} doesn't work here ({item['baseline']['outcome']}), so this says little."
                  for item in probes if item["status"] == "works" and item["baseline"]["outcome"] != d.WORKS]
    if len(changed) > 1:
        words.append(f"{' and '.join(NAMES[name] for name in changed)} both changed, so this alone blames neither.")
    if status not in ("works", "regression"):
        words.append("This shows no regression, and it doesn't show that all of it works.")
    for item in recoveries:
        ends = ", ".join(f"{name}: {end['outcome']}" for name, end in item["probes"].items())
        words.append(f"{'Verified recovery' if item['complete'] else 'No recovery'}: with only {item['package']} back from {item['from']} to "
                     f"{item['to']}, {ends}.")
    if status == "regression":
        words.append("This doesn't say which side has to change.")
    return " ".join(words)


def build(asked: str, rows: list[dict], run: Callable, observed_at: str, *, releases: Callable = read_releases, heads: Callable = read_heads,
          baseline: str | None = None, wagtail: str | None = None, more: dict[str, str] | None = None, roomkit: str | None = None,
          output: Path | None = None) -> dict:
    check_choice(asked)
    commits = {name: sha for name, sha in (more or {}).items() if sha}
    for name, sha in commits.items():
        if not SHA.fullmatch(sha):
            raise DownstreamError(f"{name}: a full SHA, because a branch moves")
    if wagtail and not re.fullmatch(r"\d[0-9a-z.]*", wagtail):
        raise DownstreamError(f"{wagtail!r} isn't a version of Wagtail")
    good = d.known_good(rows, baseline)
    names = [*sorted(d.PROBES), *(MORE[name] for name in MORE if name in commits)]
    report = {
        "schema_version": SCHEMA_VERSION, "kind": "preview", "series": SERIES, "observed_at": observed_at, "advisory": True, "roomkit": roomkit,
        "source": {"asked": asked, "value": None, "from": None}, "control": good, "more": commits, "command": "", "findings": [],
        "not_covered": not_covered(commits), "runs": [],
    }
    try:
        report["source"] |= resolve(asked, releases, heads)
    except NotAvailable as error:
        report["findings"] = [{
            "name": "primary", "status": "unknown" if isinstance(error, Unreachable) else "unavailable",
            "statement": f"Not tried: {error}. This is no regression.", "changed": {}, "packages": None, "blocked_by": [], "probes": [],
            "recoveries": [], "moved_along": {}, "warnings": {}}]
    else:
        value = report["source"]["value"]
        runs = PreviewRuns(run, value, commits, output)
        report["findings"] = [examine("primary", good, {"django": value}, runs, names)]
        if wagtail:
            # What doesn't install Wagtail would only do the same again.
            both = [name for name in names if "wagtail" in d.takes(name, good["packages"])]
            report["findings"].append(examine("exploratory", good, {"django": value, "wagtail": wagtail}, runs, both))
        report["runs"] = [{**runs.done[name], "all_packages": runs.freezes[name]} for name in sorted(runs.done)]
    parts = [d.PROBES["makerroom"]["needs"] + "python3.12 -m ops.preview", "--django", report["source"]["value"] or asked, "--baseline", good["row"]]
    for name, given in (("wagtail", wagtail), *commits.items()):
        parts += [f"--{name}", given] if given else []
    report["command"] = " ".join([*parts, "--out", "build/preview"])
    return report


def not_covered(commits: dict[str, str]) -> list[str]:
    missing = [f"{name.capitalize()} wasn't tried. Name a commit of it with --{name}." for name in MORE if name not in commits]
    return [*missing, "No browser, phone or screen reader: every probe uses Django's test client.",
            "One Python and one version of each database, those of the runs below.",
            "A project that already has data. Every database is new, also when going back to the Django from before."]


# Showing it.


def to_markdown(report: dict) -> str:
    source, good = report["source"], report["control"]
    lines = [f"# Does it work with Django {report['series']}, before it's released?", "",
             f"Observed at {report['observed_at']} (UTC)" + (f", with Roomkit {report['roomkit']}" if report["roomkit"] else "")
             + ". Advisory, and apart from the check of released versions. A pass here is no promise of support.", "",
             f"Django: {safe(source['value'] or 'none')}" + (f", from {safe(source['from'])}" if source["from"] else "") + ".",
             f"Control: row {safe(good['row'])} of {safe(good['date'])}, with {d._named(good['packages'])}."]
    for name, sha in report["more"].items():
        lines.append(f"{name.capitalize()}: {safe(sha)}, in both.")
    lines += ["", "| Combination | Result | |", "|---|---|---|"]
    lines += [f"| {item['name']} | {item['status']} | {safe(item['statement'])} |" for item in report["findings"]]
    for item in report["findings"]:
        if item["probes"]:
            lines += ["", *_finding(item)]
    lines += ["", "## Not covered", "", *(f"- {safe(text)}" for text in report["not_covered"]),
              "", "## Repeat it", "", "With exactly this Django, from the same commit of Roomkit:", "", "```sh", report["command"], "```"]
    if report["runs"]:
        lines += ["", "## Every run", "", "Each happened once, also if several parts above use it. preview.json has every installed package."]
    for run in report["runs"]:
        lines += ["", f"### {run['id']}: {run['outcome']}", "", safe(run["reason"])]
        if run["failed_tests"]:
            lines += ["", "Failed:", "", *(f"- {safe(name)}" for name in run["failed_tests"])]
        lines += ["", "Has to pass: " + ", ".join(f"{safe(name)} {safe(ended)}" for name, ended in run["required_tests"].items()) + "."]
        if run["installed"]:
            lines += ["", "Installed: " + ", ".join([*d._installed(run["installed"]), safe(run["database"] or "unknown database")]) + "."]
        lines += ["", "```sh", run["command"], "```"]
    return "\n".join(lines) + "\n"


def _finding(item: dict) -> list[str]:
    changed = ", ".join(f"{name} from {safe(change['from'])} to {safe(change['to'])}" for name, change in item["changed"].items())
    lines = [f"## {item['name'].capitalize()}: {item['status']}", "", f"Changed: {changed}. Everything else was asked for as in the control.", "",
             "| Probe | Control | With this Django | Once more | Result |", "|---|---|---|---|---|"]
    lines += [f"| {probe['probe']} | {probe['baseline']['outcome']} | {probe['candidate']['outcome']} "
              f"| {probe['again']['outcome'] if probe['again'] else 'not needed'} | {probe['status']} |" for probe in item["probes"]]
    lines += ["", *(f"- {probe['probe']}: {probe['shows']}." for probe in item["probes"])]
    lines += [f"- In {name}, pip changed more: {', '.join(map(safe, along))}." for name, along in item["moved_along"].items() if along]
    if item["blocked_by"]:
        lines += ["", "| Blocked by | Version | It asks for |", "|---|---|---|"]
        lines += [f"| {safe(one['package'])} | {safe(one['version'])} | {safe(one['constraint'])} |" for one in item["blocked_by"]]
    for one in item["recoveries"]:
        ends = ", ".join(f"{name}: {end['outcome']} ({end['run']})" for name, end in one["probes"].items())
        lines += ["", f"{'Verified recovery' if one['complete'] else 'No recovery'}: {one['package']} back to {safe(one['to'])}. {ends}."]
    lines += ["", "### Deprecation warnings of Django", "",
              "They're no failures. The place is the nearest line outside of Django, and the package is the one that it belongs to."]
    for name, found in item["warnings"].items():
        if found is None:
            lines += ["", f"**{name}**: they weren't collected in both runs, so nothing is known about them."]
            continue
        kinds = found["kinds"]
        left_out = sum(number - len(found[key]) for key, number in kinds.items())
        lines += ["", f"**{name}**, kinds of warnings: {kinds['only_preview']} only with this Django, {kinds['both']} with both, {kinds['only_control']} only with "
                      "the control" + (f". {left_out} left out here" if left_out else "") + "."]
        rows = [(title, one) for title, key in (("only this Django", "only_preview"), ("both", "both"), ("only the control", "only_control"))
                for one in found[key]]
        if rows:
            lines += ["", "| With | Package | Warning | First place | Places | |", "|---|---|---|---|---|---|"]
            lines += [f"| {title} | {safe(one['package'])} | {safe(one['class'])} | {safe(one['first'])} | {one['places']} | {safe(one['message'])} |"
                      for title, one in rows]
    return lines


# For the health report.


def load_preview(path: Path, observed_at: str, rows: list[dict]) -> dict:
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
        if report["kind"] != "preview" or report["schema_version"] != SCHEMA_VERSION:
            raise DownstreamError(f"{path} isn't a preview of schema {SCHEMA_VERSION}. Make it again")
        runs = {run["id"]: run for run in report["runs"]}
        return {
            "observed_at": str(report["observed_at"]), "roomkit": report["roomkit"], "series": str(report["series"]),
            "django": report["source"]["value"], "from": report["source"]["from"], "control": str(report["control"]["row"]),
            "stale": stale(report, observed_at, rows), "not_covered": [str(text) for text in report["not_covered"]],
            "findings": [{
                "name": str(item["name"]), "status": str(item["status"]), "statement": str(item["statement"]), "packages": item["packages"],
                "blocked_by": item["blocked_by"],
                "probes": [{"probe": str(probe["probe"]), "status": str(probe["status"]), "control": str(probe["baseline"]["outcome"]),
                            "outcome": str(probe["candidate"]["outcome"]), "database": runs[probe["candidate"]["run"]]["database"],
                            "installed": d._versions(runs[probe["candidate"]["run"]]["installed"])} for probe in item["probes"]],
                "new_warnings": {str(name): found and found["kinds"]["only_preview"] for name, found in item["warnings"].items()},
            } for item in report["findings"]]}
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        raise DownstreamError(f"{path} can't be used: {error}") from error


def stale(report: dict, observed_at: str, rows: list[dict]) -> list[str]:
    """Why this is history. A prerelease or a branch says little a month later."""
    then, now = (datetime.datetime.fromisoformat(text) for text in (report["observed_at"], observed_at))
    reasons = [f"It's {(now - then).days} days old."] if (now - then).days > STALE_DAYS else []
    try:
        newest = d.known_good(rows)["row"]
    except DownstreamError:
        return reasons
    if newest != report["control"]["row"]:
        reasons.append(f"Its control was {report['control']['row']}, and the newest combination that works is {newest}.")
    return reasons


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python3 -m ops.preview", description=__doc__.partition("\n")[0])
    parser.add_argument("--django", default="latest", metavar="WHICH",
                        help=f"latest (the newest prerelease of {SERIES}, or else its branch as it is now), a prerelease, or a full SHA of django/django")
    parser.add_argument("--baseline", metavar="ROW", help="another row of the compatibility table than the newest that works")
    parser.add_argument("--wagtail", metavar="VERSION", help="also try this Wagtail, as a finding of its own")
    parser.add_argument("--engineroom", metavar="SHA", help="also run Makerroom through this commit of Engineroom")
    parser.add_argument("--fieldroom", metavar="SHA", help="also try the Django package of this commit of Fieldroom")
    parser.add_argument("--probes", type=Path, metavar="FOLDER", help="use stored results; needs no network")
    parser.add_argument("--timeout", type=float, default=600, metavar="SECONDS", help="for each step of a probe")
    parser.add_argument("--out", type=Path, required=True, metavar="FOLDER", help="where preview.json and preview.md go")
    options = parser.parse_args(argv)
    try:
        # First, so that nobody reads an older report as the result of a run that didn't end.
        remove(options.out, FILES)
        remove(options.out / OUTPUT, tuple(path.name for path in (options.out / OUTPUT).glob("*.txt")))
        rows = load_evidence((options.probes or d.ROOT / "compatibility") / "evidence.toml")
        chosen = {"baseline": options.baseline, "wagtail": options.wagtail,
                  "more": {name: getattr(options, name) for name in MORE}}
        if options.probes:
            stored = d.Stored(options.probes)
            report = build(options.django, rows, stored, stored.channels["observed_at"], releases=lambda: stored.channels["django_releases"],
                           heads=lambda: stored.channels["django_heads"], **chosen)
        else:
            if sys.version_info[:2] != (3, 12):
                raise DownstreamError("the probes were written for Python 3.12: python3.12 -m ops.preview …")
            now = datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
            run = Runner(options.timeout, more=arguments(chosen["more"]))
            report = build(options.django, rows, run, now, roomkit=d.own_revision(), output=options.out / OUTPUT, **chosen)
        write_files(options.out, {FILES[0]: json.dumps(report, indent=2) + "\n", FILES[1]: to_markdown(report)})
    except (DownstreamError, EvidenceError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    for item in report["findings"]:
        print(f"{item['name']}: {item['status']}. {item['statement']}")
    print(f"Wrote {options.out / FILES[1]}")
    return int(any(item["status"] not in FINE for item in report["findings"]))


if __name__ == "__main__":
    sys.exit(main())
