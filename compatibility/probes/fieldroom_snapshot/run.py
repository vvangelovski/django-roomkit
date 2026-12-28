"""Tries the Django package of one revision of Fieldroom: what it says it offers, and one person's own records.

    python3.12 compatibility/probes/fieldroom_snapshot/run.py --fieldroom SHA

It installs only that package and Django in a new environment that is deleted afterwards, and starts the small project beside this
file, which declares one model through Fieldroom's public names. It only reads: there are no actions, no app, no Rust and no
phone. SQLite. It isn't part of ops.downstream. ops.preview runs it if it's given a commit of Fieldroom.
"""

import argparse
import shutil
import sys
import tempfile
import venv
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from stages import SHA, Stages, add_common, requirement  # noqa: E402

DJANGO = "5.2.20"


def main():
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument("--fieldroom", required=True, help="a full commit SHA")
    parser.add_argument("--django", default=DJANGO)
    add_common(parser)
    options = parser.parse_args()
    if not SHA.fullmatch(options.fieldroom):
        parser.error("fieldroom: a full SHA, because a branch moves")
    try:
        wanted = [requirement("Django", options.django, "django/django"),
                  requirement("django-fieldroom", options.fieldroom, "vvangelovski/fieldroom") + "#subdirectory=django-fieldroom"]
    except ValueError as error:
        parser.error(str(error))

    with tempfile.TemporaryDirectory(prefix="roomkit-probe-") as folder:
        work = Path(folder)
        stages = Stages("fieldroom_snapshot", options, work, database=False)
        venv.create(work / "env", with_pip=True)
        python, site = work / "env/bin/python", work / "site"
        stages.install(python, *wanted)
        stages.installed(python, ["Django=django", "django-fieldroom=fieldroom"])
        stages.database(python)
        shutil.copytree(HERE / "project", site, ignore=shutil.ignore_patterns("__pycache__"))
        stages.step("migrations", "setup", python, "manage.py", "makemigrations", "work", cwd=site)
        stages.step("system check", "setup", python, "manage.py", "check", cwd=site)
        stages.tests("tests", python, cwd=site)
        stages.finish()


if __name__ == "__main__":
    main()
