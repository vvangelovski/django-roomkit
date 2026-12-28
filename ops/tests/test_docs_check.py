import tempfile
import unittest
from pathlib import Path

from ops.docs_check import check

SKILL = "---\nname: {}\ndescription: Use when somebody asks.\n---\n\n# A skill\n"
SPEC = """# Spec

## Rules

| ID | Rule | How to see it |
|---|---|---|
| AB-01 | One. | Look. |
| AB-02 | Two. | Look. |

## Traceability

| ID | Status | Test |
|---|---|---|
| AB-01 | tested | `app.tests.test_one.OneTests.test_ab_01_works` |
| AB-02 | planned | |
"""
TESTS = "class OneTests:\n    def test_ab_01_works(self):\n        pass\n"


class DocsCheckTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.write("skills/one/SKILL.md", SKILL.format("one"))
        self.write("example/SPEC.md", SPEC)
        self.write("example/app/tests/test_one.py", TESTS)

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def problem(self, expected):
        problems = check(self.root)
        self.assertEqual(len(problems), 1, problems)
        self.assertIn(expected, problems[0])

    def test_good_documents_have_no_problems(self):
        self.assertEqual(check(self.root), [])

    def test_a_skill_has_the_name_of_its_folder(self):
        self.write("skills/one/SKILL.md", SKILL.format("two"))
        self.problem("folder")

    def test_a_skill_needs_front_matter_and_a_description(self):
        self.write("skills/one/SKILL.md", "# A skill\n")
        self.problem("front matter")
        self.write("skills/one/SKILL.md", "---\nname: one\ndescription:\n---\n")
        self.problem("description")

    def test_a_skill_folder_needs_the_file(self):
        (self.root / "skills/two").mkdir()
        self.problem("SKILL.md")

    def test_local_links_have_to_lead_somewhere(self):
        self.write("a.md", "[x](example/SPEC.md#rules) [y](https://example.com/z) `[c](code.md)`\n```\n[d](code.md)\n```\n")
        self.assertEqual(check(self.root), [])
        self.write("a.md", "[x](missing.md)\n")
        self.problem("missing.md")

    def test_our_own_commands_have_to_exist(self):
        self.write("ops/health.py", "")
        self.write("a.md", "```sh\npython3 -m ops.health --live\npython3.12 -m pip install x\npython manage.py test\n```\n")
        self.assertEqual(check(self.root), [])
        self.write("a.md", "```sh\npython3.12 compatibility/probes/gone/run.py --x\n```\n")
        self.problem("probes/gone/run.py")
        self.write("a.md", "Run `python3 -m ops.gone`.\n")
        self.problem("ops.gone")

    def test_every_rule_is_traced_and_nothing_else_is(self):
        self.write("example/SPEC.md", SPEC.replace("| AB-02 | planned | |\n", ""))
        self.problem("AB-02")
        self.write("example/SPEC.md", SPEC + "| AB-03 | planned | |\n")
        self.problem("AB-03")

    def test_a_tested_rule_names_a_test_that_exists_and_has_its_id(self):
        self.write("example/SPEC.md", SPEC.replace("test_ab_01_works", "test_ab_01_gone"))
        self.problem("test_ab_01_gone")
        self.write("example/SPEC.md", SPEC.replace("| AB-02 | planned | |", "| AB-02 | tested | |"))
        self.problem("names no test")
        self.write("example/SPEC.md", SPEC.replace(
            "| AB-02 | planned | |", "| AB-02 | tested | `app.tests.test_one.OneTests.test_ab_01_works` |"))
        self.problem("ab_02")

    def test_a_status_is_tested_or_planned(self):
        self.write("example/SPEC.md", SPEC.replace("planned", "done"))
        self.problem("done")

    def test_this_repository(self):
        self.assertEqual(check(Path(__file__).parents[2]), [])
