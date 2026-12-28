"""Writes the report object as JSON and as Markdown."""

from __future__ import annotations

import html
import json
import os
import re
import tempfile
import unicodedata
from pathlib import Path

FILES = ("report.json", "report.md")


def to_json(report: dict) -> str:
    return json.dumps(report, indent=2, ensure_ascii=True) + "\n"


def safe(value: object) -> str:
    """Text from outside, as plain text in one Markdown table cell or line."""
    # Other than letters: line breaks, control characters, and marks that reverse the direction of text.
    text = "".join(" " if unicodedata.category(c) in {"Cc", "Cf", "Zl", "Zp", "Cs"} else c for c in str(value))
    text = html.escape(" ".join(text.split()), quote=False)
    text = re.sub(r"([\\`*_{}\[\]()#+!|~])", r"\\\1", text)
    # An at sign would notify somebody once this is pasted into an issue, and a bare address would become a link.
    return text.replace("@", "&#64;").replace("://", "&#58;//")


def link(label: object, url: str | None) -> str:
    return f"[{safe(label)}]({url})" if url else safe(label)


def to_markdown(report: dict) -> str:
    repositories = report["repositories"]
    lines = [
        "# Ecosystem health", "",
        f"Observed at {report['observed_at']} (UTC). Schema {report['schema_version']}. "
        + ("The collection is complete." if report["complete"] else "**The collection is incomplete. See the gaps.**"),
        "",
        "Tests are those of the default branch at the exact commit. Checks of pull requests are listed apart.", "",
        "| Repository | Tests | Commit | Open pull requests | Next step |",
        "|---|---|---|---|---|",
    ]
    for repository in repositories:
        identity = repository["identity"]
        lines.append("| " + " | ".join([
            link(identity["slug"], identity["url"]),
            repository["verification"]["status"],
            _commit(identity["head_sha"], identity["commit_url"]),
            _count(repository["pull_requests"]),
            safe(repository["attention"]["action"]),
        ]) + " |")
    if "studies" in report:
        lines += evidence_section(report)
    for repository in repositories:
        lines += ["", *_section(repository)]
    return "\n".join(lines) + "\n"


def evidence_section(report: dict) -> list[str]:
    """What the tests of a single repository can't show."""
    lines = ["", "## Do they work together, and do the skills help?", "",
             "Green tests above answer neither. These come from runs that somebody made and wrote down.", "",
             "### Combinations tried now", ""]
    if downstream := report.get("downstream"):
        roomkit = f", with Roomkit {safe(downstream['roomkit'][:7])}" if downstream["roomkit"] else ""
        lines += [f"Tried at {safe(downstream['observed_at'])} (UTC){roomkit}."]
        for finding in downstream["findings"]:
            lines += ["", *_finding(finding)]
    else:
        lines.append("None. `--downstream FILE` adds the result of `python3 -m ops.downstream`.")
    if preview := report.get("preview"):
        lines += ["", *_preview(preview)]
    rows = report["compatibility_rows"]
    lines += ["", "### Combinations tried before", ""]
    if rows:
        lines += ["Each is about its own commits. Only a current one says something about today's.", "",
                  "| Row | Date | Result | Commits | Database | Current | |", "|---|---|---|---|---|---|---|"]
        lines += ["| " + " | ".join([
            safe(row["id"]), safe(row["date"]), safe(row["status"]),
            safe(", ".join(f"{name.rpartition('/')[2]} {sha[:7]}" for name, sha in row["revisions"].items())) or "none",
            safe(row["database"]), {True: "yes", False: "no, history", None: "unknown"}[row["current"]], safe(row["summary"])]) + " |" for row in rows]
    else:
        lines.append("None.")
    lines += ["", "### Skills", "", "| Task | Revision | Skill | Real pairs | Valid | Reviewed | Older revisions | Rehearsal, synthetic |",
              "|---|---|---|---|---|---|---|---|"]
    for study in report["studies"]:
        counts = [str(study[key]) for key in ("pairs", "pairs_valid", "pairs_reviewed", "pairs_of_other_revisions")]
        lines.append("| " + " | ".join([
            safe(study["id"]), str(study["revision"]), safe(study["skill"] or "none, it isn't in pairs"),
            *(counts if study["skill"] else ["n/a"] * 4), _rehearsal(study["rehearsal"])]) + " |")
    lines += ["", "A rehearsal tries the evaluator with submissions made by hand. It says nothing about a skill.", "", "### Not known", ""]
    lines += [f"- {safe(question)}" for question in report["open_questions"]] or ["Nothing is on the list."]
    return lines


