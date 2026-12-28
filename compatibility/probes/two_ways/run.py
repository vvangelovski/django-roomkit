"""Does Makerroom do the same through Engineroom as without it?

    MAKERROOM_DATABASE=postgres PGHOST=localhost PGUSER=postgres \\
      python3.12 compatibility/probes/two_ways/run.py --engineroom SHA

It copies the example, installs it with that commit of Engineroom in a new environment, and does everything twice, once for each
way: the example's own tests, races included, and then integration/tests/observe.py, which writes down what people see and what's
stored. It exits with 0 only if all tests pass and both ways left the same 30 observations.

It isn't part of ops.downstream, and nothing runs it by itself.
"""

import argparse
import difflib
import re
import shutil
import sys
import tempfile
import venv
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from stages import SHA, Stages  # noqa: E402

EXAMPLES = Path(__file__).resolve().parents[3] / "examples"
WAYS = {"direct": "integration.settings", "engineroom": "integration.settings_engineroom"}
OBSERVED = 30  # Fewer would mean that one of the steps didn't get to the end.


def observations(output):
    return re.findall(r"^OBSERVED (.*)$", output, re.MULTILINE)


def compare(direct, engineroom):
    """Why the two aren't the same, or None."""
    if len(direct) != OBSERVED or len(engineroom) != OBSERVED:
        return f"There should be {OBSERVED} observations each way, and there are {len(direct)} and {len(engineroom)}."
    if direct != engineroom:
        return "\n".join(["The two ways differ:", *difflib.unified_diff(direct, engineroom, *WAYS, lineterm="", n=0)])
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument("--engineroom", required=True, help="a full commit SHA")
    parser.add_argument("--json", type=Path, metavar="FILE", help="write how far each step got")
    parser.add_argument("--timeout", type=float, default=600, metavar="SECONDS", help="for each step")
    options = parser.parse_args()
    if not SHA.fullmatch(options.engineroom):
        parser.error("engineroom: a full SHA, because a branch moves")

    with tempfile.TemporaryDirectory(prefix="roomkit-probe-") as folder:
        work = Path(folder)
        stages = Stages("two_ways", options, work, database=True)
        for name in ("makerroom", "makerroom-integrated"):
            shutil.copytree(EXAMPLES / name, work / name, ignore=shutil.ignore_patterns(
                "build", ".venv", "__pycache__", "*.sqlite3", "media"))
        project = work / "makerroom-integrated"
        path = project / "requirements-engineroom.txt"
        text, changed = re.subn(r"(vvangelovski/engineroom@)[0-9a-f]{40}", rf"\g<1>{options.engineroom}", path.read_text())
        if changed != 1:
            sys.exit(f"{path.name} doesn't name one commit of Engineroom any more, so this probe has to be updated.")
        path.write_text(text)
        venv.create(work / "env", with_pip=True)
        python = work / "env/bin/python"
        stages.step("install", "install", python, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", "-r", path)
        stages.installed(python)
        packages = stages.step("resolved packages", "setup", python, "-m", "pip", "freeze")
        if f"engineroom@{options.engineroom}" not in packages:
            sys.exit("Another Engineroom was installed.")
        stages.database(python)
        seen = {}
        for way, settings in WAYS.items():
            stages.step(f"tests, {way}", "tests", python, "manage.py", "test", "-v", "2", "--settings", settings, cwd=project)
            seen[way] = observations(stages.step(f"observations, {way}", "tests", python, "manage.py", "test",
                                                 "integration.tests.observe", "--settings", settings, cwd=project))
        print("== comparison")
        if problem := compare(**seen):
            sys.exit(problem)
        print(f"{OBSERVED} observations, the same both ways.")
        stages.finish()


if __name__ == "__main__":
    main()
