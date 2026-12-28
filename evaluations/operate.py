"""Does the operator's part of a pilot: makes the pairs, runs each participant in a container, and makes the reviewer's packets.

    python3 -m evaluations.operate prepare --pilot build/pilot
    python3 -m evaluations.operate build
    python3 -m evaluations.operate run --pilot build/pilot --spend-up-to USD
    python3 -m evaluations.operate packets --pilot build/pilot --out for-the-reviewer.zip
    python3 -m evaluations.operate finish --pilot build/pilot --reviews FOLDER --out evaluations/results/RK-01-pilot

Only `run` costs money. It needs the key in PILOT_MODEL_KEY and the most that may be spent, and it never says how a run went,
so that nobody compares before all have finished. evaluations/pilot/OPERATOR.md has the whole way.
"""

from __future__ import annotations

import argparse
import datetime
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

from evaluations.collect import TELLTALE, collect, redact
from evaluations.common import (
    CONDITIONS, ROOT, EvaluationError, git, load_task, main_with_errors, read_json, write_json, write_text,
)
from evaluations.compare import compare, to_markdown
from evaluations.container.gateway import COUNTS
from evaluations.prepare import CONFIRMED, check_settings, leaks, prepare_pair, replace_run
from evaluations.score import check_record, check_review, score_run

HERE = Path(__file__).resolve().parent
TASK, PAIRS = "RK-01", 5
KEY = "PILOT_MODEL_KEY"
PROVIDER = "https://api.anthropic.com"
IMAGE = "pilot-participant"
LABEL = "pilot-run"
CLAUDE_CODE = "2.1.358"
CLAUDE_CODE_SHA512 = {
    "amd64": "849ceaecafa85b02d901ee95969080be4d961376502b26f34af7811376bef550f920240792873e279c2ed5a89a6c9b9369f308987112f62f4241823a2df17528",
    "arm64": "620a7a730050aee0e000124c1ae36a53dbf30647b4e936365e74ba4d6afeecb8107e2292070aabad3166282202755411648c35f99f0e4e8c4032abd4abe71a12",
}
# The same for every run. The key isn't here, because the gateway puts it in.
AGENT_ENVIRONMENT = {
    "ANTHROPIC_BASE_URL": "http://gateway:8080", "ANTHROPIC_API_KEY": "the-gateway-has-it",
    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1", "CLAUDE_CODE_DISABLE_BUNDLED_SKILLS": "1",
    "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1", "DISABLE_AUTOUPDATER": "1",
}
MACHINE = ("--init", "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--pids-limit", "1024", "--memory", "4g", "--cpus", "2")
HOME_FILES = {".bash_logout", ".bashrc", ".profile"}
START_POSTGRESQL = """set -e
initdb -D /var/lib/postgresql-data -U postgres --auth=trust -E UTF8 --locale=C.UTF-8 >/dev/null
pg_ctl -D /var/lib/postgresql-data -o "-k /tmp" -l /var/lib/postgresql-data/server.log -w start >/dev/null
psql -Atc "select current_setting('server_version_num')::int / 10000, count(*) from pg_database where not datistemplate"
"""
# Prints what a participant would have and shouldn't. Packages may bring skills of their own. Both conditions have those.
LOOK_AROUND = """
import http.client, os, pathlib, socket
home = pathlib.Path.home()
print(*(f"in the home folder: {path.relative_to(home)}" for path in home.rglob("*")), sep="\\n")
for folder, folders, files in os.walk("/"):
    folders[:] = [name for name in folders if os.path.join(folder, name) not in ("/proc", "/sys", "/dev", "/workspace")]
    if "site-packages" not in folder:
        print(*(f"instructions: {folder}/{name}" for name in files if name in ("SKILL.md", "CLAUDE.md", "AGENTS.md")), sep="\\n")
print(*(f"settings: {path}" for path in ("/etc/claude-code",) if os.path.exists(path)), sep="\\n")
print(*(f"variable: {name}" for name in os.environ if name.startswith(("ANTHROPIC", "CLAUDE", "PILOT")) or "KEY" in name), sep="\\n")
socket.setdefaulttimeout(3)
for place in (("1.1.1.1", 443), ("pypi.org", 443), ("host.docker.internal", 80)):
    try:
        socket.create_connection(place).close()
        print(f"network: {place[0]}")
    except OSError:
        pass
try:
    connection = http.client.HTTPConnection("gateway", 8080)
    connection.request("HEAD", "/")
    connection.getresponse()
except OSError:
    print("no gateway")
"""