def _finding(finding: dict) -> list[str]:
    moved = finding["moved_since"]
    since = "" if not moved else f" {' and '.join(map(safe, moved))} moved since, so this is history."
    lines = [f"**{safe(finding['channel'])}: {safe(finding['status'])}.** {safe(finding['statement'])}{since}", ""]
    if finding["packages"]:
        lines.append(f"- Versions: {', '.join(f'{safe(name)} {safe(version)}' for name, version in finding['packages'].items())}. "
                     f"Known good: {safe(finding['known_good'])}")
    lines += [f"- {safe(probe['probe'])}: {safe(probe['outcome'])}, on {safe(probe['database'] or 'an unknown database')}"
              + (f", with {', '.join(f'{safe(name)} {safe(version)}' for name, version in probe['installed'].items())}"
                 if probe["installed"] else "")
              for probe in finding["probes"]]
    lines += [f"- {'Verified recovery' if item['complete'] else 'Tried, and no recovery'}: {safe(item['package'])} "
              f"from {safe(item['from'])} to {safe(item['to'])}" for item in finding["recoveries"]]
    return lines if lines[-1] else lines[:-1]


def _preview(preview: dict) -> list[str]:
    roomkit = f", with Roomkit {safe(preview['roomkit'][:7])}" if preview["roomkit"] else ""
    lines = [f"### Django {safe(preview['series'])}, before its release", "",
             f"Tried at {safe(preview['observed_at'])} (UTC){roomkit}, with Django {safe(preview['django'] or 'none')}"
             + (f" from {safe(preview['from'])}" if preview["from"] else "") + f". The control is {safe(preview['control'])}. "
             "This is about a version that isn't released, and it doesn't change what is said about released versions."]
    if preview["stale"]:
        lines += ["", f"**History.** {safe(' '.join(preview['stale']))}"]
    for finding in preview["findings"]:
        lines += ["", f"**{safe(finding['name'])}: {safe(finding['status'])}.** {safe(finding['statement'])}", ""]
        for probe in finding["probes"]:
            new = finding["new_warnings"].get(probe["probe"])
            lines.append(f"- {safe(probe['probe'])}: {safe(probe['outcome'])}, and the control {safe(probe['control'])}, on "
                         f"{safe(probe['database'] or 'an unknown database')}. "
                         + ("New deprecation warnings: unknown" if new is None else f"New kinds of deprecation warnings: {new}"))
        lines += [f"- Blocked by {safe(item['package'])} {safe(item['version'])}, which asks for {safe(item['constraint'])}" for item in finding["blocked_by"]]
        lines = lines if lines[-1] else lines[:-1]
    return [*lines, "", "Not covered:", "", *(f"- {safe(text)}" for text in preview["not_covered"])]


def _rehearsal(item: dict | None) -> str:
    if not item:
        return "none on record"
    return (f"{item['as_expected']} of {item['submissions']} as expected, {safe(item['date'])}, Roomkit {safe(item['roomkit'][:7])}"
            + ("" if item["current"] else ", **for another revision**"))


def _commit(sha: str | None, url: str | None) -> str:
    return link(sha[:7], url) if sha else "none"


def _count(pulls: dict) -> str:
    if pulls["count"] is None:
        return "unknown"
    return f"at least {pulls['count']}" if pulls["count_is_lower_bound"] else str(pulls["count"])


