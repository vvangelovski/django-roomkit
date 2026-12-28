"""One suggested action for each repository, from what was observed."""

from __future__ import annotations


def attention(report: dict) -> dict:
    """The first of these that applies. It suggests, and never does anything."""

    def act(severity: str, action: str, url: str | None = None) -> dict:
        return {"severity": severity, "action": action, "url": url}

    identity, verification = report["identity"], report["verification"]
    branch = identity["default_branch"] or "the default branch"
    pulls = report["pull_requests"]["items"]

    for workflow in verification["workflows"]:
        if workflow["status"] == "failed":
            return act("high", f"Fix {_name(workflow)} on {branch}: {workflow['reason']}", workflow["run_url"])

    if report["gaps"]:
        gap = report["gaps"][0]
        return act("medium", f"Collect again, because the evidence is incomplete. {gap['request']}: {gap['reason']}.")

    if verification["status"] == "unknown":
        details = [w for w in verification["workflows"] if w["status"] == "unknown"]
        reason = f"{_name(details[0])}: {details[0]['reason']}" if details else verification["reason"]
        green = next((pull for pull in pulls if pull["checks"]["status"] == "passed"), None)
        if green:
            return act("medium", f"Review pull request #{green['number']}, whose own checks passed. "
                                 f"{branch} has no test evidence. {reason}", green["url"])
        return act("medium", f"Get test evidence for the head of {branch}. {reason}", identity["commit_url"])

    for workflow in verification["supplementary"]:
        if workflow["status"] == "failed":
            return act("medium", f"Look at {_name(workflow)}, which isn't a test workflow: {workflow['reason']}",
                       workflow["run_url"])

    if report["compatibility"]["status"] == "blocked":
        return act("medium", f"Look at {report['compatibility']['evidence']} in the compatibility table: "
                             "this commit is part of a combination that doesn't work.")

    for skill in report["skills"]:
        if skill["status"] == "missing":
            return act("medium", f"Find out where {skill['path']} went, and update the inventory.")

    if verification["status"] == "pending":
        return act("low", f"Wait for the tests of {branch}, and collect again.")

    for status, action in (("failed", "Fix the checks of"), ("passed", "Review")):
        for pull in pulls:
            if pull["checks"]["status"] == status and not pull["draft"]:
                return act("low", f"{action} pull request #{pull['number']}.", pull["url"])

    return act("none", "Nothing to do.")


def _name(workflow: dict) -> str:
    return workflow["path"].rsplit("/", 1)[1]
