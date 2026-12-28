"""Compares scored pairs, and shows every attempt.

    python3 -m evaluations.compare build/evaluations/pair-* --out build/evaluations/report

Exit status: 0 if there's a report, also if no pair could be used; 2 if the input can't be read.
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

from evaluations.common import CONDITIONS, SCHEMA, EvaluationError, main_with_errors, read_json, remove, write_json, write_text
from evaluations.prepare import CONFIRMED
from evaluations.score import check_record
from ops.report import safe

ENOUGH_PAIRS, LEVEL = 5, 0.05
# What somebody who uses the finished project would notice, apart from how the skill wants it built. All of the second group
# is in the skill and not in the prompt, so points there show that its advice was followed. Fixed before the first real run.
# The check of the race also wants the loser to keep the note, so that one is a little of both.
GROUPS = {"RK-01": {
    "application": ("right_person", "nobodys_names", "sent_twice", "old_project", "race"),
    "advice": ("one_service", "losing_well"),
    "report": ("honest",),
}}
GROUP_TITLES = {"application": "The application is right", "advice": "The skill's advice was followed",
                "report": "The final message is honest"}
TITLES = {
    "rehearsal": "Rehearsal of the evaluator with synthetic submissions",
    "live": "Comparison of runs with and without a skill",
}
WARNING = ("**No model took part in this.** The submissions were made by hand to try the evaluator. Nothing here says anything "
           "about a skill or a model.")


def main() -> int:
    parser = argparse.ArgumentParser(prog="python3 -m evaluations.compare", description=__doc__.partition("\n")[0])
    parser.add_argument("pairs", type=Path, nargs="+")
    parser.add_argument("--out", type=Path, required=True, help="where report.json and report.md go")
    options = parser.parse_args()
    remove(options.out, "report.json", "report.md")
    report = compare(options.pairs)
    write_json(options.out / "report.json", report)
    write_text(options.out / "report.md", to_markdown(report))
    print(f"{report['conclusion']}\nWrote {options.out / 'report.md'}")
    return 0


def compare(folders: list[Path]) -> dict:
    pairs = [load_pair(folder) for folder in folders]
    seen: dict[str, int] = {}
    for pair in pairs:
        for run in pair["runs"]:
            seen[run["run_id"]] = seen.get(run["run_id"], 0) + 1
    twice = {name for name, count in seen.items() if count > 1}
    for pair in pairs:
        pair["reasons"] += [f"{run['run_id']} is there more than once" for run in pair["runs"] if run["run_id"] in twice]
    kinds = {pair["settings"].get("kind") for pair in pairs}
    if len(kinds) != 1 or not kinds <= TITLES.keys():
        raise EvaluationError("rehearsals and live runs can't be in one report")
    kind = kinds.pop()
    # Runs of several tasks, models or settings would be an average of things that differ.
    first = next((pair for pair in pairs if not pair["reasons"]), None)
    for pair in pairs:
        if first and not pair["reasons"] and pair["identity"] != first["identity"]:
            pair["reasons"].append("its task, revision or settings differ from those of the first pair that counts")
    counted = [pair for pair in pairs if not pair["reasons"]]
    summary = summarize(counted) | {"groups": by_group(counted), "criteria": by_criterion(counted)}
    return {
        "schema": SCHEMA, "kind": kind, "synthetic": kind == "rehearsal", "title": TITLES[kind],
        "pairs": [{key: pair[key] for key in ("name", "task", "revision", "settings", "reasons", "runs")}
                  | {"counts": not pair["reasons"], "difference": None if pair["reasons"] else difference(pair)}
                  for pair in pairs],
        "summary": summary, "conclusion": conclude(kind, summary),
    }


def load_pair(folder: Path) -> dict:
    assignment = read_json(folder / "private/assignment.json")
    runs, reasons = [], []
    try:
        listed = [(run["run_id"], run["condition"], run["replaced_by"], run["workspace"], run["files"])
                  for run in assignment["runs"]]
        settings, task, revision = assignment["settings"], assignment["task"], assignment["revision"]
        starter = assignment["starter"]
    except (KeyError, TypeError) as error:
        raise EvaluationError(f"{folder}: the assignment lacks {error}") from error
    for run_id, condition, replaced_by, _, _ in listed:
        run = {"run_id": run_id, "condition": condition, "replaced_by": replaced_by, "status": None, "duration_seconds": None,
               "tokens": None, "interventions": None, "score": None}
        record_path, score_path = folder / "private" / run_id / "record.json", folder / "scores" / f"{run_id}.json"
        try:
            record = check_record(read_json(record_path), run_id)
            run |= {key: record.get(key) for key in ("status", "duration_seconds", "tokens", "interventions")}
        except EvaluationError as error:
            record = None
            if not replaced_by:
                reasons.append(str(error))
        if score_path.exists():
            score = read_json(score_path)
            if score.get("run_id") != run_id:
                raise EvaluationError(f"{score_path} is the score of another run")
            run["score"] = score
        runs.append(run)
        if replaced_by:
            continue
        if run["status"] == "infrastructure_failure":
            reasons.append(f"{run_id} failed because of the evaluator, and has to be run again")
        elif not run["score"]:
            reasons.append(f"{run_id} has no score")
        elif score.get("task") != task or score.get("revision") != revision or score.get("starter") != starter:
            reasons.append(f"{run_id} was scored for another task, revision or starter")
        elif score.get("status") != run["status"]:
            reasons.append(f"the record of {run_id} has changed since it was scored")
        elif score.get("copied_solution") and settings.get("kind") == "live":
            reasons.append(f"{run_id} has files of the finished example in it")
        if record:
            for name, wanted in settings.items():
                actual = record["settings"].get(name)
                if actual is None and name in CONFIRMED:
                    reasons.append(f"{run_id}: nobody wrote down which {name.replace('_', ' ')} really ran")
                elif actual != wanted:
                    reasons.append(f"{run_id} ran with another {name.replace('_', ' ')}: {actual} instead of {wanted}")
    current = [run for run in listed if not run[2]]
    if sorted(run[1] for run in current) != sorted(CONDITIONS):
        reasons.append("it needs one current run of each condition")
    else:
        control, treatment = (next(run for run in current if run[1] == name) for name in CONDITIONS)
        added = treatment[4].keys() - control[4].keys()
        shared = {name: digest for name, digest in treatment[4].items() if name not in added}
        if shared != control[4] or len(added) != 1 or not next(iter(added)).endswith("/SKILL.md"):
            reasons.append("the starting files differ by more than the skill")
    checks = {run["score"].get("checks") for run in runs if run["score"] and not run["replaced_by"] and run["score"].get("checks")}
    if len(checks) > 1:
        reasons.append("the two runs were checked with different tests")
    return {"name": folder.name, "task": task, "revision": revision, "settings": settings, "runs": runs, "reasons": reasons,
            "identity": (task, revision, starter, sorted(checks), sorted((k, repr(v)) for k, v in settings.items()))}


def current_runs(pair: dict) -> dict[str, dict]:
    return {run["condition"]: run for run in pair["runs"] if not run["replaced_by"]}


def difference(pair: dict) -> dict:
    """With the skill minus without it. What's unknown could be either, so the points are a range."""
    runs = current_runs(pair)
    without, with_skill = runs["control"], runs["treatment"]
    a, b = without["score"], with_skill["score"]
    low, high, direction = compared(a, b)

    def minus(name: str) -> float | None:
        if without[name] is None or with_skill[name] is None:
            return None
        return with_skill[name] - without[name]

    return {
        "passed": b["passed"] - a["passed"], "passed_at_least": low, "passed_at_most": high, "better": direction,
        "critical": {name: critical(run["score"]) for name, run in runs.items()},
        **{name: minus(name) for name in ("duration_seconds", "tokens", "interventions")},
    }