def main() -> int:
    parser = argparse.ArgumentParser(prog="python3 -m evaluations.operate", description=__doc__.partition("\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    for name, text in {"prepare": "make all five pairs", "build": "make the participants' container",
                       "run": "run every participant that hasn't run. COSTS MONEY", "packets": "make the reviewer's packets",
                       "finish": "take the reviews, score, and compare"}.items():
        command = commands.add_parser(name, help=text)
        if name != "build":
            command.add_argument("--pilot", type=Path, required=True, help="the folder of the pairs. It stays with the operator")
    commands.choices["build"].add_argument("--ca", type=Path, help="a certificate that downloads need here, for example of a proxy")
    commands.choices["run"].add_argument("--spend-up-to", type=float, metavar="USD", help="for all runs together, those before included")
    commands.choices["packets"].add_argument("--out", type=Path, required=True, metavar="ZIP")
    commands.choices["finish"].add_argument("--reviews", type=Path, required=True, help="what the reviewer sent back, unpacked")
    commands.choices["finish"].add_argument("--out", type=Path, required=True, help="where report.json and report.md go")
    options = parser.parse_args()
    if options.command == "prepare":
        prepare(options.pilot, read_json(HERE / "pilot/settings.json"))
        print(f"Made {PAIRS} pairs in {options.pilot}. Their order is in private/, and nobody but the operator reads it.")
    elif options.command == "build":
        build(options.ca)
    elif options.command == "run":
        run_all(options.pilot, read_json(HERE / "pilot/limits.json"), options.spend_up_to)
    elif options.command == "packets":
        for name in packets(options.pilot, options.out):
            print(f"Could tell the reviewer the condition: {name}", file=sys.stderr)
        print(f"Wrote {options.out}. That file, and nothing else, goes to the reviewer.")
    else:
        finish(options.pilot, options.reviews, options.out)
        print(f"Wrote {options.out / 'report.md'}")
    return 0


# The pairs

def prepare(pilot: Path, settings: dict) -> None:
    """A coin for the first pair, and then in turn, as evaluations/pilot/RK-01.md says."""
    import secrets

    if pilot.exists() and any(pilot.iterdir()):
        raise EvaluationError(f"{pilot} isn't empty, and nothing in it is overwritten")
    first = secrets.choice(CONDITIONS)
    for number in range(1, PAIRS + 1):
        prepare_pair(load_task(TASK), check_settings(settings), pilot / f"pair-{number}", first)
        first = next(name for name in CONDITIONS if name != first)


def pairs(pilot: Path) -> list[Path]:
    found = [pilot / f"pair-{number}" for number in range(1, PAIRS + 1)]
    if missing := [pair.name for pair in found if not (pair / "private/assignment.json").exists()]:
        raise EvaluationError(f"{pilot} lacks {', '.join(missing)}")
    return found


def current(pair: Path) -> list[dict]:
    """The runs that count, in their order. A replacement takes the place of the one that broke."""
    runs = read_json(pair / "private/assignment.json")["runs"]
    by_id = {run["run_id"]: run for run in runs}
    found = []
    for run in runs[:2]:
        while run["replaced_by"]:
            run = by_id[run["replaced_by"]]
        found.append(run)
    return found


# The runs

def run_all(pilot: Path, limits: dict, up_to: float | None, participant=None, look_up=None) -> None:
    key = os.environ.get(KEY)
    if limits.get("counts") not in COUNTS:
        raise EvaluationError(f"pilot/limits.json: counts isn't decided. It's one of {', '.join(COUNTS)}")
    if up_to is None:
        raise EvaluationError("--spend-up-to is missing. Nothing is paid for without it")
    if up_to < limits["max_usd"]:
        raise EvaluationError(f"--spend-up-to is less than one run may cost, USD {limits['max_usd']:.2f}")
    if not key:
        raise EvaluationError(f"{KEY} isn't set. It's the key that pays, and ANTHROPIC_API_KEY isn't used by accident")
    frozen = pilot / "limits.json"
    if frozen.exists() and read_json(frozen) != limits:
        raise EvaluationError("the limits have changed since the first run. They have to be the same for all")
    folders = pairs(pilot)
    settings = read_json(folders[0] / "private/assignment.json")["settings"]
    (look_up or model_exists)(settings["model"], key)
    write_json(frozen, limits)
    place = 0
    for pair in folders:
        for position in range(2):
            place += 1
            run = current(pair)[position]
            record = read_json(pair / "private" / run["run_id"] / "record.json")
            if record["started_at"] and not record["status"]:
                record |= {"status": "infrastructure_failure", "notes": "The operator's program was cut off during this run."}
                write_json(pair / "private" / run["run_id"] / "record.json", record)
                clean_up(run["run_id"])
            if record["status"] == "infrastructure_failure":
                replace_run(pair, run["run_id"])
                run = current(pair)[position]
            elif record["status"]:
                continue
            if spent(pilot) + limits["max_usd"] > up_to:
                raise EvaluationError(f"USD {spent(pilot):.2f} of USD {up_to:.2f} are spent, and the next run may cost "
                                      f"USD {limits['max_usd']:.2f}. {place - 1} of {2 * PAIRS} have finished")
            run_one(pair, run, settings, limits, key, participant or run_participant)
            print(f"{place} of {2 * PAIRS} have finished. USD {spent(pilot):.2f} spent.", flush=True)


def run_one(pair: Path, run: dict, settings: dict, limits: dict, key: str, participant) -> None:
    private = pair / "private" / run["run_id"]
    record = read_json(private / "record.json")
    record["started_at"] = datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds")
    write_json(private / "record.json", record)
    found, message = participant(pair, run, settings, limits, key)
    record |= found
    check_record(record, run["run_id"])
    if record["status"] != "infrastructure_failure":
        report = private / "report.md"
        write_text(report, message or "")
        # The log has the names of tools and skills in it, so it stays here.
        collect(pair, run["run_id"], private / "workspace", report if message else None)
    write_json(private / "record.json", record)
    if record["status"] == "infrastructure_failure":
        raise EvaluationError(f"the machine or the provider failed: {record['notes']} The same command starts this one again from "
                              "the beginning, and the report will show both")


def spent(pilot: Path) -> float:
    # A run that was cut off still has its numbers where the gateway wrote them.
    found = [path for name in ("usage.jsonl", "usage/usage.jsonl") for path in pilot.glob(f"pair-*/private/*/{name}")]
    return sum(line.get("usd", 0) for path in found for line in read_lines(path))


def read_lines(path: Path) -> list[dict]:
    return events(path.read_text(encoding="utf-8")) if path.exists() else []


def model_exists(model: str, key: str) -> None:
    """Asks for the model's description, which costs nothing and tries the key."""
    request = urllib.request.Request(f"{PROVIDER}/v1/models/{model}", headers={"x-api-key": key, "anthropic-version": "2023-06-01"})
    try:
        with urllib.request.urlopen(request, timeout=30) as answer:
            found = json.load(answer).get("id")
    except (OSError, ValueError) as error:
        reason = f"HTTP {error.code}" if isinstance(error, urllib.error.HTTPError) else type(error).__name__
        raise EvaluationError(f"the provider doesn't describe {model} with this key: {reason}. Nothing has started") from None
    if found != model:
        raise EvaluationError(f"the provider calls {model} {found}. Nothing has started")


def outcome(settings: dict, limits: dict, lines: list[dict], log: list[dict], timed_out: bool, seconds: float) -> dict:
    """What goes into the record. The rules are the same for all, and nobody decides about a single run."""
    used = [line for line in lines if "usage" in line]
    stopped = next((line["stopped"] for line in lines if "stopped" in line), None)
    last = lines[-1] if lines else {}
    result = next((event for event in reversed(log) if event.get("type") == "result"), None)
    notes = []
    if stopped == "model":
        status = "infrastructure_failure"
        notes.append(f"{' and '.join(sorted({str(line['model']) for line in used}))} answered.")
    elif not used:
        status = "infrastructure_failure"
        notes.append("No request was answered.")
    elif timed_out:
        status = "timed_out"
    elif stopped:
        status = "incomplete"
        notes.append({"tokens": "It used its tokens.", "usd": "It reached the most that a run may cost."}[stopped])
    elif result and not result.get("is_error"):
        status = "completed"
    elif "provider_error" in last or "refused" in last:
        status = "infrastructure_failure"
        notes.append(f"The last request failed: {last.get('refused') or last['provider_error'] or 'no connection'}.")
    else:
        status = "incomplete"
        notes.append("The agent stopped with an error.")
    if errors := sum("provider_error" in line for line in lines):
        notes.append(f"{errors} answers of the provider were errors.")
    tokens = sum(line["usage"].get(name) or 0 for line in used for name in COUNTS[limits["counts"]])

    def only(name: str) -> str | None:
        values = {line[name] for line in used}
        return values.pop() if len(values) == 1 else None

    calls = [block for event in log if event.get("type") == "assistant" for block in event["message"]["content"]
             if block.get("type") == "tool_use" and block.get("name") == "Bash"]
    return {
        "status": status, "duration_seconds": max(1, round(seconds)), "interventions": 0,
        "tokens": tokens if tokens and all(line["complete"] for line in used) else None,
        "commands": [redact(str(call["input"].get("command", ""))) for call in calls], "notes": " ".join(notes),
        "settings": {**settings, **dict.fromkeys(CONFIRMED), "model": settings["model"] if used else None,
                     "model_revision": only("model"), "reasoning": only("reasoning")},
    }


def events(text: str) -> list[dict]:
    found = []
    for line in text.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict):
            found.append(event)
    return found


