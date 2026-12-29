"""Run the exact Python examples in the getting-started guide."""
import re
from pathlib import Path

from django.test import TransactionTestCase
from integration.tests.base import Integrated


class Walkthrough(Integrated, TransactionTestCase):
    def test_guide(self):
        self.assertTrue(__debug__, "Run the tutorial with assertions enabled")
        guide = Path(__file__).resolve().parents[1] / "GETTING_STARTED.md"
        blocks = re.findall(r"^```python\n(.*?)^```", guide.read_text(), re.M | re.S)
        self.assertGreaterEqual(len(blocks), 7)
        scope = {"case": self, "__name__": __name__}
        for number, block in enumerate(blocks, 1):
            exec(compile(block, f"{guide.name} block {number}", "exec"), scope)
