"""Tries one revision of Frontroom with one of Backroom, in a new environment that is deleted afterwards.

    python3.12 compatibility/probes/frontroom_backroom/run.py --frontroom SHA --backroom 0.1.0b9

It installs from PyPI and GitHub, makes a site with Frontroom's own command, adds one small app, and runs the
checks that come with the site and test_crossing.py. It exits with 0 only if all of that works.
"""

import argparse
import re
import shutil
import subprocess
import sys
import tempfile
import venv
from pathlib import Path

HERE = Path(__file__).resolve().parent
DJANGO, WAGTAIL = "5.2.20", "8.1.1"
SHOW = """
import json, sys, backroom, django, frontroom, wagtail
from importlib.metadata import distribution, version
origin = distribution("frontroom").read_text("direct_url.json")
print(json.dumps({
    "python": sys.version.split()[0], "django": version("Django"), "wagtail": version("wagtail"),
    "backroom": [version("django-backroom"), backroom.__file__],
    "frontroom": [version("frontroom"), frontroom.__file__, json.loads(origin)["vcs_info"]["commit_id"]],
}, indent=2))
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument("--frontroom", required=True, help="a full commit SHA")
    parser.add_argument("--backroom", required=True, help="a version on PyPI")
    options = parser.parse_args()
    if not re.fullmatch(r"[0-9a-f]{40}", options.frontroom):
        parser.error("--frontroom has to be a full SHA, because a branch moves")
    if not re.fullmatch(r"[0-9a-z.]+", options.backroom):
        parser.error("--backroom has to be a version")

    with tempfile.TemporaryDirectory(prefix="roomkit-probe-") as folder:
        work = Path(folder)
        venv.create(work / "env", with_pip=True)
        python = work / "env/bin/python"

        def step(name, *command, cwd=work):
            print(f"== {name}", flush=True)
            result = subprocess.run(command, cwd=cwd, check=False)
            if result.returncode:
                sys.exit(f"Failed at: {name}")

        step("install", python, "-m", "pip", "install", "--quiet", "--disable-pip-version-check",
             f"Django=={DJANGO}", f"wagtail=={WAGTAIL}", f"django-backroom=={options.backroom}",
             f"frontroom @ git+https://github.com/vvangelovski/frontroom@{options.frontroom}")
        step("what is imported", python, "-c", SHOW)
        step("resolved packages", python, "-m", "pip", "freeze")
        site = work / "site"
        step("make a site", work / "env/bin/frontroom", "new", site, "--name", "Probe", "--data", "tools",
             "--copy-app", HERE / "tools")
        add_block(site)
        step("migrations", python, "manage.py", "makemigrations", "tools", "website", cwd=site)
        step("system check", python, "manage.py", "check", cwd=site)
        step("tests", python, "manage.py", "test", "website", cwd=site)
    print("Works.")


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