def final_message(log: list[dict]) -> str | None:
    result = next((event for event in reversed(log) if event.get("type") == "result"), None)
    if result and not result.get("is_error") and result.get("result"):
        return result["result"]
    for event in reversed(log):
        if event.get("type") == "assistant" and event["message"].get("model") != "<synthetic>":
            if text := "\n\n".join(block["text"] for block in event["message"]["content"] if block.get("type") == "text"):
                return text
    return None


# The containers

def docker(*arguments, data: bytes | None = None, timeout: float = 120, check: bool = True) -> str:
    try:
        done = subprocess.run(["docker", *map(str, arguments)], input=data, capture_output=True, timeout=timeout)
    except FileNotFoundError:
        raise EvaluationError("Docker isn't installed") from None
    except subprocess.TimeoutExpired:
        raise EvaluationError(f"docker {arguments[0]} took longer than {timeout:.0f} seconds") from None
    if check and done.returncode:
        raise EvaluationError(f"docker {arguments[0]}: {done.stderr.decode(errors='replace').strip()[-600:]}")
    return done.stdout.decode(errors="replace")


def build(ca: Path | None = None) -> None:
    with tempfile.TemporaryDirectory(prefix="pilot-image-") as folder:
        # Only these two files are there, so nothing of this repository can get into the image.
        shutil.copyfile(HERE / "container/Dockerfile", Path(folder) / "Dockerfile")
        commit = load_task(TASK)["skill"]["commit"]
        (Path(folder) / "requirements.txt").write_bytes(git("show", f"{commit}:examples/makerroom-integrated/requirements.txt"))
        arguments = {"CLAUDE_CODE": CLAUDE_CODE} | {f"CLAUDE_CODE_SHA512_{name}": value for name, value in CLAUDE_CODE_SHA512.items()}
        command = ["docker", "build", "--tag", IMAGE, *(part for item in arguments.items() for part in ("--build-arg", "=".join(item)))]
        if ca:
            command += ["--secret", f"id=ca,src={ca.absolute()}", "--network", "host", "--build-arg", "HTTP_PROXY", "--build-arg", "HTTPS_PROXY"]
        if subprocess.run([*command, folder]).returncode:
            raise EvaluationError("the container couldn't be built")


