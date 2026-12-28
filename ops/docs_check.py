"""Checks what can be checked in the documents: skills, local links, our own commands, and rules against their tests.

    python3 -m ops.docs_check
"""

from __future__ import annotations

import ast
import re
import sys
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import unquote

from ops.evidence import EvidenceError, load_evidence

ROOT = Path(__file__).resolve().parents[1]
SKIPPED = {".git", ".venv", "build", "node_modules", ".superpowers"}
LINK = re.compile(r"\]\(<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\)")
RULE_ID = re.compile(r"[A-Z]{2,}-\d{2,}")
# Our own scripts and modules. A command that somebody is told to run has to be there.
COMMAND = re.compile(r"python3?(?:\.\d+)? (?:-m ((?:ops|evaluations)\.\w+)|((?:compatibility|evaluations|ops)/[\w/.-]+\.py))")
TEST_NAME = re.compile(r"`([\w.]+)`")


def check(root: Path) -> list[str]:
    problems = [f"{folder.relative_to(root)}: {problem}" for folder, problem in _skills(root)]
    for path in sorted(root.rglob("*.md")):
        if SKIPPED.isdisjoint(path.relative_to(root).parts):
            text = path.read_text(encoding="utf-8")
            problems += [f"{path.relative_to(root)}: {problem}" for problem in (
                *_links(root, path, text), *_commands(root, text), *_rules(path, text))]
    return problems + [f"compatibility: {problem}" for problem in _evidence(root)]


def _skills(root: Path) -> Iterator[tuple[Path, str]]:
    for folder in sorted(path for path in root.glob("skills/*") if path.is_dir()):
        path = folder / "SKILL.md"
        if not path.exists():
            yield folder, "has no SKILL.md"
            continue
        front = re.match(r"---\n(.*?)\n---\n", path.read_text(encoding="utf-8"), re.DOTALL)
        if not front:
            yield folder, "SKILL.md doesn't begin with front matter"
            continue
        fields = dict(re.findall(r"^(\w+):[ ]*(.*)$", front[1], re.MULTILINE))
        if fields.get("name") != folder.name:
            yield folder, f"the name {fields.get('name')!r} isn't that of the folder"
        if not 0 < len(fields.get("description", "")) <= 1024:
            yield folder, "the description has to have 1 to 1024 characters"


def _links(root: Path, path: Path, text: str) -> Iterator[str]:
    prose = re.sub(r"^```.*?^```|`[^`\n]*`", "", text, flags=re.DOTALL | re.MULTILINE)
    for target in LINK.findall(prose):
        name = unquote(target.partition("#")[0])
        if not name or re.match(r"[a-z]+:", name):
            continue
        found = (path.parent / name).resolve()
        if not found.exists() or not found.is_relative_to(root.resolve()):
            yield f"a link to {target}, which isn't there"


def _commands(root: Path, text: str) -> Iterator[str]:
    for module, script in COMMAND.findall(text):
        name = script or f"{module.replace('.', '/')}.py"
        if not (root / name).exists():
            yield f"a command with {module or script}, which isn't there"


def _table(text: str, heading: str) -> list[list[str]] | None:
    """The rows of the table under a heading, if they begin with the ID of a rule."""
    section = re.search(rf"^## {heading}\n(.*?)(?=^## |\Z)", text, re.DOTALL | re.MULTILINE)
    if not section:
        return None
    rows = [[cell.strip() for cell in line.strip().strip("|").split("|")]
            for line in section[1].splitlines() if line.startswith("|")]
    return [row for row in rows if RULE_ID.fullmatch(row[0])]


def _rules(path: Path, text: str) -> Iterator[str]:
    rules, traced = _table(text, "Rules"), _table(text, "Traceability")
    if rules is None or traced is None:
        return
    stated, followed = [row[0] for row in rules], [row[0] for row in traced]
    for name in sorted({*stated, *followed}):
        if stated.count(name) != 1 or followed.count(name) != 1:
            yield f"{name} has to be once under Rules and once under Traceability"
    for row in traced:
        name, status, tests = (*row, "", "")[:3]
        if status not in {"tested", "planned"}:
            yield f"{name}: the status is tested or planned, not {status!r}"
        if status != "tested":
            continue
        dotted = TEST_NAME.findall(tests)
        if not dotted:
            yield f"{name} is tested, but names no test"
        for test in dotted:
            if name.lower().replace("-", "_") not in test:
                yield f"{test} doesn't have {name.lower().replace('-', '_')} in its name"
            elif not _test_exists(path.parent, test):
                yield f"{name}: there is no test {test}"


def _test_exists(folder: Path, dotted: str) -> bool:
    *module, class_name, method = dotted.split(".")
    path = folder.joinpath(*module).with_suffix(".py")
    if not module or not path.exists():
        return False
    return any(
        isinstance(node, ast.ClassDef) and node.name == class_name
        and any(isinstance(item, ast.FunctionDef) and item.name == method for item in node.body)
        for node in ast.parse(path.read_text(encoding="utf-8")).body
    )


def _evidence(root: Path) -> Iterator[str]:
    path = root / "compatibility/evidence.toml"
    if not path.exists():
        return
    try:
        rows = load_evidence(path)
    except EvidenceError as error:
        yield str(error)
        return
    for row in rows:
        if not (root / row["evidence"]).exists():
            yield f"{row['id']}: {row['evidence']} isn't there"


if __name__ == "__main__":
    found = check(ROOT)
    print("\n".join(found) or "The documents are consistent.")
    sys.exit(bool(found))
