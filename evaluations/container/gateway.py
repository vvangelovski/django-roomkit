"""The only thing that a participant can reach. It has the key, counts what is used, and stops at the limits.

It runs in a container of its own, with one leg in the participant's closed network and one outside. It passes on requests for
one model at one effort, and writes down numbers and never words. Standard library only, and nothing of this repository, because
the container gets this file alone.
"""

from __future__ import annotations

import http.client
import http.server
import json
import os
import re
import sys
import threading
import urllib.parse
from pathlib import Path

PASSED_ON = ("anthropic-version", "anthropic-beta", "content-type", "user-agent")
# Fields that would change the price or the model, or reach the internet through the provider.
NOT_ALLOWED = ("mcp_servers", "container", "speed", "fallbacks", "inference_geo", "thread")
COUNTS = {
    "output": ("output_tokens",),
    "new": ("input_tokens", "cache_creation_input_tokens", "output_tokens"),
    "all": ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens"),
}
EXPLAINED = {"tokens": "it has used its tokens", "usd": "the next request could cost more than it may",
             "model": "another model answered than the one that was agreed"}
LARGEST = 64 * 1024 * 1024


def dollars(usage: dict, prices: dict) -> float:
    """At list prices, per million tokens."""
    written = usage.get("cache_creation_input_tokens") or 0
    for_an_hour = (usage.get("cache_creation") or {}).get("ephemeral_1h_input_tokens") or 0
    return sum(count * prices[name] for name, count in {
        "input": usage.get("input_tokens") or 0, "cache_write_5m": written - for_an_hour, "cache_write_1h": for_an_hour,
        "cache_read": usage.get("cache_read_input_tokens") or 0, "output": usage.get("output_tokens") or 0,
    }.items()) / 1e6


class Meter:
    def __init__(self, limits: dict, path: Path):
        self.limits, self.path = limits, path
        self.tokens, self.usd, self.stopped = 0, 0.0, None

    def write(self, line: dict) -> None:
        with self.path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(line) + "\n")

    def problem(self, body: object) -> str | None:
        """Why a request isn't one of those that were agreed."""
        if not isinstance(body, dict):
            return "it isn't a request for a message"
        if body.get("model") != self.limits["model"]:
            return f"the model is {str(body.get('model'))[:60]}"
        effort = (body.get("output_config") or {}).get("effort")
        if effort != self.limits["reasoning"]:
            return f"the effort is {str(effort)[:60]}"
        if found := [name for name in NOT_ALLOWED if body.get(name)]:
            return f"{found[0]} isn't allowed"
        for tool in body.get("tools") or []:
            if tool.get("type", "custom") != "custom":
                return f"the provider would run the tool {str(tool['type'])[:60]}"
        if not isinstance(body.get("max_tokens"), int):
            return "it has no max_tokens"
        return None

    def reached(self, body: dict, size: int) -> str | None:
        """Lowers max_tokens to what is left. Says which limit is reached, if one is."""
        if self.stopped:
            return self.stopped
        left = self.limits["token_budget"] - self.tokens
        if left <= 0:
            return "tokens"
        body["max_tokens"] = min(body["max_tokens"], left)
        prices = self.limits["prices"]
        # Three bytes to a token is more tokens than text and code really have.
        most = (size / 3 * prices["cache_write_5m"] + body["max_tokens"] * prices["output"]) / 1e6
        return "usd" if self.usd + most > self.limits["max_usd"] else None

    def add(self, usage: dict, model: str | None, reasoning: str, complete: bool) -> None:
        usd = dollars(usage, self.limits["prices"])
        self.tokens += sum(usage.get(name) or 0 for name in COUNTS[self.limits["counts"]])
        self.usd += usd
        self.write({"model": model, "reasoning": reasoning, "usage": usage, "usd": usd, "complete": complete})
        if model != self.limits["model_revision"]:
            self.stopped = "model"