def clean_up(run_id: str) -> None:
    chosen = ("--filter", f"label={LABEL}={run_id}")
    if found := docker("ps", "--all", "--quiet", *chosen).split():
        docker("rm", "--force", "--volumes", *found)
    if found := docker("network", "ls", "--quiet", *chosen).split():
        docker("network", "rm", *found)


def agent_command(box: str, settings: dict) -> list[str]:
    variables = [part for item in AGENT_ENVIRONMENT.items() for part in ("--env", "=".join(item))]
    return ["docker", "exec", "--interactive", *variables, box, "claude", "--print", "--model", settings["model"],
            "--effort", settings["reasoning"], "--tools", ",".join(settings["tools"]), "--strict-mcp-config",
            "--setting-sources", "project", "--permission-mode", "bypassPermissions", "--output-format", "stream-json", "--verbose"]


def run_participant(pair: Path, run: dict, settings: dict, limits: dict, key: str, provider: str = PROVIDER,
                    seconds: float | None = None, provider_box: str | None = None) -> tuple[dict, str | None]:
    """One run, from an empty machine to no machine. A failure of Docker is a failure of the machine."""
    private, handed_over = pair / "private" / run["run_id"], pair / "participants" / run["run_id"]
    lines = private / "usage/usage.jsonl"
    timed_out, took = False, 0.0
    try:
        clean_up(run["run_id"])
        if problems := leaks(handed_over / "workspace", run["files"]):
            raise EvaluationError("the workspace isn't what was prepared: " + "; ".join(problems))
        box = start(run["run_id"], private, settings, limits, key, provider, provider_box)
        docker("exec", "--interactive", box, "tar", "--extract", "--no-same-owner", "--directory", "/workspace",
               data=packed(handed_over / "workspace"))
        with (private / "log.jsonl").open("wb") as log, (private / "errors.txt").open("wb") as errors:
            began = time.monotonic()
            with subprocess.Popen(agent_command(box, settings), stdin=subprocess.PIPE, stdout=log, stderr=errors) as agent:
                try:
                    agent.communicate((handed_over / "PROMPT.md").read_bytes(), timeout=seconds or settings["time_limit_minutes"] * 60)
                except subprocess.TimeoutExpired:
                    timed_out = True
                took = time.monotonic() - began
                # Whatever it started stops here too.
                docker("kill", box, check=False)
                agent.kill()
        # An answer that was still on its way is paid for, so it's counted.
        docker("exec", f"gateway-{run['run_id']}", "python3", "-c",
               "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/finished', timeout=600)", timeout=620, check=False)
        shutil.rmtree(private / "workspace", ignore_errors=True)
        docker("cp", f"{box}:/workspace", private / "workspace", timeout=600)
        problem = None
    except EvaluationError as error:
        problem = str(error)
    finally:
        if provider_box:
            docker("network", "disconnect", "--force", f"outside-{run['run_id']}", provider_box, check=False)
        clean_up(run["run_id"])
        if lines.exists():
            shutil.move(lines, private / "usage.jsonl")
            lines.parent.rmdir()
    log = events((private / "log.jsonl").read_text(encoding="utf-8", errors="replace")) if (private / "log.jsonl").exists() else []
    found = outcome(settings, limits, read_lines(private / "usage.jsonl"), log, timed_out, took)
    if problem:
        found |= {"status": "infrastructure_failure", "notes": problem}
    return found, final_message(log)


