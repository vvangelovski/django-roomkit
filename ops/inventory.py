"""Reads and checks the inventory of projects."""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

SLUG = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_][A-Za-z0-9._-]*")
WORKFLOW = re.compile(r"\.github/workflows/[A-Za-z0-9._-]+\.ya?ml")
FILE = re.compile(r"[A-Za-z0-9._-]+(/[A-Za-z0-9._-]+)*")

REQUIRED = {"slug", "test_workflows", "skill_paths"}
OPTIONAL = {"supplementary_workflows"}


class InventoryError(ValueError):
    """The inventory can't be used as it is."""


@dataclass(frozen=True)
class Project:
    slug: str
    test_workflows: tuple[str, ...]
    supplementary_workflows: tuple[str, ...] = ()
    skill_paths: tuple[str, ...] = ()


def load_inventory(path: Path) -> list[Project]:
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as error:
        raise InventoryError(f"{path} can't be read: {error}") from error
    except tomllib.TOMLDecodeError as error:
        raise InventoryError(f"{path} isn't valid TOML: {error}") from error

    entries = data.get("projects")
    if not isinstance(entries, list) or not entries:
        raise InventoryError(f"{path} has no projects")
    projects = [_project(entry) for entry in entries]
    slugs = [project.slug.lower() for project in projects]
    for slug in slugs:
        if slugs.count(slug) > 1:
            raise InventoryError(f"{slug} is listed twice")
    return projects


def _project(entry: object) -> Project:
    if not isinstance(entry, dict):
        raise InventoryError("each entry of projects has to be a table")
    slug = entry.get("slug")
    if not isinstance(slug, str) or not SLUG.fullmatch(slug):
        raise InventoryError(f"slug has to be owner/name, not {slug!r}")
    if unknown := entry.keys() - REQUIRED - OPTIONAL:
        raise InventoryError(f"{slug}: unknown keys: {', '.join(sorted(unknown))}")
    if missing := REQUIRED - entry.keys():
        raise InventoryError(f"{slug}: {', '.join(sorted(missing))} is missing; use [] if there is none")

    tests = _paths(entry, "test_workflows", WORKFLOW)
    supplementary = _paths(entry, "supplementary_workflows", WORKFLOW)
    if both := set(tests) & set(supplementary):
        raise InventoryError(f"{slug}: {', '.join(sorted(both))} is in both workflow lists")
    return Project(slug, tests, supplementary, _paths(entry, "skill_paths", FILE))


def _paths(entry: dict, key: str, pattern: re.Pattern) -> tuple[str, ...]:
    values = entry.get(key, [])
    valid = isinstance(values, list) and all(
        isinstance(value, str) and pattern.fullmatch(value) and ".." not in value.split("/") for value in values
    )
    if not valid or len(set(values)) != len(values):
        raise InventoryError(f"{entry['slug']}: {key} has to be a list of different paths in the repository")
    return tuple(values)
