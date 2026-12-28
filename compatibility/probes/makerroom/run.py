"""Tries Makerroom's two pages with one revision of Frontroom and one of Backroom, races included.

    MAKERROOM_DATABASE=postgres PGHOST=localhost PGUSER=postgres \\
      python3.12 compatibility/probes/makerroom/run.py --frontroom SHA --backroom 0.1.0b9

It installs the versions in examples/makerroom-integrated/requirements.txt, except for what you name, in a new environment that
is deleted afterwards. The tests make a database of their own and delete it. Without PostgreSQL the races are skipped, and
then this shows nothing about them. It exits with 0 only if everything works.
"""

import argparse
import re
import shutil
import sys
import tempfile
import venv
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from stages import Stages, add_options, requirements  # noqa: E402

EXAMPLES = Path(__file__).resolve().parents[3] / "examples"


def main():
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    add_options(parser, "pinned", "pinned")
    parser.add_argument("--loose", action="store_true", help="let pip choose everything that isn't named")
    options = parser.parse_args()
    pins = {}
    for line in (EXAMPLES / "makerroom-integrated/requirements.txt").read_text().splitlines():
        if line and not line.startswith("#"):
            pins[re.match(r"[\w.-]+", line)[0]] = line
    for name in ("django", "wagtail"):
        if getattr(options, name) == "pinned":
            setattr(options, name, re.search(r"==(.+)", pins[{"django": "Django"}.get(name, name)])[1])
    try:
        wanted = requirements(options)
    except ValueError as error:
        parser.error(str(error))
    # Loose, only what the project needs by itself is asked for.
    base = {name: line for name, line in pins.items() if not options.loose or name in ("psycopg", "psycopg-binary")}

    with tempfile.TemporaryDirectory(prefix="roomkit-probe-") as folder:
        work = Path(folder)
        stages = Stages("makerroom", options, work, database=True)
        for name in ("makerroom", "makerroom-integrated"):
            shutil.copytree(EXAMPLES / name, work / name, ignore=shutil.ignore_patterns(
                "build", ".venv", "__pycache__", "*.sqlite3", "media"))
        (work / "requirements.txt").write_text("\n".join({**base, **wanted}.values()) + "\n")
        venv.create(work / "env", with_pip=True)
        python, project = work / "env/bin/python", work / "makerroom-integrated"
        stages.step("install", "install", python, "-m", "pip", "install", "--quiet", "--disable-pip-version-check",
                    "-r", work / "requirements.txt")
        stages.installed(python)
        stages.step("resolved packages", "setup", python, "-m", "pip", "freeze")
        stages.database(python)
        stages.step("system check", "setup", python, "manage.py", "check", cwd=project)
        stages.step("tests", "tests", python, "manage.py", "test", "-v", "2", cwd=project)
        stages.finish()


if __name__ == "__main__":
    main()