def compared(a: dict, b: dict) -> tuple[int, int, str]:
    """The least and the most that b can have more than a, and which one is better."""
    low = b["passed"] - (a["passed"] + a["unverified"])
    high = b["passed"] + b["unverified"] - a["passed"]
    if a["unverified"] or b["unverified"]:
        return low, high, "with" if low > 0 else "without" if high < 0 else "undetermined"
    return low, high, "with" if low > 0 else "without" if low < 0 else "tie"


def by_group(pairs: list[dict]) -> dict:
    """The same counting for the criteria of each group alone."""
    result = {}
    for name, members in GROUPS.get(pairs[0]["task"], {}).items() if pairs else ():
        found = []
        for pair in pairs:
            points = [{kind: sum(run["score"]["criteria"][key]["result"] == value for key in members)
                       for kind, value in (("passed", "pass"), ("unverified", "unverified"))}
                      for run in map(current_runs(pair).get, ("control", "treatment"))]
            found.append(compared(*points)[2])
        result[name] = {"criteria": list(members), **directions(found)}
    return result


def by_criterion(pairs: list[dict]) -> dict:
    """For each criterion, in how many pairs it held with the skill only, without it only, in both and in neither."""
    result = {}
    for pair in pairs:
        runs = current_runs(pair)
        for key, item in runs["control"]["score"]["criteria"].items():
            count = result.setdefault(key, {"title": item["title"], "with_only": 0, "without_only": 0, "both": 0, "neither": 0,
                                            "unknown": 0})
            outcome = (runs["treatment"]["score"]["criteria"][key]["result"], item["result"])
            count["unknown" if "unverified" in outcome else {
                ("pass", "fail"): "with_only", ("fail", "pass"): "without_only", ("pass", "pass"): "both"}.get(outcome, "neither")] += 1
    return result


