"""Decides what a workflow run proves. No requests are made here."""

from __future__ import annotations

import re
from dataclasses import dataclass, replace

FAILED, PENDING, UNKNOWN, PASSED = "failed", "pending", "unknown", "passed"
# With several workflows, the first of these that occurs is the status of them all.
ORDER = (FAILED, PENDING, UNKNOWN, PASSED)

# Events whose runs test the branch itself. A run for a pull request has the name of its branch too,
# and a fork can call that "main".
BRANCH_EVENTS = {"push", "schedule", "workflow_dispatch", "repository_dispatch"}

CONCLUSIONS = {"success": PASSED, "failure": FAILED, "timed_out": FAILED, "startup_failure": FAILED}
RUNNING = {"queued", "in_progress", "requested", "waiting", "pending"}

SHA = re.compile(r"[0-9a-f]{40}")


def text(value: object) -> str:
    if not isinstance(value, str):
        raise TypeError("expected text")
    return value


def number(value: object) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise TypeError("expected a number")
    return value


def full_sha(value: object) -> str:
    if not SHA.fullmatch(text(value)):
        raise ValueError("expected a full SHA")
    return value


@dataclass(frozen=True)
class Run:
    id: int
    path: str
    event: str
    branch: str | None
    sha: str
    status: str
    conclusion: str | None
    attempt: int
    started: str
    pull_requests: frozenset[int]
    head_repository: str | None

    @classmethod
    def parse(cls, data: dict) -> Run:
        return cls(
            id=number(data["id"]),
            path=text(data["path"]).partition("@")[0],
            event=text(data["event"]),
            branch=data["head_branch"],
            sha=full_sha(data["head_sha"]),
            status=text(data["status"]),
            conclusion=data["conclusion"],
            attempt=number(data["run_attempt"]),
            started=text(data.get("run_started_at") or data["created_at"]),
            pull_requests=frozenset(number(pull["number"]) for pull in data["pull_requests"]),
            # A deleted fork leaves null here.
            head_repository=(data.get("head_repository") or {}).get("full_name"),
        )


@dataclass(frozen=True)
class PullRequest:
    number: int
    title: str
    draft: bool
    head_sha: str
    head_branch: str
    head_repository: str | None
    merge_sha: str | None
    # Another open pull request has the same head, so a run of a fork can't be told apart.
    shares_head: bool = False

    @classmethod
    def parse(cls, data: dict) -> PullRequest:
        merge = data.get("merge_commit_sha")
        return cls(
            number=number(data["number"]),
            title=text(data["title"]),
            draft=bool(data["draft"]),
            head_sha=full_sha(data["head"]["sha"]),
            head_branch=text(data["head"]["ref"]),
            head_repository=(data["head"].get("repo") or {}).get("full_name"),
            merge_sha=full_sha(merge) if merge else None,
        )

    @property
    def head(self) -> tuple:
        return self.head_repository, self.head_branch, self.head_sha


def mark_shared_heads(pulls: list[PullRequest]) -> list[PullRequest]:
    heads = [pull.head for pull in pulls]
    return [replace(pull, shares_head=heads.count(pull.head) > 1) for pull in pulls]


def for_branch(run: Run, branch: str, sha: str) -> str | None:
    """Why a run doesn't count for the head of a branch, or None if it does."""
    if run.sha != sha:
        return "its commit differs"
    if run.event not in BRANCH_EVENTS:
        return f"it ran for the event {run.event}"
    if run.branch != branch:
        return f"it ran for the branch {run.branch}"
    return None


def for_pull_request(run: Run, pull: PullRequest) -> str | None:
    """Why a run doesn't count for a pull request, or None if it does."""
    if run.event != "pull_request":
        return f"it ran for the event {run.event}"
    if run.sha not in (pull.head_sha, pull.merge_sha):
        return "its commit differs"
    if run.pull_requests:
        if pull.number in run.pull_requests:
            return None
        return "it's associated with another pull request"
    # GitHub doesn't name the pull request of a fork. The exact head of that fork identifies it, if it's the only one.
    if run.head_repository and (run.head_repository, run.branch, run.sha) == pull.head and not pull.shares_head:
        return None
    return "it couldn't be associated with this pull request"


def workflow_evidence(path: str, runs: list[Run], objection, slug: str, sha: str) -> dict:
    """The latest run of one workflow that counts, and what it proves. `objection` says why a run doesn't count."""
    candidates = [run for run in runs if run.path == path]
    applicable = [run for run in candidates if objection(run) is None]
    evidence = {
        "path": path, "status": UNKNOWN, "reason": "", "event": None, "checked_sha": None, "run_url": None,
        "attempt": None, "run_status": None, "conclusion": None,
    }
    if not applicable:
        evidence["reason"] = f"No run for {sha[:7]}."
        if candidates:
            latest = max(candidates, key=lambda run: (run.started, run.id))
            evidence["reason"] = f"There is a run for {latest.sha[:7]}, but {objection(latest)}."
        return evidence

    run = max(applicable, key=lambda run: (run.started, run.id, run.attempt))
    evidence |= {
        "event": run.event, "checked_sha": run.sha, "attempt": run.attempt, "run_status": run.status,
        "conclusion": run.conclusion, "run_url": f"https://github.com/{slug}/actions/runs/{run.id}",
    }
    if run.status in RUNNING:
        evidence |= {"status": PENDING, "reason": f"The latest run is {run.status.replace('_', ' ')}."}
    elif run.status == "completed" and run.conclusion in CONCLUSIONS:
        evidence |= {"status": CONCLUSIONS[run.conclusion], "reason": f"The latest run ended with {run.conclusion}."}
    else:
        evidence["reason"] = f"The latest run is {run.status} with the conclusion {run.conclusion}, which proves nothing."
    return evidence


def combine(workflows: list[dict]) -> str:
    present = {workflow["status"] for workflow in workflows}
    return next((status for status in ORDER if status in present), UNKNOWN)