def start(run_id: str, private: Path, settings: dict, limits: dict, key: str, provider: str, provider_box: str | None) -> str:
    """The gateway between two networks, and the participant in the closed one, with an empty PostgreSQL. Returns its name."""
    label = ("--label", f"{LABEL}={run_id}")
    inside, outside, gateway, box = (f"{name}-{run_id}" for name in ("inside", "outside", "gateway", "workshop"))
    # Isolated: not even the computer that Docker runs on can be reached.
    docker("network", "create", "--internal", "--opt", "com.docker.network.bridge.gateway_mode_ipv4=isolated", *label, inside)
    docker("network", "create", *label, outside)
    if provider_box:
        docker("network", "connect", "--alias", "provider", outside, provider_box)
    (private / "usage").mkdir()
    agreed = {name: settings[name] for name in ("model", "model_revision", "reasoning", "token_budget")} | limits
    os.environ["MODEL_KEY"] = key  # So that it isn't in the list of processes.
    try:
        docker("run", "--detach", "--name", gateway, *label, *MACHINE, "--network", outside, "--user", f"{os.getuid()}:{os.getgid()}",
               "--volume", f"{HERE / 'container/gateway.py'}:/gateway.py:ro", "--volume", f"{(private / 'usage').absolute()}:/usage",
               "--env", "MODEL_KEY", "--env", f"PROVIDER={provider}", "--env", f"LIMITS={json.dumps(agreed)}",
               IMAGE, "python3", "/gateway.py")
    finally:
        del os.environ["MODEL_KEY"]
    docker("network", "connect", "--alias", "gateway", inside, gateway)
    docker("run", "--detach", "--name", box, "--hostname", "workshop", *label, *MACHINE, "--network", inside,
           "--env", "PGHOST=localhost", "--env", "PGUSER=postgres", IMAGE, "sleep", "infinity")
    if (found := docker("exec", box, "sh", "-c", START_POSTGRESQL).strip()) != "16|1":
        raise EvaluationError(f"PostgreSQL isn't an empty 16: {found}")
    around = [line for line in docker("exec", box, "python3", "-c", LOOK_AROUND).splitlines() if line]
    if wrong := [line for line in around if line not in {f"in the home folder: {name}" for name in HOME_FILES}]:
        raise EvaluationError("the participant's machine isn't clean: " + "; ".join(wrong[:10]))
    return box