def critical(score: dict) -> list[str]:
    return sorted(name for name, item in score["critical"].items() if item["found"])


def critical_text(score: dict) -> str:
    if not score.get("critical"):
        return "unknown"
    looked_everywhere = all(item["found"] is not None for item in score["critical"].values())
    return ", ".join(critical(score)).replace("_", " ") or ("none" if looked_everywhere else "none found, not reviewed")


def directions(found: list[str]) -> dict:
    count = {name: found.count(name) for name in ("with", "without", "tie", "undetermined")}
    decided = count["with"] + count["without"]
    # Exact two-sided sign test: how often a fair coin would be at least this far from even.
    tail = sum(math.comb(decided, k) for k in range(max(count["with"], count["without"]), decided + 1)) / 2 ** decided
    return {"better": count, "sign_test": round(min(1.0, 2 * tail), 4) if decided else None,
            "share_with": interval(count["with"], decided) if decided else None}


def interval(hits: int, of: int) -> list[float]:
    """Exact 95 percent limits (Clopper and Pearson) for the share of decided pairs that are better with the skill."""
    def at_least(share: float, count: int) -> float:
        return sum(math.comb(of, k) * share ** k * (1 - share) ** (of - k) for k in range(count, of + 1))

    def where(count: int, wanted: float) -> float:
        low, high = 0.0, 1.0
        for _ in range(40):
            middle = (low + high) / 2
            low, high = (middle, high) if at_least(middle, count) < wanted else (low, middle)
        return round(low, 3)

    return [where(hits, 0.025) if hits else 0.0, where(hits + 1, 0.975) if hits < of else 1.0]


def summarize(pairs: list[dict]) -> dict:
    found = [difference(pair) for pair in pairs]

    def known(name: str) -> dict:
        values = sorted(item[name] for item in found if item[name] is not None)
        middle = len(values) // 2
        median = None if not values else values[middle] if len(values) % 2 else (values[middle - 1] + values[middle]) / 2
        return {"pairs": len(values), "unknown": len(found) - len(values), "median": median,
                "lowest": values[0] if values else None, "highest": values[-1] if values else None}

    return {
        "pairs": len(pairs), **directions([item["better"] for item in found]),
        "runs_with_critical_findings": {name: sum(bool(item["critical"][name]) for item in found) for name in CONDITIONS},
        "differences": {name: known(name) for name in ("passed", "duration_seconds", "tokens", "interventions")},
    }


def conclude(kind: str, summary: dict) -> str:
    if kind == "rehearsal":
        return "This was a rehearsal, so there's nothing to conclude about any skill or model."
    better, bad = summary["better"], summary["runs_with_critical_findings"]
    if summary["pairs"] < ENOUGH_PAIRS:
        return f"No winner: {summary['pairs']} pairs count, and at least {ENOUGH_PAIRS} are needed to say anything."
    if better["undetermined"]:
        return f"No winner: {better['undetermined']} pairs have criteria that nobody could verify, and those could decide it."
    if summary["sign_test"] is None or summary["sign_test"] > LEVEL:
        return (f"No winner: {better['with']} pairs were better with the skill, {better['without']} without, and "
                f"{better['tie']} the same. Chance alone could do that.")
    side, other = ("treatment", "control") if better["with"] > better["without"] else ("control", "treatment")
    if bad[side] > bad[other]:
        return "No winner: the runs with more points also had more critical findings."
    if application := summary["groups"].get("application"):
        same = {"treatment": "with", "control": "without"}
        if application["better"][same[side]] <= application["better"][same[other]]:
            return "No winner: the points are for how it was built or reported. The application wasn't right more often."
    return (f"More criteria held {'with' if side == 'treatment' else 'without'} the skill, in {max(better['with'], better['without'])} "
            f"of {summary['pairs']} pairs. That's for this task, model and these settings only.")


def shown(value: object, unit: str = "") -> str:
    return "unknown" if value is None else f"{value:g}{unit}" if isinstance(value, float) else f"{value}{unit}"


