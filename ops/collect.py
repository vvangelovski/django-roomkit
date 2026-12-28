"""Reads each project and turns the responses into one report object."""

from __future__ import annotations

import contextlib
from collections.abc import Iterable, Iterator
from urllib.parse import quote

from ops.attention import attention
from ops.classify import (
    BRANCH_EVENTS, PASSED, UNKNOWN, PullRequest, Run, combine, for_branch, for_pull_request, full_sha,
    mark_shared_heads, text, workflow_evidence,
)
from ops.inventory import Project
from ops.transport import RequestFailed

SCHEMA_VERSION = 1
SEVERITIES = ("high", "medium", "low", "none")
MAX_PAGES = 5
MAX_PULL_REQUESTS = 20

UNEXPECTED = (KeyError, TypeError, ValueError, AttributeError, IndexError)


def collect(projects: Iterable[Project], transport, observed_at: str, evidence: Iterable[dict] = ()) -> dict:
    evidence = list(evidence)
    repositories = [_Repository(project, transport, observed_at).read() for project in projects]
    heads = {repository["identity"]["slug"]: repository["identity"]["head_sha"] for repository in repositories}
    for repository in repositories:
        repository["compatibility"] = compatibility(repository["identity"]["slug"], heads, evidence)
        repository["attention"] = attention(repository)
    repositories.sort(key=lambda r: (SEVERITIES.index(r["attention"]["severity"]), r["identity"]["slug"]))
    return {
        "schema_version": SCHEMA_VERSION,
        "observed_at": observed_at,
        "complete": not any(repository["gaps"] for repository in repositories),
        "repositories": repositories,
    }


def compatibility(slug: str, heads: dict[str, str | None], evidence: list[dict]) -> dict:
    """The newest row about this project whose commits are all today's heads. Any other row is history."""
    rows = sorted((row for row in evidence if slug in row["revisions"]), key=lambda row: (row["date"], row["id"]))
    current = [row for row in rows if all(heads.get(name) == sha for name, sha in row["revisions"].items())]
    if current:
        return {"status": current[-1]["status"], "evidence": current[-1]["id"], "last_verified_sha": None,
                "moved_since": []}
    result = {"status": "unverified", "evidence": None, "last_verified_sha": None, "moved_since": []}
    verified = [row for row in rows if row["status"].endswith("-verified")]
    if verified:
        revisions = verified[-1]["revisions"]
        result |= {
            "evidence": verified[-1]["id"], "last_verified_sha": revisions[slug],
            "moved_since": sorted(name for name, sha in revisions.items() if heads.get(name) not in (None, sha)),
        }
    return result