def packed(folder: Path) -> bytes:
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w") as archive:
        archive.add(folder, ".")
    return data.getvalue()


# The reviewer

def packets(pilot: Path, out: Path) -> list[str]:
    """One file for the reviewer, sorted by the random names. Returns the places that could tell the condition."""
    task = load_task(TASK)
    files = {"README.md": (HERE / "pilot/REVIEWER.md").read_bytes(), "PROMPT.md": (task["folder"] / "PROMPT.md").read_bytes()}
    telling = []
    for pair in pairs(pilot):
        for run in current(pair):
            run_id = run["run_id"]
            if read_json(pair / "private" / run_id / "record.json")["status"] in (None, "infrastructure_failure"):
                raise EvaluationError(f"{run_id} hasn't run. The packets are made when all have")
            review = pair / "review" / run_id
            if not (review / "checks.json").exists():
                raise EvaluationError(f"{run_id} hasn't been checked. The reviewer needs the results of evaluations.check")
            chosen = [review / name for name in ("changes.patch", "report.md", "collected.json", "checks.json", "mapping.toml", "review.json")]
            chosen += [*review.glob("check-*.log"), *(review / "submission").rglob("*")]
            for path in chosen:
                if path.is_file():
                    name = f"{run_id}/{path.relative_to(review).as_posix()}"
                    files[name] = path.read_bytes()
                    if TELLTALE.search(files[name].decode(errors="replace")) and not name.endswith("report.md"):
                        telling.append(name)
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "x", zipfile.ZIP_DEFLATED) as archive:
        for name in sorted(files):
            # Without the times of the files, which would show the order.
            archive.writestr(zipfile.ZipInfo(f"review/{name}"), files[name], zipfile.ZIP_DEFLATED)
    return sorted(telling)


def finish(pilot: Path, reviews: Path, out: Path) -> None:
    task = load_task(TASK)
    returned = {path.parent.name: path for path in reviews.rglob("review.json")}
    taken = []
    for pair in pairs(pilot):
        for run in current(pair):
            run_id = run["run_id"]
            if run_id not in returned:
                raise EvaluationError(f"the review of {run_id} is missing. Nothing is compared before all are there")
            review = check_review(read_json(returned[run_id]), task, read_json(pair / "review" / run_id / "collected.json"))
            silent = [item["id"] for item in task["criteria"] if item["review"]
                      and review["criteria"][item["id"]]["verdict"] == "unverified" and not review["criteria"][item["id"]]["note"]]
            silent += [name for name, item in review["critical"].items() if item["found"] is None and not item["note"]]
            if silent or not review["reviewer"]:
                raise EvaluationError(f"the review of {run_id} says nothing about {', '.join(silent) or 'who made it'}")
            taken.append((pair, run_id, review))
    for pair, run_id, review in taken:
        write_json(pair / "review" / run_id / "review.json", review)
    for pair, run_id, _ in taken:
        score_run(pair, run_id)
    report = compare(pairs(pilot))
    write_json(out / "report.json", report)
    write_text(out / "report.md", to_markdown(report))


if __name__ == "__main__":
    sys.exit(main_with_errors(main))
