"""Tries Engineroom's own example of a client that finds out what it can do, only through its public commands.

    MAKERROOM_DATABASE=postgres PGHOST=localhost PGUSER=postgres \\
      python3.12 compatibility/probes/engineroom_discovery/run.py --engineroom SHA

It gets that commit, installs it in a new environment, makes a database that is deleted afterwards, and then types at the
client like a person: an empty queue, a job that somebody assigns meanwhile, a mistake at one field, a third choice that the
form didn't have before, and people who mustn't see the job. The third choice is the change that Engineroom's
docs/milestone-3.md describes, made in the copy.

It's an experiment. It isn't part of ops.downstream, nothing runs it by itself, and Engineroom calls the format of its
messages an experiment too. This looks only at what the terminal shows and at how many inspections are stored.
"""

import argparse
import hashlib
import os
import subprocess
import sys
import tempfile
import uuid
import venv
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from stages import DATABASE, PRIVATE, SHA  # noqa: E402

REPOSITORY = "https://github.com/vvangelovski/engineroom"
DJANGO, PSYCOPG = "5.2.20", "3.3.11"
JOB, NOTHING, QUEUE = "Compressor", "There's nothing here for you.", "Nothing here now."
CLIENT = ("client.py", "terminal.py", "host.py", "catalog.py")
COUNT = "from workorders.models import Inspection as I; print('stored', sorted(I.objects.values_list('result', flat=True)))"
CHANGES = (
    ('        REPAIR = "repair", "Needs repair"\n',
     '        REPAIR = "repair", "Needs repair"\n        NO_ACCESS = "no_access", "Unable to access"\n'),
    ('            {"notes": ValidationError("Describe the repair.", code="required")}\n        )\n',
     '            {"notes": ValidationError("Describe the repair.", code="required")}\n        )\n'
     '    if result == Inspection.Result.NO_ACCESS and not notes:\n        raise ValidationError(\n'
     '            {"notes": ValidationError("Explain what was in the way.", code="required")}\n        )\n'),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument("--engineroom", required=True, help="a full commit SHA")
    options = parser.parse_args()
    if not SHA.fullmatch(options.engineroom):
        parser.error("engineroom: a full SHA, because a branch moves")
    if os.environ.get("MAKERROOM_DATABASE") != "postgres":
        parser.error("this needs a PostgreSQL that you can create databases on")

    # A name that nobody has, so that nothing of yours can be meant.
    database = f"roomkit_probe_{uuid.uuid4().hex[:12]}"
    own = {name: value for name, value in os.environ.items() if name.startswith("PG") or not PRIVATE.search(name)}
    environment = {**own, "DATABASE": "postgres", "PGDATABASE": database, "GIT_TERMINAL_PROMPT": "0"}

    def step(name, *command, cwd=None, typed="", quiet=False):
        print(f"== {name}", flush=True)
        result = subprocess.run([str(part) for part in command], env=environment, cwd=cwd, text=True, input=typed,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=300, check=False)
        if result.returncode:
            print(result.stdout)
            sys.exit(f"Failed at: {name}")
        if not quiet:
            print(result.stdout.strip(), flush=True)
        return result.stdout

    def expect(output, *there, never=()):
        for text in there:
            if text not in output:
                sys.exit(f"This should be there: {text}")
        for text in never:
            if text in output:
                sys.exit(f"This shouldn't be there: {text}")

    with tempfile.TemporaryDirectory(prefix="roomkit-probe-") as folder:
        work = Path(folder)
        source, project = work / "engineroom", work / "engineroom/examples/inspections"
        step("get the commit", "git", "init", "--quiet", source)
        step("fetch", "git", "-C", source, "fetch", "--quiet", "--depth", "1", REPOSITORY, options.engineroom)
        step("check it out", "git", "-C", source, "checkout", "--quiet", "FETCH_HEAD")
        expect(step("which commit", "git", "-C", source, "rev-parse", "HEAD"), options.engineroom)
        venv.create(work / "env", with_pip=True)
        python = work / "env/bin/python"
        step("install", python, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", source, f"Django=={DJANGO}",
             f"psycopg[binary]=={PSYCOPG}")
        step("versions", python, "-c", "import sys, django; from importlib.metadata import version as v; "
                                       "print('Python', sys.version.split()[0], 'Django', django.__version__, 'engineroom', v('engineroom'))")
        step("database", python, "-c", DATABASE)
        client = [hashlib.sha256((project / "explorer" / name).read_bytes()).hexdigest() for name in CLIENT]

        def manage(name, *arguments, **options):
            return step(name, python, "manage.py", *arguments, cwd=project, **options)

        def look(name, profile, *lines):
            return manage(name, "explore_operations", "--profile", profile, typed="".join(f"{line}\n" for line in lines))

        step("make a database", "createdb", database)
        try:
            manage("migrate", "migrate", "-v", "0")
            # Its output has a made-up partner's token in it, which nobody needs to keep.
            manage("people", "explore_demo", "setup", quiet=True)

            expect(look("AN EMPTY QUEUE: they find it, and nothing is in it", "technician-demo", "1", "b", "q"),
                   "Your jobs", QUEUE, never=[JOB])
            expect(look("somebody who belongs nowhere doesn't find the queue", "visitor-demo", "q"), NOTHING, never=["Your jobs"])

            manage("a supervisor assigns a job", "explore_demo", "assign")
            expect(look("A NEW RECORD, AND A MISTAKE AT ONE FIELD: a repair without notes", "technician-demo",
                        "1", "1", "1", "2", "", "y", "/cancel", "b", "b", "q"),
                   JOB, "Record an inspection", "This wasn't saved:\n  Notes: Describe the repair.", never=["Saved.", "Unable to access"])
            expect(manage("nothing was stored", "shell", "-v", "0", "-c", COUNT), "stored []")

            expect(look("NOT THEIRS: a visitor, now that there is a job", "visitor-demo", "q"), NOTHING, never=[JOB, "Your jobs"])
            expect(look("a technician of the other workspace", "south-technician-demo", "1", "b", "q"), "Crane", never=[JOB])

            models = project / "workorders/models.py"
            text = models.read_text()
            for old, new in CHANGES:
                if text.count(old) != 1:
                    sys.exit("The example has changed, so this probe has to be updated.")
                text = text.replace(old, new)
            models.write_text(text)
            manage("a third result, in models.py only", "makemigrations", "workorders", "-v", "0")
            manage("migrate again", "migrate", "-v", "0")
            expect(look("A CHANGED LIST OF CHOICES, with the same client", "technician-demo",
                        "1", "1", "1", "3", "", "y", "", "Locked gate", "y", "b", "b", "q"),
                   "  3  Unable to access", "This wasn't saved:\n  Notes: Explain what was in the way.", "Saved.")
            expect(manage("stored once", "shell", "-v", "0", "-c", COUNT), "stored ['no_access']")
            if client != [hashlib.sha256((project / "explorer" / name).read_bytes()).hexdigest() for name in CLIENT]:
                sys.exit("The client was changed too.")

            manage("another job", "explore_demo", "assign")
            manage("the technician leaves", "explore_demo", "leave")
            expect(look("NOT THEIRS ANY MORE: the job is still assigned to them", "technician-demo", "q"), NOTHING, never=[JOB, "Your jobs"])
        finally:
            subprocess.run(["dropdb", "--if-exists", database], check=False, env=environment)
    print("Every step showed what it should.")


if __name__ == "__main__":
    main()
