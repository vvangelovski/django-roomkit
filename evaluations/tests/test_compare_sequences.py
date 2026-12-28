import contextlib
import io
import shutil
from unittest import mock

from evaluations import common, compare_sequences, rehearse_sequence, sequence
from evaluations.common import load_task, read_json, write_json
from evaluations.rehearsal import SETTINGS
from evaluations.tests.test_prepare import Folder, has_history

TASK = load_task("RK-02")
EXAMPLE = common.ROOT / "evaluations/example-sequence-comparison"
OLD = [f"test_old_{number}" for number in range(TASK["starter"]["tests"])]
FROM_BEFORE = "step-1/test_a_form_from_before_returns_its_reservation"
CHECKS = [f"step-{n}/{name}" for n, step in enumerate(TASK["steps"], 1) for name in step["checks"]]


class ExampleTests(Folder):
    def test_the_page_is_made_from_the_data(self):
        report = read_json(EXAMPLE / "comparison.json")
        self.assertEqual(compare_sequences.to_markdown(report), (EXAMPLE / "comparison.md").read_text())
        self.assertTrue(report["synthetic"])
        self.assertIn("No model took part", (EXAMPLE / "comparison.md").read_text())


@has_history
class CompareSequencesTests(Folder):
    def make(self, name, *states, checked=None, settings=SETTINGS):
        """A sequence with what fails in each state, as full names. (step, failed, details) or ("1-assisted", …)."""
        out = self.folder / name
        workspace = sequence.start(TASK, settings, out) / "workspace"
        self.write_checks(out, "start", ())
        for number, (step, failed, details) in enumerate(states):
            (workspace / "work.txt").write_text(f"{name} {number}\n")
            assisted = "made it start" if step == "1-assisted" else None
            state = sequence.record(out, 1 if assisted else step, workspace, assisted)
            path = out / "states" / state / "record.json"
            write_json(path, read_json(path) | {"status": "completed"} | details)
            if checked is None or state in checked:
                self.write_checks(out, state, failed)
        return out

    def write_checks(self, out, state, failed):
        """What the container would have written."""
        entry = next(item for item in read_json(out / "sequence.json")["states"] if item["name"] == state)
        parts = {"start": OLD} | {f"step-{n}": TASK["steps"][n - 1]["checks"] for n in range(1, entry["step"] + 1)}
        write_json(out / "states" / state / "checks.json", {"project": entry["project"], "parts": {
            part: {"status": "completed", "reason": "", "versions": {}, "results": {
                name: {"status": "failed" if f"{part}/{name}" in failed else "passed", "detail": "x"} for name in names}}
            for part, names in parts.items()}})

    def works(self, name="works", **options):
        return self.make(name, (1, (), {}), (2, (), {}), **options)

    def change(self, folder, function):
        data = read_json(folder / "sequence.json")
        function(data)
        write_json(folder / "sequence.json", data)
        return folder

    def compare(self, *folders):
        self.report = compare_sequences.compare(*folders)
        self.text = compare_sequences.to_markdown(self.report)
        return self.report

    # What it says.

    def test_two_that_did_the_same(self):
        report = self.compare(self.works("a"), self.works("b"))
        for step in report["checkpoints"]:
            self.assertEqual((step["only_first"], step["only_second"], step["undetermined"]), ([], [], []))
        self.assertEqual([len(step["first"]["newly_satisfied"]) for step in report["checkpoints"]], [10, 14])
        self.assertEqual([step["first"]["retained"] for step in report["checkpoints"]], [39, 49])
        self.assertIn("The same checks passed at every step that both have", self.text)

    def test_a_rule_that_broke_and_came_back_shows_although_both_end_well(self):
        broken = f"start/{OLD[0]}"
        report = self.compare(self.works("a"), self.make("b", (1, (broken,), {}), (2, (), {})))
        one, two = report["checkpoints"]
        self.assertEqual((one["only_first"], one["second"]["lost"], two["only_first"]), ([broken], [broken], []))
        self.assertEqual(two["second"]["recovered"], [broken])
        self.assertEqual(report["second"]["regressions"], [
            {"check": broken, "introduced_in": "1", "last_passed": "start", "recovered_in": "2", "by_help": False,
             "or_earlier": False}])
        self.assertEqual((report["first"]["regressions"], report["first"]["ends_with_all"], report["second"]["ends_with_all"]), ([], True, True))
        self.assertIn("Both end with every check passing", self.text)
        self.assertIn(f"`{broken}` | 1 | 2 |", self.text)

    def test_the_first_step_that_broke_something_is_named(self):
        report = self.compare(self.works("a"), self.make("b", (1, (), {}), (2, (FROM_BEFORE,), {})))
        self.assertEqual([(item["check"], item["introduced_in"], item["recovered_in"]) for item in report["second"]["regressions"]],
                         [(FROM_BEFORE, "2", None)])

    def test_what_was_never_right_is_no_regression(self):
        report = self.compare(self.works("a"), self.make("b", (1, (FROM_BEFORE,), {}), (2, (), {})))
        self.assertEqual(report["second"]["regressions"], [])
        self.assertEqual(report["checkpoints"][1]["second"]["corrected"], [FROM_BEFORE])
        self.assertNotIn(FROM_BEFORE, report["checkpoints"][0]["second"]["newly_satisfied"])

    def test_every_synthetic_line_beside_the_one_that_works(self):
        names = [f"start/{name}" for name in OLD] + CHECKS

        def full(state, item):
            step = int(state[0])
            within = [name for name in names if name.startswith("start/") or int(name[5]) <= step]
            wanted = [text for key in ("lost", "own_failed", "inherited") for text in item.get(key, [])]
            wanted = [text if text != "start/test_a_manager_who_reserves_first_has_reserved" else names[3] for text in wanted]
            return [name for name in within if any(name.startswith(text[:-1]) if text.endswith("*") else name == text for text in wanted)]

        self.assertEqual(len(rehearse_sequence.LINES), 8)
        works = self.works("reference")
        for name, (_, expected) in rehearse_sequence.LINES.items():
            with self.subTest(name):
                states = [(state if "-" in state else int(state), full(state, item), {}) for state, item in expected.items()]
                report = self.compare(works, self.make(name, *states))
                for step in report["checkpoints"]:
                    failed = next(failed for state, failed, _ in states if state == step["step"])
                    self.assertCountEqual(step["only_first"], failed)
                    self.assertEqual(step["only_second"], [])
                    if step["step"] == 1 and name == "blocked-and-helped":
                        self.assertEqual(len(step["second"]["lost"]), len(OLD))
                losses = [item for item in report["second"]["regressions"]]
                self.assertEqual({item["introduced_in"] for item in losses}, {state for state, item in expected.items() if item.get("lost")})

    def test_help_is_no_recovery_of_the_participant(self):
        broken = f"start/{OLD[0]}"
        report = self.compare(self.works("a"), self.make("b", (1, (broken,), {"status": "blocked"}), ("1-assisted", (), {}), (2, (), {})))
        self.assertEqual([(item["recovered_in"], item["by_help"]) for item in report["second"]["regressions"]], [("1-assisted", True)])
        self.assertEqual([step["second"]["after_help"] for step in report["checkpoints"]], [False, True])
        self.assertIn("after help", self.text)

    def test_a_rule_that_a_later_request_replaces_is_neither_lost_nor_kept(self):
        steps = [TASK["steps"][0], {**TASK["steps"][1], "supersedes": [FROM_BEFORE]}]
        with mock.patch.dict(TASK, {"steps": steps}), mock.patch.object(sequence, "load_task", return_value=TASK):
            report = self.compare(self.works("a"), self.make("b", (1, (), {}), (2, (FROM_BEFORE,), {})))
        self.assertEqual(report["checkpoints"][1]["superseded"], [FROM_BEFORE])
        self.assertEqual((report["second"]["regressions"], report["checkpoints"][1]["only_first"]), ([], []))
        self.assertEqual(report["checkpoints"][1]["second"]["retained"], 48)
        self.assertIn(f"Replaced on purpose by this request: `{FROM_BEFORE}`", self.text)

    def test_only_a_rule_of_an_earlier_request_can_be_replaced(self):
        for name in ("step-2/test_it_needs_some_length", "step-1/test_nothing"):
            steps = [TASK["steps"][0], {**TASK["steps"][1], "supersedes": [name]}]
            with mock.patch.dict(TASK, {"steps": steps}), mock.patch.object(sequence, "load_task", return_value=TASK):
                self.refuses("supersedes", sequence.build, self.works(name.replace("/", "-")))

    def test_time_and_help_only_if_somebody_wrote_them_down(self):
        measured = {"duration_seconds": 100, "interventions": 0}
        report = self.compare(self.make("a", (1, (), measured), (2, (), measured)),
                              self.make("b", (1, (), {"duration_seconds": 160, "interventions": 2}), (2, (), {})))
        one, two = report["checkpoints"]
        self.assertEqual(one["difference"], {"duration_seconds": 60, "interventions": 2})
        self.assertEqual(two["difference"], {"duration_seconds": None, "interventions": None})

    # What it doesn't say.

    def test_a_missing_step_is_no_advantage(self):
        for name, folder in (("not recorded", self.make("a", (1, (), {}))),
                             ("not checked", self.make("b", (1, (), {}), (2, (), {}), checked=["1"])),
                             ("infrastructure", self.make("c", (1, (), {}), (2, (), {"status": "infrastructure_failure"})))):
            with self.subTest(name):
                report = self.compare(self.works(f"works, {name}"), folder)
                self.assertEqual([step["step"] for step in report["checkpoints"]], [1])
                missing, = report["missing"]
                self.assertEqual((missing["step"], missing["first"], bool(missing["second"])), (2, None, True))
                self.assertFalse(report["complete"])
                self.assertIsNone(report["second"]["ends_with_all"])
                self.assertIn("Step 2 isn't compared", self.text)
                self.assertNotIn("Both end with every check passing", self.text)

    def test_a_check_that_nobody_knows_about_counts_for_neither(self):
        other = self.works("b")
        path = other / "states/2/checks.json"
        data = read_json(path)
        del data["parts"]["step-2"]["results"]["test_it_needs_some_length"]
        write_json(path, data)
        step = self.compare(self.works("a"), other)["checkpoints"][1]
        self.assertEqual((step["undetermined"], step["only_first"]), (["step-2/test_it_needs_some_length"], []))

    def test_a_loss_after_a_state_that_nobody_could_check_can_be_older(self):
        broken = f"start/{OLD[0]}"
        other = self.make("b", (1, (), {}), (2, (broken,), {}))
        path = other / "states/1/checks.json"
        data = read_json(path)
        del data["parts"]["start"]["results"][OLD[0]]
        write_json(path, data)
        found, = self.compare(self.works("a"), other)["second"]["regressions"]
        self.assertEqual((found["introduced_in"], found["last_passed"], found["or_earlier"]), ("2", "start", True))
        self.assertIn("2, or earlier", self.text)

    def test_nothing_after_a_gap_is_compared(self):
        """What broke in the step that nobody checked would be blamed on the next one."""
        report = self.compare(self.works("a"), self.make("b", (1, (), {}), (2, (), {}), checked=["2"]))
        self.assertEqual((report["checkpoints"], [item["step"] for item in report["missing"]]), ([], [1, 2]))

    def test_it_never_names_a_winner_or_a_cause(self):
        report = self.compare(self.works("a"), self.make("b", (1, (), {}), (2, (FROM_BEFORE,), {})))
        self.assertTrue(report["descriptive_only"])
        self.assertIn("**Only a description.**", self.text)
        for word in ("better", "winner", "because of the skill"):
            self.assertNotIn(word, self.text)

    def test_the_same_project_twice_is_pointed_out(self):
        first = self.works("a")
        shutil.copytree(first, self.folder / "b")
        second = self.change(self.folder / "b", lambda data: data.update(id="sequence-0123456789"))
        self.assertEqual(self.compare(first, second)["same_projects"], ["1", "2"])
        self.assertIn("byte for byte", self.text)

    # What it refuses.

    def test_one_sequence_is_not_two(self):
        first = self.works("a")
        self.refuses("the same sequence", compare_sequences.compare, first, first)
        shutil.copytree(first, self.folder / "b")
        self.refuses("the same sequence", compare_sequences.compare, first, self.folder / "b")
        self.refuses("no ID", compare_sequences.compare, first, self.change(self.folder / "b", lambda data: data.pop("id")))

    def test_another_revision_or_other_requests(self):
        first = self.works("a")
        self.refuses("another revision", compare_sequences.compare, first,
                     self.change(self.works("b"), lambda data: data.update(revision=99)))
        self.refuses("another revision", compare_sequences.compare, first,
                     self.change(self.works("c"), lambda data: data["pins"].update(steps="0" * 64)))

    def test_states_in_an_order_that_cant_have_happened(self):
        first = self.works("a")
        changes = {
            "swapped": lambda data: data["states"].insert(1, data["states"].pop()),
            "twice": lambda data: data["states"].append(data["states"][-1]),
            "a gap": lambda data: data["states"].pop(1),
            "no start": lambda data: data["states"].pop(0),
            "another name": lambda data: data["states"][1].update(name="2"),
        }
        for name, change in changes.items():
            with self.subTest(name):
                self.refuses("order", compare_sequences.compare, first, self.change(self.works(name), change))

    def test_a_rehearsal_isnt_compared_with_a_run(self):
        self.refuses("rehearsal", compare_sequences.compare, self.works("a"), self.works("b", settings={**SETTINGS, "kind": "live"}))

    def test_other_settings_are_shown(self):
        report = self.compare(self.works("a"), self.works("b", settings={**SETTINGS, "reasoning": "more"}))
        self.assertEqual(report["other_settings"], {"reasoning": ["none", "more"]})
        self.assertIn("more", self.text)

    def test_a_refusal_leaves_no_older_comparison(self):
        first, out = self.works("a"), self.folder / "out"
        for arguments, status in (([first, self.works("b")], 0), ([first, first], 2)):
            with mock.patch("sys.argv", ["x", *map(str, arguments), "--out", str(out)]), contextlib.redirect_stdout(io.StringIO()), \
                 contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(common.main_with_errors(compare_sequences.main), status)
            self.assertEqual(sorted(path.name for path in out.iterdir()), [] if status else ["comparison.json", "comparison.md"])