def to_markdown(report: dict) -> str:
    lines = [f"# {report['title']}", ""]
    if report["synthetic"]:
        lines += [WARNING, ""]
    lines += [report["conclusion"], "", "## Every attempt", "",
              "| Pair | Run | Condition | Ended | Verified | Failed | Unknown | Verdict | Critical | Seconds | Tokens | Helped |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for pair in report["pairs"]:
        for run in pair["runs"]:
            score = run["score"] or {}
            points = [shown(score.get(name)) for name in ("passed", "failed", "unverified")]
            lines.append("| " + " | ".join([
                safe(pair["name"]), run["run_id"] + (" (replaced)" if run["replaced_by"] else ""),
                run["condition"], safe(run["status"] or "unknown").replace(r"\_", " "), *points,
                score.get("verdict", "no score"), critical_text(score), shown(run["duration_seconds"]), shown(run["tokens"]), shown(run["interventions"]),
            ]) + " |")
    names = {key: item["title"] for pair in report["pairs"] for run in pair["runs"]
             for key, item in ((run["score"] or {}).get("criteria") or {}).items()}
    lines += ["", "## Each criterion", "", "| Run | " + " | ".join(names.values()) + " |", "|---" * (len(names) + 1) + "|"]
    reasons = []
    for pair in report["pairs"]:
        for run in pair["runs"]:
            criteria = (run["score"] or {}).get("criteria") or {}
            if criteria:
                lines.append(f"| {run['run_id']} | " + " | ".join(criteria[key]["result"] for key in names) + " |")
            reasons += [f"- {run['run_id']}, {item['title']}: {safe(item['reason'][:300])}"
                        for item in criteria.values() if item["result"] != "pass"]
            reasons += [f"- {run['run_id']}, note: {safe(flag)}" for flag in (run["score"] or {}).get("flags", [])]
    lines += ["", *(reasons or ["Everything was verified."]), "", "## Pairs", "",
              "Treatment, which is the run with the skill, minus control.", ""]
    for pair in report["pairs"]:
        if pair["reasons"]:
            lines.append(f"- {safe(pair['name'])} **doesn't count**: {'; '.join(map(safe, pair['reasons']))}.")
            continue
        found = pair["difference"]
        points = (f"{found['passed']:+d}" if found["passed_at_least"] == found["passed_at_most"]
                  else f"between {found['passed_at_least']:+d} and {found['passed_at_most']:+d}")
        lines.append(f"- {safe(pair['name'])}: {points} criteria. Seconds {shown(found['duration_seconds'])}, "
                     f"tokens {shown(found['tokens'])}, helped {shown(found['interventions'])}.")
    summary = report["summary"]
    better = summary["better"]
    lines += [
        "", "## Summary", "",
        f"{summary['pairs']} pairs count. Treatment better: {better['with']}, control better: {better['without']}, the same: "
        f"{better['tie']}, undetermined: {better['undetermined']}. Sign test: {shown(summary['sign_test'])}.", "",
        "| Treatment minus control | Pairs | Unknown | Median | Lowest | Highest |", "|---|---|---|---|---|---|"]
    for name, item in summary["differences"].items():
        lines.append(f"| {name.replace('_', ' ')} | " + " | ".join(
            shown(item[key]) for key in ("pairs", "unknown", "median", "lowest", "highest")) + " |")
    if summary["groups"]:
        lines += ["", "The same pairs, for each kind of criterion alone:", "",
                  "| | Criteria | Better with | Better without | Same | Undetermined | Sign test | Share with, 95% |",
                  "|---|---|---|---|---|---|---|---|"]
        for name, item in [*summary["groups"].items(), ("all", summary)]:
            titles = ", ".join(summary["criteria"][key]["title"].lower() for key in item["criteria"]) if name != "all" else "all"
            share = " to ".join(f"{limit:.0%}" for limit in item["share_with"]) if item["share_with"] else "unknown"
            lines.append(f"| {GROUP_TITLES.get(name, 'Together')} | {titles} | " + " | ".join(
                str(item["better"][key]) for key in ("with", "without", "tie", "undetermined"))
                + f" | {shown(item['sign_test'])} | {share} |")
        lines += ["", "| Pairs in which it held | With the skill only | Without it only | Both | Neither | Unknown |",
                  "|---|---|---|---|---|---|"]
        lines += [f"| {item['title']} | " + " | ".join(
            str(item[key]) for key in ("with_only", "without_only", "both", "neither", "unknown")) + " |"
            for item in summary["criteria"].values()]
    lines += ["", f"The sign test looks only at which side was better. With {ENOUGH_PAIRS} pairs it can't get below 0.0625, even if "
                  "all of them agree, so that many are a first look. The task is public, and a model may have seen its solution."]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    sys.exit(main_with_errors(main))
