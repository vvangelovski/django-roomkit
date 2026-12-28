import tempfile
import unittest
from pathlib import Path

from ops.inventory import InventoryError, load_inventory

GOOD = """
[[projects]]
slug = "example/one"
test_workflows = [".github/workflows/ci.yml"]
supplementary_workflows = [".github/workflows/full.yml"]
skill_paths = ["src/one/SKILL.md"]
"""


class InventoryTests(unittest.TestCase):
    def load(self, text):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "inventory.toml"
            path.write_text(text)
            return load_inventory(path)

    def refuse(self, text, expected):
        with self.assertRaisesRegex(InventoryError, expected):
            self.load(text)

    def test_reads_roles_and_skill_paths(self):
        [project] = self.load(GOOD)
        self.assertEqual(project.slug, "example/one")
        self.assertEqual(project.test_workflows, (".github/workflows/ci.yml",))
        self.assertEqual(project.supplementary_workflows, (".github/workflows/full.yml",))
        self.assertEqual(project.skill_paths, ("src/one/SKILL.md",))

    def test_a_project_without_ci_or_skills_has_to_say_so(self):
        self.refuse('[[projects]]\nslug = "example/one"\n', "test_workflows")

    def test_empty_lists_are_an_explicit_statement(self):
        [project] = self.load('[[projects]]\nslug = "e/o"\ntest_workflows = []\nskill_paths = []\n')
        self.assertEqual(project.test_workflows, ())

    def test_refuses_broken_or_unsafe_input(self):
        self.refuse("projects = [", "TOML")
        self.refuse("", "no projects")
        self.refuse(GOOD + GOOD, "twice")
        self.refuse(GOOD.replace("example/one", "../one"), "slug")
        self.refuse(GOOD.replace("example/one", "one"), "slug")
        self.refuse(GOOD.replace("src/one/SKILL.md", "../SKILL.md"), "skill_paths")
        self.refuse(GOOD.replace(".github/workflows/ci.yml", "ci.yml"), "test_workflows")
        self.refuse(GOOD + 'test_workflow = ["x"]\n', "test_workflow")
        self.refuse(GOOD.replace("full.yml", "ci.yml"), "both")

    def test_a_missing_file_is_an_inventory_error(self):
        with self.assertRaises(InventoryError):
            load_inventory(Path("/nowhere/inventory.toml"))

    def test_the_real_inventory_names_the_five_projects(self):
        slugs = [p.slug for p in load_inventory(Path(__file__).parents[1] / "inventory.toml")]
        self.assertEqual(slugs, [
            "vvangelovski/django-backroom", "vvangelovski/frontroom",
            "vvangelovski/engineroom", "vvangelovski/fieldroom", "vvangelovski/ledgerroom",
        ])
