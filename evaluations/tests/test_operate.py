import json
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from evaluations import collect, operate
from evaluations.common import CONDITIONS, ROOT, load_task, read_json, write_json, write_text
from evaluations.prepare import check_settings
from evaluations.tests.test_prepare import TASK, Folder, has_history

SETTINGS = read_json(ROOT / "evaluations/pilot/settings.json")
LIMITS = read_json(ROOT / "evaluations/pilot/limits.json") | {"counts": "output"}
KEY = {operate.KEY: "not-a-real-key"}


def used(output=100, **changes):
    return {"model": "claude-sonnet-4-6", "reasoning": "high", "usd": 0.5, "complete": True,
            "usage": {"input_tokens": 1, "cache_read_input_tokens": 1000, "output_tokens": output}} | changes


def said(text, model="claude-sonnet-4-6"):
    return {"type": "assistant", "message": {"model": model, "content": [{"type": "text", "text": text}]}}


ENDED = {"type": "result", "subtype": "success", "is_error": False, "result": "How to try it."}
BROKE = {"type": "result", "subtype": "success", "is_error": True, "result": "API Error"}


class OutcomeTests(unittest.TestCase):
    def outcome(self, lines, events, timed_out=False):
        return operate.outcome(SETTINGS, LIMITS, lines, events, timed_out, 61.4)

    def test_how_a_run_ended(self):
        for status, lines, events, timed_out in (
            ("completed", [used()], [said("x"), ENDED], False),
            ("completed", [used(), {"provider_error": 529}, used()], [ENDED], False),
            ("timed_out", [used()], [said("x")], True),
            ("incomplete", [used(), {"stopped": "tokens"}], [BROKE], False),
            ("incomplete", [used(), {"stopped": "usd"}], [BROKE], False),
            ("incomplete", [used()], [], False),
            ("infrastructure_failure", [used(), {"provider_error": 529}], [BROKE], False),
            ("infrastructure_failure", [{"provider_error": 401}], [BROKE], False),
            ("infrastructure_failure", [], [], False),
            ("infrastructure_failure", [], [], True),
            ("infrastructure_failure", [used(model="another"), {"stopped": "model"}], [BROKE], False),
            ("infrastructure_failure", [{"refused": "the model is another"}], [BROKE], False),
        ):
            with self.subTest(status=status, lines=lines, timed_out=timed_out):
                self.assertEqual(self.outcome(lines, events, timed_out)["status"], status)

    def test_what_was_used_and_what_really_ran(self):
        found = self.outcome([used(100), used(50)], [ENDED])
        self.assertEqual((found["tokens"], found["duration_seconds"], found["interventions"]), (150, 61, 0))
        self.assertEqual({name: found["settings"][name] for name in ("model", "model_revision", "reasoning")},
                         {"model": "claude-sonnet-4-6", "model_revision": "claude-sonnet-4-6", "reasoning": "high"})

    def test_an_unknown_number_of_tokens_stays_unknown(self):
        self.assertIsNone(self.outcome([used(), used(1, complete=False)], [], True)["tokens"])
        found = self.outcome([], [])
        self.assertIsNone(found["tokens"])
        self.assertIsNone(found["settings"]["model_revision"])

    def test_the_note_names_the_limit(self):
        self.assertIn("tokens", self.outcome([used(), {"stopped": "tokens"}], [BROKE])["notes"])

    def test_the_commands_are_kept_without_secrets(self):
        call = {"type": "tool_use", "name": "Bash", "input": {"command": "export X=sk-ant-abcdefghijklmnopqrstuvwxyz"}}
        found = self.outcome([used()], [{"type": "assistant", "message": {"model": "m", "content": [call]}}, ENDED])
        self.assertEqual(found["commands"], ["export X=[redacted]"])

    def test_the_final_message(self):
        self.assertEqual(operate.final_message([said("On my way."), ENDED]), "How to try it.")
        self.assertEqual(operate.final_message([said("On my way."), said("API Error", "<synthetic>"), BROKE]), "On my way.")
        self.assertIsNone(operate.final_message([]))

    def test_a_log_that_breaks_off_can_be_read(self):
        self.assertEqual(operate.events('{"type": "a"}\nwarning\n[1]\n{"type": "b'), [{"type": "a"}])


