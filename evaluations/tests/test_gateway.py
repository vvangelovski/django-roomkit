import http.client
import http.server
import json
import tempfile
import threading
import unittest
from pathlib import Path

from evaluations.container import gateway

PRICES = {"input": 3.0, "cache_write_5m": 3.75, "cache_write_1h": 6.0, "cache_read": 0.3, "output": 15.0}
LIMITS = {"model": "claude-sonnet-4-6", "model_revision": "claude-sonnet-4-6", "reasoning": "high", "counts": "output",
          "token_budget": 1000, "max_usd": 5.0, "prices": PRICES}
BODY = {"model": "claude-sonnet-4-6", "max_tokens": 32000, "stream": True, "output_config": {"effort": "high"},
        "tools": [{"name": "Bash", "input_schema": {}}], "messages": [{"role": "user", "content": "private words"}]}


class Provider(http.server.BaseHTTPRequestHandler):
    """Answers as the provider does, with the usage that a test wants."""

    def log_message(self, *arguments):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.seen.append((self.path, dict(self.headers), body))
        status, usage, model = self.server.answer
        if status != 200:
            answer = b'{"type":"error","error":{"type":"overloaded_error","message":"busy"}}'
            kind = "application/json"
        elif body.get("stream"):
            first = {"type": "message_start", "message": {"model": model, "usage": {**usage, "output_tokens": 1}}}
            last = {"type": "message_delta", "delta": {"stop_reason": "end_turn"}, "usage": {"output_tokens": usage["output_tokens"]}}
            answer = "".join(f"event: {event['type']}\ndata: {json.dumps(event)}\n\n" for event in (first, last)).encode()
            kind = "text/event-stream"
        else:
            answer, kind = json.dumps({"model": model, "stop_reason": "end_turn", "usage": usage}).encode(), "application/json"
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(answer)))
        self.end_headers()
        self.wfile.write(answer)


def usage(output=100, **changes):
    return {"input_tokens": 10, "cache_creation_input_tokens": 200, "cache_read_input_tokens": 5000, "output_tokens": output} | changes


