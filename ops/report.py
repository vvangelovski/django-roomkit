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
    if downstream := report.get("downstream"):
        lines += ["", "## Downstream", "",
                  "A repository whose own tests pass can still be in a combination that doesn't work. "
                  f"Tried at {safe(downstream['observed_at'])} (UTC).", ""]
        lines += [f"- {safe(finding['channel'])}: **{safe(finding['status'])}**. {safe(finding['statement'])}"
                  for finding in downstream["findings"]]
    for repository in repositories:
        lines += ["", *_section(repository)]
    return "\n".join(lines) + "\n"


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
        row += (f" worked with {compatibility['last_verified_sha'][:7]}, and {safe(' and '.join(moved))} "
                f"{'has' if len(moved) == 1 else 'have'} moved since")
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
