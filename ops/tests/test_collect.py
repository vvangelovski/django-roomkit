"""What the report says about a repository, from responses in GitHub's own shape."""

import unittest

from ops.collect import collect
from ops.inventory import Project
from ops.report import to_markdown
from ops.tests.world import CI, CLOCK, FULL, PUBLISH, World, sha
from ops.transport import FixtureError, FixtureTransport


def project(slug="example/one", tests=(CI,), extra=(), skills=()):
    return Project(slug, tuple(tests), tuple(extra), tuple(skills))


class CollectorCase(unittest.TestCase):
    def setUp(self):
        self.world = World()

    def report(self, *projects, evidence=()):
        projects = projects or (project(),)
        return collect(projects, FixtureTransport(self.world.fixture()), CLOCK, evidence=evidence)

    def one(self, *projects, **kwargs):
        [repository] = self.report(*projects, **kwargs)["repositories"]
        return repository


class DefaultBranchTests(CollectorCase):
    def test_passed_needs_every_tracked_workflow_at_the_exact_head(self):
        self.world.repo(runs=[self.world.run()])
        repository = self.one()
        self.assertEqual(repository["verification"]["status"], "passed")
        self.assertEqual(repository["identity"]["head_sha"], sha("a"))
        [workflow] = repository["verification"]["workflows"]
        self.assertEqual(workflow["checked_sha"], sha("a"))
        self.assertEqual(workflow["run_url"], "https://github.com/example/one/actions/runs/1001")
        self.assertEqual(repository["attention"]["severity"], "none")

    def test_a_green_pull_request_does_not_turn_an_untested_branch_green(self):
        self.world.repo(
            prs=[self.world.pr(7, "b")],
            pr_runs={"b": [self.world.run(head="b", event="pull_request", branch="feature", prs=[7])]},
            files=(),
        )
        repository = self.one()
        self.assertEqual(repository["verification"]["status"], "unknown")
        self.assertIn("doesn't exist", repository["verification"]["workflows"][0]["reason"])
        [pull] = repository["pull_requests"]["items"]
        self.assertEqual(pull["checks"]["status"], "passed")
        self.assertIn("#7", repository["attention"]["action"])

    def test_a_pull_request_run_at_the_same_commit_is_not_branch_evidence(self):
        # A fork can call its branch "main" too.
        self.world.repo(runs=[self.world.run(event="pull_request", head_repo="someone/one")])
        self.assertEqual(self.one()["verification"]["status"], "unknown")

    def test_a_run_of_another_branch_at_the_same_commit_does_not_count(self):
        self.world.repo(runs=[self.world.run(branch="release")])
        workflow = self.one()["verification"]["workflows"][0]
        self.assertEqual(workflow["status"], "unknown")
        self.assertIn("release", workflow["reason"])

    def test_successful_publishing_does_not_hide_failing_tests(self):
        self.world.repo(runs=[
            self.world.run(conclusion="failure"),
            self.world.run(PUBLISH, created="2026-01-15T11:00:00Z"),
        ])
        repository = self.one(project(extra=[PUBLISH]))
        self.assertEqual(repository["verification"]["status"], "failed")
        self.assertIn("/actions/runs/1001", repository["attention"]["url"])

    def test_an_untracked_workflow_is_not_a_substitute(self):
        self.world.repo(runs=[self.world.run(PUBLISH)])
        self.assertEqual(self.one()["verification"]["status"], "unknown")

    def test_a_stale_success_is_history_only(self):
        self.world.repo(head="a", history={CI: [self.world.run(head="c")]})
        workflow = self.one()["verification"]["workflows"][0]
        self.assertEqual(workflow["status"], "unknown")
        self.assertEqual(workflow["previous_success"]["sha"], sha("c"))

    def test_a_rerun_in_progress_is_pending(self):
        self.world.repo(runs=[self.world.run(status="in_progress", attempt=2)])
        workflow = self.one()["verification"]["workflows"][0]
        self.assertEqual((workflow["status"], workflow["attempt"]), ("pending", 2))

    def test_the_newest_run_decides(self):
        self.world.repo(runs=[
            self.world.run(created="2026-01-15T11:00:00Z", conclusion="failure"),
            self.world.run(created="2026-01-15T10:00:00Z"),
        ])
        self.assertEqual(self.one()["verification"]["status"], "failed")

    def test_conclusions(self):
        expected = {
            "success": "passed", "failure": "failed", "timed_out": "failed", "startup_failure": "failed",
            "cancelled": "unknown", "skipped": "unknown", "neutral": "unknown", "stale": "unknown",
            "action_required": "unknown", "something_new": "unknown",
        }
        for conclusion, status in expected.items():
            with self.subTest(conclusion):
                self.setUp()
                self.world.repo(runs=[self.world.run(conclusion=conclusion)])
                workflow = self.one()["verification"]["workflows"][0]
                self.assertEqual(workflow["status"], status)
                if status == "unknown":
                    self.assertIn(conclusion, workflow["reason"])

    def test_several_workflows_use_the_worst_in_the_declared_order(self):
        for conclusion, status, expected in [
            ("failure", "completed", "failed"), (None, "queued", "pending"), ("cancelled", "completed", "unknown"),
        ]:
            with self.subTest(expected):
                self.setUp()
                self.world.repo(runs=[self.world.run(), self.world.run(FULL, status=status, conclusion=conclusion)])
                self.assertEqual(self.one(project(tests=[CI, FULL]))["verification"]["status"], expected)

    def test_a_supplementary_failure_is_shown_apart(self):
        self.world.repo(runs=[self.world.run(), self.world.run(FULL, conclusion="failure")])
        repository = self.one(project(extra=[FULL]))
        self.assertEqual(repository["verification"]["status"], "passed")
        self.assertEqual(repository["verification"]["supplementary"][0]["status"], "failed")
        self.assertEqual(repository["attention"]["severity"], "medium")
        self.assertIn("full.yml", repository["attention"]["action"])

    def test_an_inventory_without_test_workflows_never_passes(self):
        self.world.repo(runs=[self.world.run()])
        verification = self.one(project(tests=[]))["verification"]
        self.assertEqual(verification["status"], "unknown")
        self.assertIn("inventory", verification["reason"])

    def test_a_renamed_default_branch(self):
        self.world.repo(branch="release/next", runs=[self.world.run(branch="release/next")])
        repository = self.one()
        self.assertEqual(repository["identity"]["default_branch"], "release/next")
        self.assertEqual(repository["verification"]["status"], "passed")

    def test_an_empty_repository_is_complete_but_unknown(self):
        self.world.repo()
        self.world.put("/repos/example/one/git/ref/heads/main", {"message": "Git Repository is empty."}, 409)
        report = self.report()
        [repository] = report["repositories"]
        self.assertTrue(report["complete"])
        self.assertIsNone(repository["identity"]["head_sha"])
        self.assertEqual(repository["verification"]["status"], "unknown")
        self.assertIn("no commits", repository["verification"]["reason"])


