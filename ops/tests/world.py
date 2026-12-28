"""A small made-up GitHub for tests: describe repositories, get the responses the collector would read."""

from __future__ import annotations

import copy
from urllib.parse import quote

CI = ".github/workflows/ci.yml"
PUBLISH = ".github/workflows/publish.yml"
FULL = ".github/workflows/full.yml"
CLOCK = "2026-01-15T12:00:00Z"


def sha(letter: str) -> str:
    return letter * 40


class World:
    """Collects responses by request key, in the form a fixture file has."""

    def __init__(self) -> None:
        self.responses: dict[str, dict] = {}
        self._run_id = 1000

    def put(self, path: str, body, status: int = 200, **extra) -> None:
        self.responses[path] = {"status": status, "body": body, **extra}

    def run(self, path=CI, head="a", *, status="completed", conclusion="success", event="push",
            branch="main", attempt=1, created="2026-01-15T10:00:00Z", prs=(), head_repo=None, slug="example/one"):
        self._run_id += 1
        return {
            "id": self._run_id, "path": path, "event": event, "head_branch": branch, "head_sha": sha(head),
            "status": status, "conclusion": conclusion if status == "completed" else None,
            "run_attempt": attempt, "created_at": created, "run_started_at": created,
            "pull_requests": [{"number": n} for n in prs],
            "head_repository": {"full_name": head_repo or slug},
        }

    def pr(self, number, head, *, title="A change", draft=False, branch="feature", slug="example/one",
           head_repo=None, merge=None):
        return {
            "number": number, "title": title, "draft": draft, "merge_commit_sha": merge and sha(merge),
            "head": {"sha": sha(head), "ref": branch, "repo": {"full_name": head_repo or slug}},
        }

    def repo(self, slug="example/one", *, branch="main", head="a", runs=(), prs=(), pr_runs=None,
             releases=(), history=None, files=(CI,)):
        """`history` maps a workflow path to earlier successful runs. `files` exist at the head."""
        base = f"/repos/{slug}"
        self.put(base, {"full_name": slug, "default_branch": branch})
        self.put(f"{base}/git/ref/heads/{quote(branch)}", {"object": {"sha": sha(head), "type": "commit"}})
        self.runs(slug, head, runs)
        self.put(f"{base}/pulls?page=1&per_page=100&state=open", list(prs))
        for letter, items in (pr_runs or {}).items():
            self.runs(slug, letter, items)
        self.put(f"{base}/releases?page=1&per_page=1", list(releases))
        for path in (CI, FULL, PUBLISH):
            name = path.rsplit("/", 1)[1]
            earlier = (history or {}).get(path, [])
            self.put(f"{base}/actions/workflows/{name}/runs?branch={quote(branch, safe='')}&page=1&per_page=10&status=success",
                     {"total_count": len(earlier), "workflow_runs": list(earlier)})
            if path in files:
                self.put(f"{base}/contents/{path}?ref={sha(head)}", {"type": "file", "path": path})
            else:
                self.put(f"{base}/contents/{path}?ref={sha(head)}", {"message": "Not Found"}, 404)

    def runs(self, slug, head, items, page=1, more=False):
        self.put(f"/repos/{slug}/actions/runs?head_sha={sha(head)}&page={page}&per_page=100",
                 {"total_count": len(items), "workflow_runs": list(items)}, next=more)

    def fixture(self) -> dict:
        return copy.deepcopy({"observed_at": CLOCK, "responses": self.responses})