class Reader:
    """Finds the usage in an answer while it passes."""

    def __init__(self, stream: bool):
        self.stream, self.rest = stream, b""
        self.usage, self.model, self.complete = {}, None, False

    def feed(self, data: bytes) -> None:
        self.rest += data
        if self.stream:
            *lines, self.rest = self.rest.split(b"\n")
            for line in lines:
                if line.startswith(b"data:"):
                    self.event(json.loads(line[5:]))

    def event(self, event: dict) -> None:
        if event.get("type") == "message_start":
            self.model = event["message"].get("model")
            self.usage |= event["message"].get("usage") or {}
        elif event.get("type") == "message_delta":
            self.usage |= {name: value for name, value in (event.get("usage") or {}).items() if value is not None}
            self.complete = True

    def finish(self) -> None:
        if not self.stream:
            answer = json.loads(self.rest)
            self.model, self.usage, self.complete = answer.get("model"), answer.get("usage") or {}, True


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *arguments):
        pass

    def answer(self, status: int, message: str) -> None:
        kind = {400: "invalid_request_error", 403: "permission_error", 404: "not_found_error"}.get(status, "api_error")
        data = json.dumps({"type": "error", "error": {"type": kind, "message": message}}).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data if self.command != "HEAD" else b"")

    def do_HEAD(self):
        self.answer(200, "")

    def do_GET(self):
        self.close_connection = True
        if self.path == "/finished":
            # Answers when nothing is on its way any more, so that the operator can count.
            with self.server.turn:
                return self.answer(200, "")
        self.answer(404, "only messages are passed on")

    def do_POST(self):
        length = self.headers.get("Content-Length", "")
        if not re.fullmatch(r"\d{1,9}", length) or int(length) > LARGEST or self.headers.get("Content-Encoding"):
            self.close_connection = True
            return self.answer(403, "the size has to be given, and the text not compressed")
        raw = self.rfile.read(int(length))
        if not re.fullmatch(r"/v1/messages(\?beta=true)?", self.path):
            return self.answer(404, "only messages are passed on")
        try:
            body = json.loads(raw)
        except ValueError:
            body = None
        meter = self.server.meter
        # One at a time. Two at once could each use what is left.
        with self.server.turn:
            if problem := meter.problem(body):
                meter.write({"refused": problem})
                return self.answer(403, problem)
            if limit := meter.reached(body, len(raw)):
                meter.write({"stopped": limit})
                return self.answer(400, f"The limit of this run is reached: {EXPLAINED[limit]}.")
            self.pass_on(json.dumps(body).encode(), bool(body.get("stream")), body["output_config"]["effort"])

    def pass_on(self, body: bytes, stream: bool, reasoning: str) -> None:
        server, meter = self.server, self.server.meter
        headers = {name: self.headers[name] for name in PASSED_ON if self.headers.get(name)}
        headers |= {"x-api-key": server.key, "Accept-Encoding": "identity"}
        make = http.client.HTTPSConnection if server.provider.scheme == "https" else http.client.HTTPConnection
        connection = make(server.provider.netloc, timeout=600)
        try:
            connection.request("POST", self.path, body, headers)
            answer = connection.getresponse()
        except (OSError, http.client.HTTPException):
            connection.close()
            meter.write({"provider_error": None})
            return self.answer(502, "the provider can't be reached")
        gone = False
        reader = Reader(stream)

        def send(data: bytes) -> None:
            nonlocal gone
            try:
                if not gone:
                    self.wfile.write(data)
            except OSError:
                # What the participant no longer wants is paid for all the same, so it's read to the end.
                gone = True

        self.send_response(answer.status)
        for name in ("Content-Type", "request-id", "retry-after", "x-should-retry"):
            if answer.headers.get(name):
                self.send_header(name, answer.headers[name])
        self.send_header("Connection", "close")
        self.close_connection = True
        try:
            self.end_headers()
        except OSError:
            gone = True
        try:
            while data := answer.read1(65536):
                if answer.status == 200:
                    reader.feed(data)
                send(data)
            if answer.status == 200:
                reader.finish()
        except (OSError, ValueError, http.client.HTTPException):
            reader.complete = False
        finally:
            connection.close()
        if answer.status == 200:
            meter.add(reader.usage, reader.model, reasoning, reader.complete)
        else:
            meter.write({"provider_error": answer.status})


def make_server(address: tuple, limits: dict, key: str, usage: Path, provider: str) -> http.server.ThreadingHTTPServer:
    server = http.server.ThreadingHTTPServer(address, Handler)
    server.daemon_threads = True
    server.meter, server.key, server.turn = Meter(limits, usage), key, threading.Lock()
    server.provider = urllib.parse.urlsplit(provider)
    return server


if __name__ == "__main__":
    make_server(("", 8080), json.loads(os.environ["LIMITS"]), os.environ["MODEL_KEY"], Path("/usage/usage.jsonl"),
                os.environ["PROVIDER"]).serve_forever()
    sys.exit(1)