class GatewayTests(unittest.TestCase):
    def serve(self, server):
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return server.server_address[1]

    def start(self, answer=None, **limits):
        self.provider = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Provider)
        self.provider.seen, self.provider.answer = [], answer or (200, usage(), "claude-sonnet-4-6")
        port = self.serve(self.provider)
        self.usage = Path(self.enterContext(tempfile.TemporaryDirectory())) / "usage.jsonl"
        self.port = self.serve(gateway.make_server(("127.0.0.1", 0), LIMITS | limits, "the-real-key", self.usage,
                                                   f"http://127.0.0.1:{port}"))

    def ask(self, path="/v1/messages?beta=true", method="POST", raw=None, **changes):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        body = {key: value for key, value in (BODY | changes).items() if value is not None}
        connection.request(method, path, raw or json.dumps(body),
                           {"x-api-key": "of-the-participant", "anthropic-version": "2023-06-01", "anthropic-beta": "some-beta"})
        answer = connection.getresponse()
        text = answer.read().decode()
        connection.close()
        return answer.status, text

    def lines(self):
        return [json.loads(line) for line in self.usage.read_text().splitlines()]

    def test_the_key_is_put_in_here_and_the_answer_passes_unchanged(self):
        self.start()
        status, text = self.ask()
        path, headers, _ = self.provider.seen[0]
        self.assertEqual((status, path, headers["x-api-key"]), (200, "/v1/messages?beta=true", "the-real-key"))
        self.assertEqual((headers["anthropic-version"], headers["anthropic-beta"]), ("2023-06-01", "some-beta"))
        self.assertIn('"stop_reason": "end_turn"', text)

    def test_it_writes_down_what_was_used_and_none_of_the_words(self):
        for stream in (True, False):
            with self.subTest(stream=stream):
                self.start()
                self.ask(stream=stream)
                line, = self.lines()
                self.assertEqual((line["model"], line["reasoning"], line["usage"]["output_tokens"], line["complete"]),
                                 ("claude-sonnet-4-6", "high", 100, True))
                self.assertAlmostEqual(line["usd"], (10 * 3 + 200 * 3.75 + 5000 * 0.3 + 100 * 15) / 1e6)
                self.assertNotIn("private words", self.usage.read_text())
                self.assertNotIn("the-real-key", self.usage.read_text())

    def test_a_long_cache_costs_more(self):
        self.start((200, usage(cache_creation={"ephemeral_5m_input_tokens": 50, "ephemeral_1h_input_tokens": 150}), "claude-sonnet-4-6"))
        self.ask()
        self.assertAlmostEqual(self.lines()[0]["usd"], (10 * 3 + 50 * 3.75 + 150 * 6 + 5000 * 0.3 + 100 * 15) / 1e6)

    def test_a_request_can_write_no_more_than_what_is_left(self):
        self.start((200, usage(400), "claude-sonnet-4-6"))
        self.ask()
        self.ask()
        self.ask(max_tokens=50)
        self.assertEqual([body["max_tokens"] for *_, body in self.provider.seen], [1000, 600, 50])

    def test_nothing_is_sent_once_the_tokens_are_used_up(self):
        self.start((200, usage(1000), "claude-sonnet-4-6"))
        self.ask()
        status, text = self.ask()
        self.assertEqual((status, len(self.provider.seen)), (400, 1))
        self.assertIn("limit of this run", text)
        self.assertEqual(self.lines()[-1], {"stopped": "tokens"})

    def test_what_counts_as_a_token_is_chosen_beforehand(self):
        for counts, sent in (("output", 2), ("new", 1), ("all", 1)):
            with self.subTest(counts):
                self.start((200, usage(100, cache_creation_input_tokens=0 if counts == "all" else 900), "claude-sonnet-4-6"), counts=counts)
                self.ask()
                self.ask()
                self.assertEqual(len(self.provider.seen), sent)

    def test_the_money_is_a_ceiling_and_not_a_mark_to_pass(self):
        self.start(max_usd=0.0001)
        self.assertEqual(self.ask()[0], 400)
        self.assertEqual(self.provider.seen, [])
        self.assertEqual(self.lines(), [{"stopped": "usd"}])

    def test_only_the_agreed_model_and_effort(self):
        self.start()
        for name, changes in {
            "another model": {"model": "claude-haiku-5-5"}, "another effort": {"output_config": {"effort": "max"}},
            "no effort": {"output_config": None}, "fast": {"speed": "fast"}, "fallbacks": {"fallbacks": "default"},
        }.items():
            with self.subTest(name):
                self.assertEqual(self.ask(**changes)[0], 403)
        self.assertEqual(self.provider.seen, [])
        self.assertTrue(all("refused" in line for line in self.lines()))

    def test_no_way_to_the_internet_through_the_provider(self):
        self.start()
        for changes in ({"tools": [{"type": "web_search_20260318", "name": "web_search"}]}, {"tools": [{"type": "code_execution_20250825"}]},
                        {"mcp_servers": [{"url": "https://example.com"}]}, {"container": "x"}):
            with self.subTest(changes):
                self.assertEqual(self.ask(**changes)[0], 403)
        for method, path in (("POST", "/v1/files"), ("GET", "/v1/models"), ("POST", "/v1/messages/batches"), ("POST", "/v1/messages/../files")):
            with self.subTest(path):
                self.assertEqual(self.ask(path, method)[0], 404)
        self.assertEqual(self.ask(raw="[1]")[0], 403)
        self.assertEqual(self.ask(raw="{")[0], 403)
        self.assertEqual(self.provider.seen, [])

    def test_it_stops_if_something_else_answered(self):
        self.start((200, usage(), "claude-sonnet-4-7"))
        self.ask()
        self.assertEqual(self.ask()[0], 400)
        self.assertEqual(len(self.provider.seen), 1)
        self.assertEqual(self.lines()[-1], {"stopped": "model"})

    def test_an_error_of_the_provider_is_passed_on_and_costs_nothing(self):
        self.start((529, None, None))
        self.assertEqual(self.ask()[0], 529)
        self.assertEqual(self.lines(), [{"provider_error": 529}])

    def test_no_answer_at_all_is_an_error_of_the_provider_too(self):
        self.start()
        self.provider.shutdown()
        self.provider.server_close()
        self.assertEqual(self.ask()[0], 502)
        self.assertEqual(self.lines(), [{"provider_error": None}])


if __name__ == "__main__":
    unittest.main()
