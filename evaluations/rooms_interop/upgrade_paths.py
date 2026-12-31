"""Build explicit, per-process import paths for the two staged Room sets."""

import os
import subprocess
import sys
from importlib import import_module
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = Path(
    os.environ.get("ROOMS_SOURCES", HERE.parents[1] / "build" / "rooms-interop")
).resolve()
OLD = ROOT / "refs"
NEW = ROOT / "new"
TARGET = {line.split()[0] for line in (HERE / "candidate.txt").read_text().splitlines()}
LAYOUT = {
    "backroom": "django-backroom/src",
    "frontroom": "frontroom/src",
    "engineroom": "engineroom/src",
    "fieldroom": "fieldroom/django-fieldroom/src",
    "flowroom": "flowroom",
    "decisionroom": "decisionroom",
    "ledgerroom": "ledgerroom",
    "storeroom": "storeroom",
    "mailroom": "mailroom",
}


def roots(profile: str) -> dict[str, Path]:
    if profile not in ("old", "mixed", "new"):
        raise ValueError(profile)
    result = {}
    for name, layout in LAYOUT.items():
        updated = profile == "new" or (profile == "mixed" and name == "decisionroom")
        if updated and name in TARGET:
            result[name] = NEW / layout
        else:
            result[name] = OLD / layout
    return result


def environment(profile: str, host: Path) -> dict[str, str]:
    return dict(
        os.environ,
        PYTHONPATH=os.pathsep.join(map(str, [host, *roots(profile).values()])),
        DJANGO_SETTINGS_MODULE="quality_lab.settings",
        PYTHONDONTWRITEBYTECODE="1",
    )


def verify(profile: str) -> None:
    for folder, pins in (
        (OLD, HERE / "findings/revisions.txt"),
        (NEW, HERE / "candidate.txt"),
    ):
        for line in pins.read_text().splitlines():
            repo, rev = line.split()
            actual_rev = subprocess.check_output(
                ["git", "rev-parse", "HEAD"], cwd=folder / repo, text=True
            ).strip()
            if actual_rev != rev:
                raise RuntimeError(f"Wrong revision for {repo}: {actual_rev}")
    for name, base in roots(profile).items():
        module = import_module(name)
        actual = Path(str(module.__file__)).resolve()
        if actual.parent != (base / name).resolve():
            raise RuntimeError(f"wrong {name}: {actual}")
        print(profile, name, actual)


if __name__ == "__main__":
    os.execve(
        sys.executable,
        [sys.executable, *sys.argv[2:]],
        environment(sys.argv[1], Path(__file__).resolve().parent),
    )