class PullRequestTests(CollectorCase):
    def checks(self, runs, **pr):
        self.world.repo(runs=[self.world.run()], prs=[self.world.pr(7, "b", **pr)], pr_runs={"b": runs})
        return self.one()["pull_requests"]["items"][0]["checks"]

    def test_a_run_has_to_belong_to_the_pull_request(self):
        run = self.world.run(head="b", event="pull_request", branch="feature", prs=[8])
        checks = self.checks([run])
        self.assertEqual(checks["status"], "unknown")
        self.assertIn("associat", checks["workflows"][0]["reason"])

    def test_a_fork_is_matched_by_its_repository_branch_and_commit(self):
        # GitHub leaves `pull_requests` empty for forks.
        run = self.world.run(head="b", event="pull_request", branch="feature", head_repo="someone/one")
        self.assertEqual(self.checks([run], head_repo="someone/one")["status"], "passed")

    def test_a_run_of_an_unrelated_fork_does_not_count(self):
        run = self.world.run(head="b", event="pull_request", branch="feature", head_repo="other/one")
        self.assertEqual(self.checks([run], head_repo="someone/one")["status"], "unknown")

    def test_a_run_reported_at_the_merge_commit_counts_when_associated(self):
        merged = self.world.run(head="d", event="pull_request", branch="feature", prs=[7])
        self.world.runs("example/one", "d", [merged])
        checks = self.checks([], merge="d")
        self.assertEqual(checks["status"], "passed")
        self.assertEqual(checks["workflows"][0]["checked_sha"], sha("d"))

    def test_a_push_run_is_not_a_pull_request_check(self):
        self.assertEqual(self.checks([self.world.run(head="b", branch="feature")])["status"], "unknown")

    def test_all_pages_are_read(self):
        self.world.repo(runs=[self.world.run()])
        base = "/repos/example/one/pulls?page={}&per_page=100&state=open"
        self.world.put(base.format(1), [self.world.pr(1, "b")], next=True)
        self.world.put(base.format(2), [self.world.pr(2, "c")])
        self.world.runs("example/one", "b", [])
        self.world.runs("example/one", "c", [])
        pulls = self.one()["pull_requests"]
        self.assertEqual((pulls["count"], pulls["count_is_lower_bound"]), (2, False))

    def test_a_failed_second_page_leaves_a_lower_bound(self):
        self.world.repo(runs=[self.world.run()])
        base = "/repos/example/one/pulls?page={}&per_page=100&state=open"
        self.world.put(base.format(1), [self.world.pr(1, "b")], next=True)
        self.world.put(base.format(2), {}, 502)
        self.world.runs("example/one", "b", [])
        report = self.report()
        pulls = report["repositories"][0]["pull_requests"]
        self.assertEqual((pulls["count"], pulls["count_is_lower_bound"]), (1, True))
        self.assertFalse(report["complete"])

    def test_runs_on_a_second_page_are_found(self):
        self.world.repo()
        self.world.runs("example/one", "a", [self.world.run(FULL)], more=True)
        self.world.runs("example/one", "a", [self.world.run()], page=2)
        self.assertEqual(self.one()["verification"]["status"], "passed")


