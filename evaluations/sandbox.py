"""Runs a submission where it can't reach the network, the evaluator's files or anybody's credentials.

A submission is somebody else's code, and a temporary folder doesn't hold it back. This uses bubblewrap, so it needs
Linux: `apt install bubblewrap postgresql`. The container gets an empty environment, no network, its own processes, a
PostgreSQL of its own that is gone afterwards, and only the files that are named here. There's no way to run without it.

What it doesn't do: the checks and the submission share a process, so a submission written to cheat could forge a result.
The reviewer reads the code for that.
"""

from __future__ import annotations

import os
import resource
import shutil
import signal
import subprocess
import tempfile
from pathlib import Path

from evaluations.common import RUNNER, EvaluationError

FILE_LIMIT = 256 * 1024 * 1024
LOG_LIMIT = 2 * 1024 * 1024


def postgres_programs() -> Path:
    found = sorted(Path("/usr/lib/postgresql").glob("*/bin/initdb"), key=lambda path: int(path.parts[4]))
    if not found:
        raise EvaluationError("PostgreSQL's server isn't installed: apt install postgresql")
    return found[-1].parent


def installation(environment: Path) -> Path:
    """Where the interpreter of a virtual environment comes from. The environment can have a link to it, or a copy."""
    program = (environment / "bin/python").resolve()
    if program.is_relative_to(environment.resolve()):
        lines = (environment / "pyvenv.cfg").read_text(encoding="utf-8").splitlines()
        settings = {name.strip(): value.strip() for name, _, value in (line.partition("=") for line in lines)}
        if not settings.get("home"):
            raise EvaluationError(f"{environment}/pyvenv.cfg doesn't say where its interpreter comes from")
        program = Path(settings["home"]).resolve() / "python3"
        program = program.resolve() if program.exists() else program
    return program.parents[1]


def command(environment: Path, mounts: list[tuple[Path, str]], out: Path, arguments: list[str]) -> list[str]:
    if not shutil.which("bwrap"):
        raise EvaluationError("bubblewrap isn't installed, and submissions don't run without it: apt install bubblewrap")
    environment = environment.absolute()
    if not (environment / "bin/python").exists():
        raise EvaluationError(f"{environment} isn't a virtual environment")
    system = [("--ro-bind", path, path) for path in ("/usr", "/etc/ld.so.cache", "/etc/localtime") if Path(path).exists()]
    links = [("--symlink", f"usr/{name}", f"/{name}") for name in ("bin", "sbin", "lib", "lib64")]
    # The interpreter can be somewhere else than /usr, as uv puts it.
    home = installation(environment)
    interpreter = []
    if not home.is_relative_to("/usr"):
        interpreter.append(("--ro-bind", home, home))
        # Some of those, such as the ones on GitHub's machines, only find their own library if they're told where it is.
        if any((home / "lib").glob("libpython*.so*")):
            interpreter.append(("--setenv", "LD_LIBRARY_PATH", home / "lib"))
    options = [
        ("--unshare-all",), ("--unshare-user",), ("--uid", "1000"), ("--gid", "1000"), ("--die-with-parent",), ("--new-session",),
        ("--clearenv",), *system, *links, ("--proc", "/proc"), ("--dev", "/dev"),
        ("--size", str(1024 ** 3), "--tmpfs", "/tmp"), *interpreter, ("--ro-bind", environment, environment),
        *(("--ro-bind", path.absolute(), name) for path, name in mounts),
        ("--ro-bind", RUNNER, "/evaluator/runner.py"), ("--ro-bind", out / "passwd", "/etc/passwd"),
        ("--bind", out, "/out"), ("--chdir", "/tmp"),
        ("--setenv", "PATH", f"{postgres_programs()}:/usr/bin"), ("--setenv", "HOME", "/tmp"),
        ("--setenv", "LANG", "C.UTF-8"), ("--setenv", "PYTHONDONTWRITEBYTECODE", "1"),
    ]
    return ["bwrap", *(str(part) for option in options for part in option),
            str(environment / "bin/python"), *arguments]


def run(environment: Path, mounts: list[tuple[Path, str]], arguments: list[str], timeout: float) -> dict:
    """Returns how it ended, what it wrote to /out/results.json, and its log."""
    with tempfile.TemporaryDirectory(prefix="roomkit-run-") as folder:
        out = Path(folder)
        out.chmod(0o777)
        (out / "passwd").write_text("evaluator:x:1000:1000::/tmp:/bin/sh\n")
        parts = command(environment, mounts, out, arguments)
        with (out / "log.txt").open("wb") as log:
            process = subprocess.Popen(
                parts, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True, env={"PATH": os.environ["PATH"]},
                preexec_fn=lambda: resource.setrlimit(resource.RLIMIT_FSIZE, (FILE_LIMIT, FILE_LIMIT)))
            try:
                status = "completed" if process.wait(timeout) == 0 else "crashed"
            except subprocess.TimeoutExpired:
                status = "timed_out"
            finally:
                # The first process of the container ends, and takes everything that's in it along.
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                process.wait()
        results = out / "results.json"
        # It was written in there, so it's read like any other text from outside.
        text = results.read_text(errors="replace") if results.is_file() and not results.is_symlink() else ""
        with (out / "log.txt").open("rb") as log:
            shown = log.read(LOG_LIMIT).decode(errors="replace")
        return {"status": status, "exit": process.returncode, "results": text, "log": shown}
