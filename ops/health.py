"""Reports which repository needs attention, and why.

    python3 -m ops.health --fixture ops/fixtures/mixed --out build/fixture
    python3 -m ops.health --live --out build/live

Exit status: 0 if everything could be read, also if a test failed; 1 if something couldn't be read;
2 if the input or the configuration is invalid.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import sys
from pathlib import Path

from ops import report as reporting
from ops import transport
from ops.collect import collect
from ops.downstream import DownstreamError, load_findings
from ops.evidence import EvidenceError, load_evidence
from ops.inventory import InventoryError, load_inventory
from ops.preview import load_preview
from ops.studies import StudiesError, compatibility_history, load_studies, moved, open_questions

ROOT = Path(__file__).parent


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python3 -m ops.health", description=__doc__.partition("\n")[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--fixture", type=Path, metavar="FOLDER", help="use made-up responses; needs no network")
    mode.add_argument("--live", action="store_true", help="read GitHub; GITHUB_TOKEN is optional")
    parser.add_argument("--out", type=Path, required=True, metavar="FOLDER", help="where report.json and report.md go")
    parser.add_argument("--downstream", type=Path, metavar="FILE", help="add the findings of a downstream.json")
    parser.add_argument("--preview", type=Path, metavar="FILE", help="add the findings of a preview.json, apart from those")
    options = parser.parse_args(argv)

    try:
        # First, so that input that can't be read doesn't leave an older report that looks like the answer.
        reporting.remove(options.out)
        if options.fixture:
            source, observed_at = _fixture(options.fixture)
            projects = load_inventory(options.fixture / "inventory.toml")
            table = options.fixture / "evidence.toml"
            evidence = load_evidence(table) if table.exists() else []
            studies = load_studies(options.fixture / "evaluations")
        else:
            token = os.environ.get("GITHUB_TOKEN") or None
            # Without a token GitHub allows 60 requests an hour.
            source = transport.LiveTransport(token=token, max_requests=300 if token else 50)
            observed_at = datetime.datetime.now(datetime.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
            projects = load_inventory(ROOT / "inventory.toml")
            evidence = load_evidence(ROOT.parent / "compatibility/evidence.toml")
            studies = load_studies(ROOT.parent / "evaluations")
        findings = load_findings(options.downstream) if options.downstream else None
        report = collect(projects, source, observed_at, evidence)
        heads = {item["identity"]["slug"]: item["identity"]["head_sha"] for item in report["repositories"]}
        for finding in (findings or {}).get("findings", []):
            finding["moved_since"] = moved(finding, heads)
        if findings:
            report["downstream"] = findings
        if options.preview:
            report["preview"] = load_preview(options.preview, observed_at, evidence)
        report |= {"compatibility_rows": compatibility_history(evidence, heads), "studies": studies}
        report["open_questions"] = open_questions(report)
        reporting.write(report, options.out)
    except (InventoryError, EvidenceError, DownstreamError, StudiesError, transport.FixtureError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    for repository in report["repositories"]:
        attention = repository["attention"]
        print(f"{attention['severity']:<6} {repository['identity']['slug']}: {repository['verification']['status']}. "
              f"{_printable(attention['action'])}")
    for finding in report.get("downstream", {}).get("findings", []):
        print(f"downstream {_printable(finding['channel'])}: {_printable(finding['status'])}")
    for finding in report.get("preview", {}).get("findings", []):
        print(f"preview {_printable(finding['name'])}: {_printable(finding['status'])}")
    for study in report["studies"]:
        print(f"evaluation {_printable(study['id'])}: {study['pairs_reviewed']} real pairs reviewed")
    print(f"Wrote {options.out / 'report.json'} and {options.out / 'report.md'}")
    if not report["complete"]:
        print("Some evidence couldn't be read. The report lists the gaps.", file=sys.stderr)
        return 1
    return 0


def _printable(text: str) -> str:
    return "".join(c if c.isprintable() else " " for c in text)


def _fixture(folder: Path) -> tuple[transport.FixtureTransport, str]:
    try:
        data = json.loads((folder / "responses.json").read_text(encoding="utf-8"))
    except ValueError as error:
        raise transport.FixtureError(f"{folder}/responses.json isn't valid JSON: {error}") from error
    source = transport.FixtureTransport(data)
    if not isinstance(data.get("observed_at"), str):
        raise transport.FixtureError("the fixture needs observed_at, a fixed time")
    return source, data["observed_at"]


if __name__ == "__main__":
    sys.exit(main())
