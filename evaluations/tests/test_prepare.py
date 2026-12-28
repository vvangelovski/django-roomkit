import io
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from evaluations import common, prepare
from evaluations.common import EvaluationError, export, load_task, read_json, unpack, write_json
from evaluations.rehearsal import SETTINGS

TASK = load_task("RK-01")
has_history = unittest.skipIf(
    subprocess.run(["git", "-C", str(common.ROOT), "cat-file", "-e", TASK["starter"]["commit"]], capture_output=True).returncode,
    "this checkout lacks the starter's commit: git fetch --unshallow")


class Folder(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def refuses(self, words, function, *arguments):
        with self.assertRaisesRegex(EvaluationError, words):
            function(*arguments)


class PinTests(unittest.TestCase):
    def test_every_task_is_what_its_revision_says(self):
        for folder in sorted(common.TASKS.iterdir()):
            with self.subTest(folder.name):
                common.verify_pins(load_task(folder.name))

    def test_the_prompt_is_that_of_the_first_evaluation(self):
        page = (common.ROOT / "skills/roomkit-integrate/references/evaluation.md").read_text()
        quoted = "".join(f"{line[2:]}\n" for line in page.splitlines() if line.startswith("> "))
        self.assertEqual((TASK["folder"] / "PROMPT.md").read_text(), quoted)

    def test_changed_checks_need_a_new_revision(self):
        with mock.patch.object(common, "checks_hash", return_value="0" * 64), self.assertRaisesRegex(EvaluationError, "revision"):
            common.verify_pins(TASK)

    def test_every_check_of_a_criterion_exists(self):
        text = "".join(path.read_text() for path in (TASK["folder"] / "checks").glob("test_*.py"))
        for criterion in TASK["criteria"]:
            self.assertTrue(criterion["checks"] or criterion["review"], criterion["id"])
            for name in criterion["checks"]:
                self.assertTrue(name == "old_suite" or f"def {name}(" in text, name)
        self.assertEqual(len(TASK["criteria"]), 8)


@has_history
class PairTests(Folder):
    def make(self, **changes):
        return prepare.prepare_pair(TASK, {**SETTINGS, **changes}, self.folder / "pair", "control")

    def test_only_the_skill_differs(self):
        control, treatment = self.make()
        self.assertEqual((control["condition"], treatment["condition"]), ("control", "treatment"))
        a, b = (self.folder / "pair/participants" / run["run_id"] for run in (control, treatment))
        self.assertEqual((a / "PROMPT.md").read_bytes(), (b / "PROMPT.md").read_bytes())
        files, more = common.manifest(a / "workspace"), common.manifest(b / "workspace")
        self.assertEqual(more.keys() - files.keys(), {".claude/skills/roomkit-integrate/SKILL.md"})
        self.assertEqual({name: more[name] for name in files}, files)
        self.assertEqual(common.tree_hash(files), TASK["starter"]["sha256"])

    def test_participants_get_no_condition_and_no_grading(self):
        self.make()
        names = [path.name for path in (self.folder / "pair/participants").rglob("*")]
        for name in ("assignment.json", "record.json", "task.toml", "evaluation.md", "walkthrough.md", ".git"):
            self.assertNotIn(name, names)

    def test_unknown_measurements_start_as_null(self):
        run = self.make()[0]["run_id"]
        record = read_json(self.folder / "pair/private" / run / "record.json")
        for name in ("status", "duration_seconds", "tokens", "interventions"):
            self.assertIsNone(record[name])
        self.assertIsNone(record["settings"]["model"])

    def test_nothing_is_overwritten(self):
        self.make()
        self.refuses("isn't empty", self.make)

    def test_only_a_broken_evaluator_gives_a_second_run(self):
        pair, run = self.folder / "pair", self.make()[1]["run_id"]
        path = pair / "private" / run / "record.json"
        write_json(path, {**read_json(path), "status": "completed"})
        self.refuses("is a result", prepare.replace_run, pair, run)
        write_json(path, {**read_json(path), "status": "infrastructure_failure"})
        new = prepare.replace_run(pair, run)
        listed = {item["run_id"]: item for item in read_json(pair / "private/assignment.json")["runs"]}
        self.assertEqual((listed[run]["replaced_by"], listed[new]["condition"]), (new, "treatment"))
        self.assertTrue(path.exists())

    def test_the_skill_leads_to_no_answer(self):
        text = prepare.sanitized_skill(TASK)
        self.assertNotIn("## Examples", text)
        self.assertIsNone(prepare.MARKERS.search(text))
        self.assertNotIn("](../", text)


class LeakTests(Folder):
    def setUp(self):
        super().setUp()
        (self.folder / "app.py").write_text("x = 1\n")
        self.expected = common.manifest(self.folder)

    def leak(self, words):
        self.assertRegex("; ".join(prepare.leaks(self.folder, self.expected)), words)

    def test_the_starter_alone_is_clean(self):
        self.assertEqual(prepare.leaks(self.folder, self.expected), [])

    def test_anything_else_is_not(self):
        (self.folder / "0001-later.patch").write_text("diff\n")
        self.leak("later.patch shouldn't be there")

    def test_history(self):
        (self.folder / ".git").write_text("gitdir: /somewhere\n")
        self.leak("is history")

    def test_a_link(self):
        (self.folder / "solution").symlink_to("/tmp")
        self.leak("solution is a link")

    def test_a_changed_or_missing_starter(self):
        (self.folder / "app.py").write_text("x = 2\n")
        self.leak("has changed")
        (self.folder / "app.py").unlink()
        self.leak("is missing")

    def test_a_mention_of_the_solution_even_if_it_was_expected(self):
        (self.folder / "app.py").write_text("# See examples/makerroom-integrated\n")
        self.expected = common.manifest(self.folder)
        self.leak("mentions makerroom-integrated")


class ArchiveTests(Folder):
    def archive(self, name, kind=tarfile.REGTYPE):
        data = io.BytesIO()
        with tarfile.open(fileobj=data, mode="w") as tar:
            item = tarfile.TarInfo(name)
            item.type, item.linkname = kind, "/etc/passwd"
            tar.addfile(item, io.BytesIO())
        return data.getvalue()

    def test_a_path_outside_is_refused(self):
        self.refuses("leaves its folder", unpack, self.archive("../escaped"), self.folder / "a")
        self.assertFalse((self.folder / "escaped").exists())

    def test_links_are_refused(self):
        for number, kind in enumerate((tarfile.SYMTYPE, tarfile.LNKTYPE)):
            self.refuses("is a link", unpack, self.archive("x", kind), self.folder / str(number))

    def test_a_missing_commit_says_how_to_get_it(self):
        self.refuses("git fetch --no-tags", export, "0" * 40, "examples/makerroom", self.folder / "a")


class SettingsTests(unittest.TestCase):
    def test_every_setting_is_needed(self):
        self.assertEqual(prepare.check_settings(dict(SETTINGS)), SETTINGS)
        wrong = [{"model": ""}, {"tools": []}, {"kind": "real"}, {"time_limit_minutes": 0}, {"token_budget": 0},
                 {"skill_folder": "../out"}, {"skill_folder": "/etc"}, {"extra": 1}]
        for changes in wrong:
            with self.subTest(changes), self.assertRaises(EvaluationError):
                prepare.check_settings({**SETTINGS, **changes})

    def test_the_example_has_to_be_filled_in(self):
        with self.assertRaisesRegex(EvaluationError, "model isn't filled in"):
            prepare.check_settings(read_json(common.TASKS.parent / "settings.example.json"))
