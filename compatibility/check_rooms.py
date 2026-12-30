"""Check a clean installation of the requested Git and PyPI pins before running Makerroom."""
import argparse
import json
import re
from importlib.metadata import distribution
from pathlib import Path

projects = {
    "django-backroom": "django-backroom",
    "frontroom": "frontroom",
    "engineroom": "engineroom",
    "ledgerroom": "ledgerroom",
    "django-fieldroom": "fieldroom",
}
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--extensions", action="store_true")
pins = Path(__file__).with_name("rooms.txt").read_text().splitlines()
if parser.parse_args().extensions:
    projects.update({"django-mailroom": "mailroom", "django-storeroom": "storeroom"})
    pins.extend(Path(__file__).with_name("extensions.txt").read_text().splitlines())
remaining = projects.copy()
for line in pins:
    if line.startswith("ledgerroom=="):
        remaining.pop("ledgerroom")
        version = line.removeprefix("ledgerroom==")
        package = distribution("ledgerroom")
        if package.version != version or package.read_text("direct_url.json") is not None:
            raise SystemExit(f"Expected an index installation of {line}")
        print("ledgerroom", package.version, "index")
        continue
    name, ref = line.split(" @ git+")
    repo = remaining.pop(name)
    url = f"https://github.com/vvangelovski/{repo}"
    subdir = "django-fieldroom" if repo == "fieldroom" else None
    suffix = "#subdirectory=django-fieldroom" if subdir else ""
    sha = ref.split("@")[-1].split("#")[0]
    if not re.fullmatch("[0-9a-f]{40}", sha) or ref != f"{url}@{sha}{suffix}":
        raise SystemExit(f"Invalid pin for {name}")
    package = distribution(name)
    source = json.loads(package.read_text("direct_url.json") or "{}")
    vcs = source.get("vcs_info", {})
    if (source.get("url") != url or source.get("subdirectory") != subdir
            or vcs.get("vcs") != "git" or vcs.get("commit_id") != sha):
        raise SystemExit(f"Installed {name} does not match {ref}")
    print(name, package.version, sha)
if remaining:
    raise SystemExit(f"Missing pins for {sorted(remaining)}")