class PartialFailureTests(CollectorCase):
    def test_inaccessible_metadata_leaves_the_others_alone(self):
        self.world.repo("example/one", runs=[self.world.run()])
        self.world.put("/repos/example/two", {"message": "Not Found: secret detail"}, 404)
        report = self.report(project(), project("example/two"))
        by_slug = {r["identity"]["slug"]: r for r in report["repositories"]}
        self.assertFalse(report["complete"])
        self.assertEqual(by_slug["example/one"]["verification"]["status"], "passed")
        self.assertEqual(by_slug["example/two"]["verification"]["status"], "unknown")
        self.assertIn("404", by_slug["example/two"]["gaps"][0]["reason"])
        self.assertNotIn("secret", str(report))

    def test_a_rate_limit_is_named(self):
        self.world.put("/repos/example/one", {}, 403, rate_limited=True)
        report = self.report()
        self.assertFalse(report["complete"])
        self.assertIn("rate limit", report["repositories"][0]["gaps"][0]["reason"])

    def test_failed_pull_requests_keep_the_branch_evidence(self):
        self.world.repo(runs=[self.world.run()])
        self.world.put("/repos/example/one/pulls?page=1&per_page=100&state=open", {}, 500)
        report = self.report()
        [repository] = report["repositories"]
        self.assertEqual(repository["verification"]["status"], "passed")
        self.assertIsNone(repository["pull_requests"]["count"])
        self.assertFalse(report["complete"])

    def test_failed_runs_are_a_gap_and_missing_runs_are_not(self):
        self.world.repo()
        self.assertTrue(self.report()["complete"])
        self.world.put(f"/repos/example/one/actions/runs?head_sha={sha('a')}&page=1&per_page=100", {}, 500)
        report = self.report()
        self.assertFalse(report["complete"])
        self.assertIn("couldn't be read", report["repositories"][0]["verification"]["workflows"][0]["reason"])

    def test_an_unexpected_shape_is_a_gap_and_not_a_crash(self):
        shapes = [
            ("/repos/example/one", ["not", "an", "object"]),
            ("/repos/example/one", {"default_branch": None}),
            ("/repos/example/one/git/ref/heads/main", {"object": {"sha": "short"}}),
            ("/repos/example/one/pulls?page=1&per_page=100&state=open", [{"number": "7"}]),
            (f"/repos/example/one/actions/runs?head_sha={sha('a')}&page=1&per_page=100", {"workflow_runs": [{"id": 1}]}),
            ("/repos/example/one/releases?page=1&per_page=1", [{}]),
        ]
        for path, body in shapes:
            with self.subTest(path=path, body=body):
                self.setUp()
                self.world.repo(runs=[self.world.run()])
                self.world.put(path, body)
                report = self.report()
                self.assertFalse(report["complete"])
                self.assertIn("unexpected", report["repositories"][0]["gaps"][0]["reason"])


