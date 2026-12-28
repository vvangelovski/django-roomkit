"""Does Makerroom do the same through Engineroom as without it?

    MAKERROOM_DATABASE=postgres PGHOST=localhost PGUSER=postgres \\
      python3.12 compatibility/probes/two_ways/run.py --engineroom SHA

It copies the example, installs it with that commit of Engineroom in a new environment, and does everything twice, once for each
way: the example's own tests, races included, and then integration/tests/observe.py, which writes down what people see and what's
stored. It exits with 0 only if all tests pass and both ways left the same 30 observations.

The other packages are those of requirements-engineroom.txt, except for what you name. It isn't part of ops.downstream. ops.preview
runs it if it's given a commit of Engineroom.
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

from stages import IMPORTED, SHA, Stages, add_common, pins, requirement  # noqa: E402

EXAMPLES = Path(__file__).resolve().parents[3] / "examples"
REPOSITORIES = {"Django": "django/django", "wagtail": None, "django-backroom": "vvangelovski/django-backroom",
                "frontroom": "vvangelovski/frontroom", "engineroom": "vvangelovski/engineroom"}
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
    for name in ("frontroom", "backroom", "django", "wagtail"):
        parser.add_argument(f"--{name}", help="another one than in requirements-engineroom.txt")
    add_common(parser)
    options = parser.parse_args()
    if not SHA.fullmatch(options.engineroom):
        parser.error("engineroom: a full SHA, because a branch moves")
    wanted = pins(EXAMPLES / "makerroom-integrated/requirements-engineroom.txt")
    try:
        for name, repository in REPOSITORIES.items():
            if asked := getattr(options, {"Django": "django", "django-backroom": "backroom"}.get(name, name)):
                wanted[name] = requirement(name, asked, repository)
    except ValueError as error:
        parser.error(str(error))

    with tempfile.TemporaryDirectory(prefix="roomkit-probe-") as folder:
        work = Path(folder)
        stages = Stages("two_ways", options, work, database=True)
        for name in ("makerroom", "makerroom-integrated"):
            shutil.copytree(EXAMPLES / name, work / name, ignore=shutil.ignore_patterns(
                "build", ".venv", "__pycache__", "*.sqlite3", "media"))
        project = work / "makerroom-integrated"
        path = work / "requirements.txt"
        path.write_text("\n".join(wanted.values()) + "\n")
        venv.create(work / "env", with_pip=True)
        python = work / "env/bin/python"
        stages.install(python, "-r", path)
        stages.installed(python, [*IMPORTED, "engineroom=engineroom"])
        if stages.result["installed"]["engineroom"]["commit"] != options.engineroom:
            sys.exit("Another Engineroom was installed.")
        stages.database(python)
        seen = {}
        for way, settings in WAYS.items():
            stages.tests(f"tests, {way}", python, "--settings", settings, cwd=project)
            seen[way] = observations(stages.tests(f"observations, {way}", python, "integration.tests.observe", "--settings", settings,
                                                  cwd=project))
        print("== comparison")
        if problem := compare(**seen):
            stages.differs("comparison", problem)
        print(f"{OBSERVED} observations, the same both ways.")
        stages.finish()


if __name__ == "__main__":
    main()