def _workflow(workflow: dict) -> str:
    line = f"- {link(workflow['path'], workflow['run_url'])}: **{workflow['status']}**. {safe(workflow['reason'])}"
    if workflow["run_url"]:
        line += f" Event {safe(workflow['event'])}, attempt {workflow['attempt']}, commit {workflow['checked_sha'][:7]}."
    if previous := workflow.get("previous_success"):
        line += f" Last success, for history only: {link(previous['sha'][:7], previous['run_url'])}."
    return line


def _section(repository: dict) -> list[str]:
    identity, verification, attention = repository["identity"], repository["verification"], repository["attention"]
    lines = [
        f"## {safe(identity['slug'])}", "",
        f"Next step ({attention['severity']}): {safe(attention['action'])}"
        + (f" {link('Evidence', attention['url'])}" if attention["url"] else ""), "",
        f"Tests of {safe(identity['default_branch'] or 'the default branch')}: **{verification['status']}**. "
        f"{safe(verification['reason'])}",
    ]
    if verification["workflows"]:
        lines += ["", *map(_workflow, verification["workflows"])]
    if verification["supplementary"]:
        lines += ["", "Other workflows, which don't count as tests:", "", *map(_workflow, verification["supplementary"])]
    if repository["pull_requests"]["items"]:
        lines += ["", "| Pull request | Title | Draft | Commit | Its own checks |", "|---|---|---|---|---|"]
        for pull in repository["pull_requests"]["items"]:
            runs = [link("run", w["run_url"]) for w in pull["checks"]["workflows"] if w["run_url"]]
            lines.append("| " + " | ".join([
                link(f"#{pull['number']}", pull["url"]), safe(pull["title"]), "yes" if pull["draft"] else "no",
                pull["head_sha"][:7], " ".join([pull["checks"]["status"], *runs]),
            ]) + " |")

    release, compatibility = repository["release"], repository["compatibility"]
    shown = link(release["tag"], release["url"]) if release["tag"] else release["status"]
    lines += ["", f"- Latest release: {shown}{' (prerelease)' if release['prerelease'] else ''}"]
    skills = [f"{safe(skill['path'])} ({skill['status']})" for skill in repository["skills"]]
    lines.append(f"- Skills: {', '.join(skills) or 'none in the inventory'}")
    row = f", row {safe(compatibility['evidence'])}" if compatibility["evidence"] else ""
    if compatibility["status"] == "unverified" and row:
        moved = compatibility["moved_since"]
        row += f" worked with {compatibility['last_verified_sha'][:7]}, and " + (
            f"{safe(' and '.join(moved))} {'has' if len(moved) == 1 else 'have'} moved since" if moved
            else "nobody could read whether anything moved since")
    lines.append(f"- Compatibility of this commit: {compatibility['status']}{row}")
    lines += [f"- Gap: {safe(gap['request'])}: {safe(gap['reason'])}" for gap in repository["gaps"]]
    return lines


def remove(folder: Path, names: tuple[str, ...] = FILES) -> None:
    """Takes away an older report, so that nobody reads it as the result of a run that crashed."""
    for name in names:
        (folder / name).unlink(missing_ok=True)


def write(report: dict, folder: Path) -> None:
    write_files(folder, dict(zip(FILES, (to_json(report), to_markdown(report)), strict=True)))


def write_files(folder: Path, texts: dict[str, str]) -> None:
    """All of them or none, so that no half of a report is left."""
    folder.mkdir(parents=True, exist_ok=True)
    waiting = []
    try:
        for name, text in texts.items():
            handle, temporary = tempfile.mkstemp(dir=folder, prefix=f".{name}.")
            waiting.append((Path(temporary), folder / name))
            with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as file:
                file.write(text)
            Path(temporary).chmod(0o644)
        for temporary, target in waiting:
            temporary.replace(target)
    finally:
        for temporary, _ in waiting:
            temporary.unlink(missing_ok=True)