class SkillReleaseAndEvidenceTests(CollectorCase):
    def test_a_skill_that_moved_is_reported_missing(self):
        self.world.repo(runs=[self.world.run()])
        self.world.put(f"/repos/example/one/contents/a/SKILL.md?ref={sha('a')}", {"type": "file"})
        self.world.put(f"/repos/example/one/contents/b/SKILL.md?ref={sha('a')}", {}, 404)
        repository = self.one(project(skills=["a/SKILL.md", "b/SKILL.md"]))
        self.assertEqual([s["status"] for s in repository["skills"]], ["present", "missing"])
        self.assertIn("b/SKILL.md", repository["attention"]["action"])

    def test_no_release_differs_from_a_failed_request(self):
        self.world.repo(runs=[self.world.run()])
        self.assertEqual(self.one()["release"], {"status": "none", "tag": None, "prerelease": None, "url": None})
        self.world.put("/repos/example/one/releases?page=1&per_page=1", {}, 500)
        self.assertEqual(self.one()["release"]["status"], "unknown")

    def test_evidence_counts_only_for_the_exact_revision(self):
        self.world.repo(runs=[self.world.run()])
        row = {"id": "RC-1", "status": "integration-verified", "date": "2026-01-10", "revisions": {"example/one": sha("a")}}
        self.assertEqual(self.one(evidence=[row])["compatibility"]["status"], "integration-verified")
        old = {**row, "revisions": {"example/one": sha("c")}}
        compatibility = self.one(evidence=[old])["compatibility"]
        self.assertEqual(compatibility["status"], "unverified")
        self.assertEqual(compatibility["last_verified_sha"], sha("c"))
        self.assertEqual(self.one()["compatibility"]["status"], "unverified")

    def test_a_row_counts_only_if_every_project_in_it_is_at_that_commit(self):
        # Two works with today's one, and an older one didn't. Two isn't blocked by that.
        self.world.repo("example/one", head="a", runs=[self.world.run()])
        self.world.repo("example/two", head="b", runs=[self.world.run(head="b")])
        works = {"id": "RC-1", "status": "integration-verified", "date": "2026-01-10",
                 "revisions": {"example/one": sha("a"), "example/two": sha("b")}}
        older = {"id": "RC-2", "status": "blocked", "date": "2026-01-11",
                 "revisions": {"example/one": sha("c"), "example/two": sha("b")}}
        projects = project("example/one"), project("example/two")
        for rows, status in [([works, older], "integration-verified"), ([older], "unverified")]:
            with self.subTest(status):
                found = [r["compatibility"] for r in self.report(*projects, evidence=rows)["repositories"]]
                self.assertEqual([c["status"] for c in found], [status, status])
        self.assertIsNone(found[0]["last_verified_sha"])  # Blocked isn't verified.

    def test_old_evidence_names_the_projects_that_moved(self):
        self.world.repo("example/one", head="a", runs=[self.world.run()])
        self.world.repo("example/two", head="b", runs=[self.world.run(head="b")])
        row = {"id": "RC-1", "status": "integration-verified", "date": "2026-01-10",
               "revisions": {"example/one": sha("c"), "example/two": sha("b")}}
        report = self.report(project("example/one"), project("example/two"), evidence=[row])
        for repository in report["repositories"]:
            self.assertEqual(repository["compatibility"]["moved_since"], ["example/one"])
        self.assertIn("example/one has moved", to_markdown(report))

    def test_a_blocked_row_is_a_compatibility_problem_and_not_a_ci_failure(self):
        self.world.repo(runs=[self.world.run()])
        row = {"id": "RC-2", "status": "blocked", "date": "2026-01-10", "revisions": {"example/one": sha("a")}}
        repository = self.one(evidence=[row])
        self.assertEqual(repository["verification"]["status"], "passed")
        self.assertEqual(repository["compatibility"]["status"], "blocked")
        self.assertIn("RC-2", repository["attention"]["action"])


class OrderTests(CollectorCase):
    def test_repositories_are_sorted_by_severity_and_then_slug(self):
        self.world.repo("example/b", runs=[self.world.run()])
        self.world.repo("example/a", runs=[self.world.run()])
        self.world.repo("example/z", runs=[self.world.run(conclusion="failure")])
        report = self.report(project("example/b"), project("example/z"), project("example/a"))
        self.assertEqual([r["identity"]["slug"] for r in report["repositories"]],
                         ["example/z", "example/a", "example/b"])


class FixtureProblemTests(CollectorCase):
    def test_a_hole_in_a_fixture_is_not_reported_as_a_gap(self):
        self.world.repo(runs=[self.world.run()])
        del self.world.responses["/repos/example/one/releases?page=1&per_page=1"]
        with self.assertRaises(FixtureError):
            self.report()