class _Repository:
    def __init__(self, project: Project, transport, observed_at: str) -> None:
        self.project = project
        self.transport = transport
        self.api = f"/repos/{project.slug}"
        self.web = f"https://github.com/{project.slug}"
        self.gaps: list[dict] = []
        self.accessible = False
        self.identity = {
            "slug": project.slug, "url": self.web, "default_branch": None, "head_sha": None, "commit_url": None,
            "observed_at": observed_at,
        }

    def read(self) -> dict:
        # Each part keeps what it has if it fails, and never takes the others with it.
        head_problem = self.read_identity()
        return {
            "identity": self.identity,
            "verification": self.verification(head_problem),
            "pull_requests": self.pull_requests(),
            "release": self.release(),
            "skills": self.skills(),
            "gaps": self.gaps,
        }

    # Requests

    @contextlib.contextmanager
    def part(self, name: str) -> Iterator[None]:
        try:
            yield
        except RequestFailed as error:
            self.gaps.append({"request": name, "reason": str(error)})
        except UNEXPECTED:
            self.gaps.append({"request": name, "reason": "unexpected shape of the response"})

    def get(self, path: str, params: dict | None = None):
        reply = self.transport.get(self.api + path, params)
        if reply.status != 200:
            raise RequestFailed(f"HTTP {reply.status}, so it's missing or not accessible")
        return reply

    def pages(self, name: str, path: str, params: dict, key: str | None = None) -> tuple[list, bool]:
        """The items of all pages, and whether that's really all. Only the first page has to succeed."""
        items: list = []
        for page in range(1, MAX_PAGES + 1):
            try:
                reply = self.get(path, {**params, "page": page, "per_page": 100})
            except RequestFailed as error:
                if page == 1:
                    raise
                self.gaps.append({"request": f"{name}, page {page}", "reason": str(error)})
                return items, False
            found = reply.body[key] if key else reply.body
            if not isinstance(found, list):
                raise TypeError("expected a list")
            items += found
            if not reply.has_next:
                return items, True
        self.gaps.append({"request": name, "reason": f"only the first {MAX_PAGES} pages were read"})
        return items, False

    def runs(self, name: str, sha: str) -> tuple[list[Run], bool]:
        found, all_read = self.pages(name, "/actions/runs", {"head_sha": sha}, "workflow_runs")
        return [Run.parse(run) for run in found], all_read

    def exists(self, path: str) -> bool:
        """Whether a file is at the head."""
        reply = self.transport.get(f"{self.api}/contents/{path}", {"ref": self.identity["head_sha"]})
        if reply.status == 404:
            return False
        if reply.status != 200:
            raise RequestFailed(f"HTTP {reply.status}")
        return True

    # Parts of the report

    def read_identity(self) -> str | None:
        """Fills in the head of the default branch. Returns why there is none."""
        with self.part("repository"):
            branch = text(self.get("").body["default_branch"])
            self.identity["default_branch"] = branch
            self.accessible = True
            reply = self.transport.get(f"{self.api}/git/ref/heads/{quote(branch)}")
            if reply.status == 409:
                return "The repository has no commits yet."
            if reply.status != 200:
                raise RequestFailed(f"HTTP {reply.status} for the default branch")
            sha = full_sha(reply.body["object"]["sha"])
            self.identity |= {"head_sha": sha, "commit_url": f"{self.web}/commit/{sha}"}
            return None
        return "The head of the default branch couldn't be read."

    def verification(self, head_problem: str | None) -> dict:
        tracked, extra = self.project.test_workflows, self.project.supplementary_workflows
        if head_problem:
            return {"status": UNKNOWN, "reason": head_problem, "workflows": [], "supplementary": []}

        branch, sha = self.identity["default_branch"], self.identity["head_sha"]
        runs: list[Run] | None = None
        all_read = False
        with self.part("runs of the default branch"):
            runs, all_read = self.runs("runs of the default branch", sha)

        def read(path: str) -> dict:
            evidence = workflow_evidence(path, runs or [], lambda run: for_branch(run, branch, sha), self.project.slug, sha)
            evidence["previous_success"] = None
            if runs is None:
                evidence["reason"] = "The runs couldn't be read."
                return evidence
            if evidence["run_url"] is None:
                self.explain_missing(evidence, all_read)
            if evidence["status"] != PASSED:
                evidence["previous_success"] = self.previous_success(path, branch)
            return evidence

        workflows = [read(path) for path in tracked]
        supplementary = [read(path) for path in extra]
        status = combine(workflows)
        if not tracked:
            reason = "The inventory names no test workflow."
        else:
            reason = f"{sum(w['status'] == status for w in workflows)} of {len(workflows)} test workflows: {status}."
        return {"status": status, "reason": reason, "workflows": workflows, "supplementary": supplementary}

    def explain_missing(self, evidence: dict, all_read: bool) -> None:
        if not all_read:
            evidence["reason"] += " Not every page of runs was read."
            return
        with self.part(f"file {evidence['path']}"):
            if not self.exists(evidence["path"]):
                evidence["reason"] = "The workflow file doesn't exist at this commit."

    def previous_success(self, path: str, branch: str) -> dict | None:
        """The last success on this branch. It's history, and proves nothing about the head."""
        name = path.rsplit("/", 1)[1]
        with self.part(f"earlier runs of {name}"):
            reply = self.transport.get(f"{self.api}/actions/workflows/{name}/runs", {
                "branch": branch, "status": "success", "page": 1, "per_page": 10,
            })
            if reply.status == 404:  # GitHub has never seen this workflow.
                return None
            if reply.status != 200:
                raise RequestFailed(f"HTTP {reply.status}")
            for run in map(Run.parse, reply.body["workflow_runs"]):
                if run.event in BRANCH_EVENTS and run.branch == branch and run.path == path:
                    return {"sha": run.sha, "run_url": f"{self.web}/actions/runs/{run.id}", "started_at": run.started}
        return None

    def pull_requests(self) -> dict:
        result = {"count": None, "count_is_lower_bound": False, "items": []}
        if not self.accessible:
            return result  # One gap already says so.
        with self.part("open pull requests"):
            found, all_read = self.pages("open pull requests", "/pulls", {"state": "open"})
            pulls = mark_shared_heads([PullRequest.parse(pull) for pull in found])
            result |= {"count": len(pulls), "count_is_lower_bound": not all_read}
            result["items"] = [self.pull_request(pull, position) for position, pull in enumerate(pulls)]
        return result

    def pull_request(self, pull: PullRequest, position: int) -> dict:
        checks = {"status": UNKNOWN, "reason": "The runs couldn't be read.", "workflows": []}
        name = f"checks of pull request {pull.number}"
        if position >= MAX_PULL_REQUESTS:
            checks["reason"] = f"Only the first {MAX_PULL_REQUESTS} pull requests were inspected."
            self.gaps.append({"request": name, "reason": "not inspected, because there are too many"})
        else:
            with self.part(name):
                checks = self.pull_request_checks(pull, name)
        return {
            "number": pull.number, "title": pull.title, "url": f"{self.web}/pull/{pull.number}", "draft": pull.draft,
            "head_sha": pull.head_sha, "checks": checks,
        }

    def pull_request_checks(self, pull: PullRequest, name: str) -> dict:
        def read(runs: list[Run]) -> list[dict]:
            return [
                workflow_evidence(path, runs, lambda run: for_pull_request(run, pull), self.project.slug, pull.head_sha)
                for path in self.project.test_workflows
            ]

        runs, _ = self.runs(name, pull.head_sha)
        workflows = read(runs)
        # GitHub tests the merge of a pull request. It mostly names the head for that, and sometimes the merge itself.
        if pull.merge_sha and any(workflow["run_url"] is None for workflow in workflows):
            runs += self.runs(f"{name}, merge commit", pull.merge_sha)[0]
            workflows = read(runs)
        status = combine(workflows)
        return {
            "status": status, "workflows": workflows,
            "reason": " ".join(dict.fromkeys(w["reason"] for w in workflows)) or "The inventory names no test workflow.",
        }

    def release(self) -> dict:
        result = {"status": "unknown", "tag": None, "prerelease": None, "url": None}
        if not self.accessible:
            return result
        with self.part("latest release"):
            # Not /releases/latest, which leaves out prereleases.
            found = self.get("/releases", {"page": 1, "per_page": 1}).body
            if not found:
                return result | {"status": "none"}
            tag = text(found[0]["tag_name"])
            return {
                "status": "published", "tag": tag, "prerelease": bool(found[0]["prerelease"]),
                "url": f"{self.web}/releases/tag/{quote(tag)}",
            }
        return result

    def skills(self) -> list[dict]:
        result = []
        for path in self.project.skill_paths:
            status = "unknown"
            if self.identity["head_sha"]:
                with self.part(f"file {path}"):
                    status = "present" if self.exists(path) else "missing"
            result.append({"path": path, "status": status})
        return result
