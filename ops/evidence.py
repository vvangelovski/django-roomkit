"""Reads the compatibility table."""

from __future__ import annotations

import datetime
import tomllib
from pathlib import Path

from ops.classify import SHA
from ops.inventory import SLUG

STATUSES = {"planned", "example-verified", "integration-verified", "device-verified", "blocked"}
REQUIRED = {
    "id", "roomkit_commit", "status", "date", "summary", "scenarios", "python", "django", "database", "packages", "revisions",
    "command", "evidence", "limitations",
}
OPTIONAL = {"platform"}


class EvidenceError(ValueError):
    """The table can't be used as it is."""


def load_evidence(path: Path) -> list[dict]:
    try:
        rows = tomllib.loads(path.read_text(encoding="utf-8")).get("rows", [])
    except (OSError, ValueError) as error:
        raise EvidenceError(f"{path} can't be read: {error}") from error
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise EvidenceError("rows has to be a list of tables")
    for row in rows:
        _check(row)
    ids = [row["id"] for row in rows]
    if len(set(ids)) != len(ids):
        raise EvidenceError("two rows have the same id")
    return [{**row, "date": row["date"].isoformat()} for row in rows]


def _check(row: dict) -> None:
    name = row.get("id", "a row without id")
    if missing := REQUIRED - row.keys():
        raise EvidenceError(f"{name}: {', '.join(sorted(missing))} is missing")
    if unknown := row.keys() - REQUIRED - OPTIONAL:
        raise EvidenceError(f"{name}: unknown keys: {', '.join(sorted(unknown))}")
    if row["status"] not in STATUSES:
        raise EvidenceError(f"{name}: status has to be one of {', '.join(sorted(STATUSES))}")
    if type(row["date"]) is not datetime.date:
        raise EvidenceError(f"{name}: date has to be a date")
    if not row["limitations"]:
        raise EvidenceError(f"{name}: say what wasn't tested, in limitations")
    if not isinstance(row["roomkit_commit"], str) or not SHA.fullmatch(row["roomkit_commit"]):
        raise EvidenceError(f"{name}: roomkit_commit has to be a full SHA")
    revisions = row["revisions"]
    if not isinstance(revisions, dict) or not all(
        SLUG.fullmatch(slug) and isinstance(sha, str) and SHA.fullmatch(sha) for slug, sha in revisions.items()
    ):
        raise EvidenceError(f"{name}: revisions has to map owner/name to a full SHA")
