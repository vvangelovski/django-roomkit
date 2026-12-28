"""Tries one revision of Frontroom with one of Backroom, in a new environment that is deleted afterwards.

    python3.12 compatibility/probes/frontroom_backroom/run.py --frontroom SHA --backroom 0.1.0b9

It installs from PyPI and GitHub, makes a site with Frontroom's own command, adds one small app, and runs the
checks that come with the site and test_crossing.py. It exits with 0 only if all of that works.
"""

import argparse
import shutil
import sys
import tempfile
import venv
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from stages import Stages, add_options, requirements  # noqa: E402

DJANGO, WAGTAIL = "5.2.20", "8.1.1"


def main():
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    add_options(parser, DJANGO, WAGTAIL)
    options = parser.parse_args()
    try:
        wanted = requirements(options)
    except ValueError as error:
        parser.error(str(error))

    with tempfile.TemporaryDirectory(prefix="roomkit-probe-") as folder:
        work = Path(folder)
        stages = Stages("frontroom_backroom", options, work, database=False)
        step = stages.step
        venv.create(work / "env", with_pip=True)
        python = work / "env/bin/python"
        step("install", "install", python, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", *wanted.values())
        stages.installed(python)
        step("resolved packages", "setup", python, "-m", "pip", "freeze")
        stages.database(python)
        site = work / "site"
        step("make a site", "setup", work / "env/bin/frontroom", "new", site, "--name", "Probe", "--data", "tools",
             "--copy-app", HERE / "tools")
        add_block(site)
        step("migrations", "setup", python, "manage.py", "makemigrations", "tools", "website", cwd=site)
        step("system check", "setup", python, "manage.py", "check", cwd=site)
        step("tests", "tests", python, "manage.py", "test", "website", "-v", "2", cwd=site)
        stages.finish()


def add_block(site):
    shutil.copy(HERE / "blocks.py", site / "website/blocks.py")
    shutil.copy(HERE / "test_crossing.py", site / "website/test_crossing.py")
    templates = site / "website/templates/website"
    templates.mkdir(parents=True, exist_ok=True)
    shutil.copy(HERE / "tools.html", templates / "tools.html")
    models = site / "website/models.py"
    text = models.read_text()
    changed = text.replace('("picture", ImageBlock()),', '("picture", ImageBlock()),\n            ("tools", ToolsBlock()),')
    if changed == text:
        sys.exit("Frontroom's template for a site has changed, so this probe has to be updated.")
    models.write_text(changed.replace("\n\nclass ", "\nfrom .blocks import ToolsBlock\n\n\nclass ", 1))


if __name__ == "__main__":
    main()
