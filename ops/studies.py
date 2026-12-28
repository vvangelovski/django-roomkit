"""What is known about whether a skill helps, and which combinations of packages were tried. It reads files, and runs nothing.

Real results are in evaluations/results, one folder for each report. Those that were made up to try the evaluator are in
evaluations/example-*, and never count as a pair.
"""

from __future__ import annotations

import json
import tomllib
from pathlib import Path

# As many as the pilot needs before anybody reads its result.
ENOUGH_PAIRS = 5
SLUGS = {"frontroom": "vvangelovski/frontroom", "backroom": "vvangelovski/django-backroom"}
UNEXPECTED = (OSError, ValueError, KeyError, TypeError, AttributeError)


class StudiesError(ValueError):
    """The results can't be used as they are."""


def load_studies(folder: Path) -> list[dict]:
    """For each task, how many real pairs there are, and how its last rehearsal went."""
    pairs, rehearsals = _real_pairs(folder), _rehearsals(folder)
    studies = []
    for path in sorted(folder.glob("tasks/*/task.toml")):
        try:
            task = tomllib.loads(path.read_text(encoding="utf-8"))
            name, revision, skill = str(task["id"]), int(task["revision"]), task.get("skill", {}).get("name")
        except UNEXPECTED as error:
            raise StudiesError(f"{path} can't be used: {error}") from error
        of_task = [pair for (owner, *_), pair in pairs.items() if owner == name]
        now = [pair for pair in of_task if pair["revision"] == revision]
        rehearsal = rehearsals.get(name)
        studies.append({
            "id": name, "revision": revision, "skill": skill,
            "pairs": len(now), "pairs_valid": sum(pair["valid"] for pair in now),
            "pairs_reviewed": sum(pair["valid"] and pair["reviewed"] for pair in now),
            "pairs_of_other_revisions": len(of_task) - len(now),
            "rehearsal": rehearsal and {**rehearsal, "current": rehearsal["revision"] == revision},
        })
    return studies


def _real_pairs(folder: Path) -> dict[tuple, dict]:
    """By the runs in them, so that a pair in two reports counts once."""
    found = {}
    for path in sorted(folder.glob("results/*/report.json")):
        try:
            report = json.loads(path.read_text(encoding="utf-8"))
            if report["kind"] != "live":
                raise StudiesError(f"{path} isn't about real runs. Those that were made up belong in evaluations/example-*")
            for pair in report["pairs"]:
                runs = [run for run in pair["runs"] if not run["replaced_by"]]
                key = (str(pair["task"]), *sorted(str(run["run_id"]) for run in runs))
                new = {"revision": int(pair["revision"]), "valid": pair["counts"] is True,
                       "reviewed": bool(runs) and all((run["score"] or {}).get("reviewer") for run in runs)}
                old = found.get(key, new)
                if old["revision"] != new["revision"]:
                    raise StudiesError(f"{path} has another revision for a pair than an earlier report")
                # A report that found something wrong with a pair isn't overruled by one that didn't.
                found[key] = new | {"valid": old["valid"] and new["valid"], "reviewed": old["reviewed"] or new["reviewed"]}
        except StudiesError:
            raise
        except UNEXPECTED as error:
            raise StudiesError(f"{path} can't be used: {error!r}") from error
    return found


def _rehearsals(folder: Path) -> dict[str, dict]:
    found = {}
    for path in sorted(folder.glob("example-*/rehearsal.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if data["synthetic"] is not True:
                raise StudiesError(f"{path} has to say that it's synthetic")
            found[str(data["task"])] = {
                "date": str(data["date"]), "revision": int(data["revision"]), "roomkit": str(data["roomkit"]),
                "submissions": len(data["submissions"]),
                "as_expected": sum(item["as_expected"] is True for item in data["submissions"])}
        except StudiesError:
            raise
        except UNEXPECTED as error:
            raise StudiesError(f"{path} can't be used: {error!r}") from error
    return found


def compatibility_history(rows: list[dict], heads: dict[str, str | None]) -> list[dict]:
    """Newest first. A row is current only if everything that it names by commit is still the head. None if nobody can tell."""
    def current(revisions: dict[str, str]) -> bool | None:
        known = [heads[name] == sha for name, sha in revisions.items() if heads.get(name)]
        return False if not all(known) else True if revisions and len(known) == len(revisions) else None

    return [{key: row[key] for key in ("id", "date", "status", "summary", "database", "roomkit_commit", "revisions")}
            | {"current": current(row["revisions"])}
            for row in sorted(rows, key=lambda row: (row["date"], row["id"]), reverse=True)]


def moved(finding: dict, heads: dict[str, str | None]) -> list[str] | None:
    """Which packages have a newer commit than the one that was tried from the development branches. None if nobody can tell."""
    if finding["channel"] != "development" or not finding["packages"]:
        return []
    names = [name for name in SLUGS if len(finding["packages"].get(name, "")) == 40]
    if any(heads.get(SLUGS[name]) is None for name in names):
        return None
    return [name for name in names if heads[SLUGS[name]] != finding["packages"][name]]


def open_questions(report: dict) -> list[str]:
    questions = []
    downstream = report.get("downstream")
    if not downstream:
        questions.append("Whether today's packages work together. No downstream report was given to this one.")
    for finding in (downstream or {}).get("findings", []):
        if finding["status"] in ("inconclusive", "unknown", "unavailable"):
            questions.append(f"Whether the combination {finding['channel']} works: {finding['status']}.")
        elif finding["status"] == "incompatible" and not any(item["complete"] for item in finding["recoveries"]):
            questions.append(f"How to recover from {finding['channel']}. No way back was verified.")
        if finding["moved_since"] is None:
            questions.append(f"Whether the branches moved since {finding['channel']} was tried. This report didn't read them.")
        elif finding["moved_since"]:
            questions.append(f"Whether {finding['channel']} still behaves so. {' and '.join(finding['moved_since'])} moved since.")
    preview = report.get("preview")
    if not preview:
        questions.append("Whether they'd work with the next Django, before it's released. No preview was given to this report.")
    for finding in (preview or {}).get("findings", []):
        what = f"the {finding['name']} combination with Django {preview['series']}"
        if finding["status"] == "blocked":
            questions.append(f"How {what} behaves. It can't be installed.")
        elif finding["status"] not in ("works", "regression"):
            questions.append(f"Whether {what} works: {finding['status']}.")
    if preview and preview["stale"]:
        questions.append(f"Whether the preview of Django {preview['series']} still holds. {' '.join(preview['stale'])}")
    for study in report["studies"]:
        name = f"{study['id']}, revision {study['revision']}" if "revision" in study else study["id"]
        if study["skill"] and study["pairs_reviewed"] < ENOUGH_PAIRS:
            questions.append(f"Whether {study['skill']} helps. {name} has {study['pairs_reviewed']} of {ENOUGH_PAIRS} valid pairs "
                             "with an independent review.")
        rehearsal = study["rehearsal"]
        if not rehearsal:
            questions.append(f"Whether the evaluator of {name} works. No rehearsal is on record.")
        elif not rehearsal["current"] or rehearsal["as_expected"] != rehearsal["submissions"]:
            questions.append(f"Whether the evaluator of {name} works. Its last rehearsal failed or was for another revision.")
    return questions