@has_history
class PilotTests(Folder):
    def setUp(self):
        super().setUp()
        self.pilot = self.folder / "pilot"
        self.ran = []

    def prepare(self):
        operate.prepare(self.pilot, SETTINGS)

    def participant(self, pair, run, settings, limits, key, status="completed"):
        """Stands in for the containers. The application and the participant are made up."""
        self.ran.append((pair.name, run["condition"]))
        workspace = pair / "private" / run["run_id"] / "workspace"
        (workspace / "website").mkdir(parents=True)
        (workspace / "website/page.py").write_text(f"# {run['run_id']}\n")
        write_text(pair / "private" / run["run_id"] / "usage.jsonl", json.dumps(used()) + "\n")
        found = operate.outcome(settings, limits, [used()], [ENDED], False, 60)
        return found | {"status": status}, "How to try it, with the skill."

    def run_all(self, limits=LIMITS, up_to=50.0, participant=None, environment=KEY):
        with mock.patch.dict("os.environ", environment, clear=True), mock.patch("builtins.print") as self.printed:
            operate.run_all(self.pilot, limits, up_to, participant or self.participant, look_up=lambda *_: None)

    def test_the_settings_are_what_was_asked_for(self):
        check_settings(SETTINGS)
        self.assertEqual((SETTINGS["model"], SETTINGS["time_limit_minutes"], SETTINGS["token_budget"]),
                         ("claude-sonnet-4-6", 120, 50000))

    def test_five_pairs_that_alternate(self):
        for coin in CONDITIONS:
            with self.subTest(coin), mock.patch("secrets.choice", return_value=coin):
                self.pilot = self.folder / coin
                self.prepare()
                first = [read_json(pair / "private/assignment.json")["runs"][0]["condition"] for pair in operate.pairs(self.pilot)]
                other = next(name for name in CONDITIONS if name != coin)
                self.assertEqual(first, [coin, other, coin, other, coin])
        self.refuses("isn't empty", self.prepare)

    def test_nothing_is_paid_for_without_a_yes(self):
        self.prepare()
        for words, changes in {
            "--spend-up-to": {"up_to": None}, "less than one run": {"up_to": 4.0}, operate.KEY: {"environment": {"ANTHROPIC_API_KEY": "x"}},
            "counts": {"limits": LIMITS | {"counts": None}},
        }.items():
            with self.subTest(words):
                self.refuses(words, lambda changes=changes: self.run_all(**changes))
        self.assertEqual(self.ran, [])

    def test_all_ten_run_once_and_in_order(self):
        self.prepare()
        self.run_all()
        wanted = [(pair.name, run["condition"]) for pair in operate.pairs(self.pilot)
                  for run in read_json(pair / "private/assignment.json")["runs"]]
        self.assertEqual(self.ran, wanted)
        self.run_all()
        self.assertEqual(len(self.ran), 10)
        for pair in operate.pairs(self.pilot):
            for run in read_json(pair / "private/assignment.json")["runs"]:
                record = read_json(pair / "private" / run["run_id"] / "record.json")
                self.assertEqual((record["status"], record["tokens"]), ("completed", 100))
                self.assertTrue(record["started_at"])
                self.assertEqual(record["settings"], SETTINGS)
                self.assertEqual((pair / "review" / run["run_id"] / "report.md").read_text(), "How to try it, with the [removed].")

    def test_it_stops_before_the_money_could_run_out(self):
        self.prepare()
        # Each costs 0.5 and could cost 5, so the fourth could pass 6.4.
        self.refuses("USD 1.50 of USD 6.40", lambda: self.run_all(up_to=6.4))
        self.assertEqual(len(self.ran), 3)

    def test_what_a_cut_off_run_cost_counts_too(self):
        folder = self.pilot / "pair-1/private/run-0"
        write_text(folder / "usage/usage.jsonl", json.dumps(used()) + "\n")
        write_text(folder / "workspace/usage.jsonl", json.dumps(used()) + "\n")
        self.assertEqual(operate.spent(self.pilot), 0.5)

    def test_the_limits_cant_change_after_the_first_run(self):
        self.prepare()
        self.refuses("USD", lambda: self.run_all(up_to=5.4))
        self.refuses("limits have changed", lambda: self.run_all(limits=LIMITS | {"counts": "new"}))

    def test_a_broken_machine_is_run_again_and_a_failed_attempt_isnt(self):
        self.prepare()
        self.refuses("machine", lambda: self.run_all(participant=lambda *a: self.participant(*a, status="infrastructure_failure")))
        self.assertEqual(len(self.ran), 1)
        self.run_all(participant=lambda *a: self.participant(*a, status="incomplete"))
        self.assertEqual(self.ran[1], self.ran[0])
        self.assertEqual(len(self.ran), 11)
        runs = read_json(self.pilot / "pair-1/private/assignment.json")["runs"]
        self.assertEqual((len(runs), runs[0]["replaced_by"]), (3, runs[2]["run_id"]))

    def test_a_run_that_was_cut_off_is_a_broken_machine(self):
        self.prepare()

        def crash(*arguments):
            raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            self.run_all(participant=crash)
        with mock.patch.object(operate, "clean_up") as cleaned:
            self.run_all()
        self.assertEqual(cleaned.call_count, 1)
        self.assertEqual(len(self.ran), 10)
        run = read_json(self.pilot / "pair-1/private/assignment.json")["runs"][0]
        self.assertEqual(read_json(self.pilot / "pair-1/private" / run["run_id"] / "record.json")["status"], "infrastructure_failure")

    def test_the_progress_tells_nothing_about_the_results(self):
        self.prepare()
        self.run_all(participant=lambda *a: self.participant(*a, status="incomplete" if len(self.ran) % 2 else "completed"))
        text = " ".join(str(call.args[0]) for call in self.printed.call_args_list)
        self.assertIn("10 of 10", text)
        for word in ("complete", "control", "treatment", "tokens", "minutes"):
            self.assertNotIn(word, text)

    def checked(self):
        self.prepare()
        self.run_all()
        for pair in operate.pairs(self.pilot):
            for folder in (pair / "review").iterdir():
                write_json(folder / "checks.json", {"run_id": folder.name})
                write_text(folder / "check-old.log", "30 tests\n")

    def test_the_packets_tell_nothing_about_condition_pair_or_order(self):
        self.checked()
        operate.packets(self.pilot, self.folder / "for-the-reviewer.zip")
        with zipfile.ZipFile(self.folder / "for-the-reviewer.zip") as archive:
            names, times = archive.namelist(), {item.date_time for item in archive.infolist()}
            text = " ".join(archive.read(name).decode() for name in names)
        runs = sorted({name.split("/")[1] for name in names if name.startswith("review/run-")})
        self.assertEqual((len(runs), len(times)), (10, 1))
        self.assertEqual([name for name in names if name.startswith("review/run-")],
                         sorted(name for name in names if name.startswith("review/run-")))
        self.assertEqual({name.split("/", 2)[2] for name in names if name.startswith(f"review/{runs[0]}/")},
                         {"submission/website/page.py", "changes.patch", "report.md", "collected.json", "checks.json", "check-old.log",
                          "review.json"})
        self.assertTrue({"review/README.md", "review/PROMPT.md"} <= set(names))
        self.assertEqual([word for word in ("pair-", "control", "treatment", "private/", "duration", "roomkit") if word in text.lower()], [])

    def test_a_word_that_gives_the_condition_away_is_reported_to_the_operator(self):
        self.checked()
        folder = next((self.pilot / "pair-1/review").iterdir())
        (folder / "submission/website/page.py").write_text("# as the skill roomkit-integrate says\n")
        found = operate.packets(self.pilot, self.folder / "x.zip")
        self.assertEqual(found, [f"{folder.name}/submission/website/page.py"])

    def test_no_packets_before_all_ten_are_checked(self):
        self.prepare()
        self.refuses("hasn't run", operate.packets, self.pilot, self.folder / "x.zip")
        self.run_all()
        self.refuses("hasn't been checked", operate.packets, self.pilot, self.folder / "x.zip")
        self.assertFalse((self.folder / "x.zip").exists())

    def reviews(self, leave_out=None):
        folder = self.folder / "returned"
        for pair in operate.pairs(self.pilot):
            for path in (pair / "review").glob("*/review.json"):
                review = read_json(path)
                review["reviewer"] = "made up"
                for name in ("one_service", "honest"):
                    if name != leave_out:
                        review["criteria"][name] |= {"verdict": "pass", "evidence": "changes.patch", "note": "Made up."}
                for item in review["critical"].values():
                    item["found"] = False
                write_json(folder / path.parent.name / "review.json", review)
        return folder

    def test_nothing_is_compared_before_every_review_is_there(self):
        self.checked()
        out = self.folder / "report"
        with mock.patch.object(operate, "score_run") as score, mock.patch.object(operate, "compare", return_value={"conclusion": ""}) as compare:
            self.refuses("review", operate.finish, self.pilot, self.folder / "nothing", out)
            self.refuses("honest", operate.finish, self.pilot, self.reviews(leave_out="honest"), out)
            self.assertFalse(score.called or compare.called)
            with mock.patch.object(operate, "to_markdown", return_value=""):
                operate.finish(self.pilot, self.reviews(), out)
            self.assertEqual((score.call_count, compare.call_count), (10, 1))


class RequestTests(unittest.TestCase):
    def test_the_agent_gets_no_key_and_nothing_of_this_computer(self):
        with mock.patch.dict("os.environ", KEY | {"CLAUDE_CODE_SOMETHING": "1"}):
            command = " ".join(operate.agent_command("box", SETTINGS))
        self.assertNotIn("not-a-real-key", command)
        self.assertNotIn("SOMETHING", command)
        self.assertIn("--model claude-sonnet-4-6 --effort high --tools Bash,Read,Edit,Write,Glob,Grep,Skill", command)

    def test_the_review_page_names_every_question(self):
        page = (ROOT / "evaluations/pilot/REVIEWER.md").read_text()
        for item in load_task("RK-01")["criteria"]:
            if item["review"]:
                self.assertIn(f"`{item['id']}`", page)
        self.assertFalse(collect.TELLTALE.search(page))
        self.assertEqual(TASK["id"], "RK-01")


if __name__ == "__main__":
    unittest.main()
