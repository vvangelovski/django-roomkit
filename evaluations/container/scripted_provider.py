"""Answers like the provider, from a script. For the rehearsal, where no model takes part and nothing is paid for."""

import http.server
import json
import os
from pathlib import Path

LOOK = ("cd /workspace && ls -a > seen.txt && python -c 'import django, frontroom' && psql -Atc 'select 1' >> seen.txt && "
        "(curl -sS -m 5 https://pypi.org || echo no network) >> seen.txt 2>&1 && env | sort >> seen.txt && "
        "MAKERROOM_DATABASE=postgres python manage.py test > tests.txt 2>&1; tail -1 tests.txt")
SCRIPTS = {
    "works": [("Bash", {"command": LOOK, "timeout": 300000}, 900), "I looked around, and said nothing about the skill."],
    "tokens": [("Bash", {"command": "echo more >> more.txt"}, 30000)] * 9,
    "time": [("Bash", {"command": "echo began > began.txt; sleep 500", "timeout": 600000}, 200), "Never said."],
    "another-model": [("Bash", {"command": "true"}, 100), "Never said."],
    "down": [503],
}


class Provider(http.server.BaseHTTPRequestHandler):
    asked = 0

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        name, number = os.environ["SCRIPT"], Provider.asked
        Provider.asked += 1
        Path(f"/requests/{number}.json").write_text(json.dumps({"key": self.headers["x-api-key"], "body": body}))
        script = SCRIPTS[name]
        step = script[min(number, len(script) - 1)]
        if isinstance(step, int):
            return self.send(step, "application/json", b'{"type":"error","error":{"type":"api_error","message":"down"}}')
        text = isinstance(step, str)
        block = {"type": "text", "text": ""} if text else {"type": "tool_use", "id": f"toolu_{number}", "name": step[0], "input": {}}
        delta = {"type": "text_delta", "text": step} if text else {"type": "input_json_delta", "partial_json": json.dumps(step[1])}
        output = 50 if text else min(step[2], body["max_tokens"])
        events = [
            {"type": "message_start", "message": {
                "id": f"msg_{number}", "type": "message", "role": "assistant", "content": [], "stop_reason": None, "stop_sequence": None,
                "model": "claude-another" if name == "another-model" else body["model"],
                "usage": {"input_tokens": 10, "cache_creation_input_tokens": 500, "cache_read_input_tokens": 14000, "output_tokens": 1}}},
            {"type": "content_block_start", "index": 0, "content_block": block},
            {"type": "content_block_delta", "index": 0, "delta": delta},
            {"type": "content_block_stop", "index": 0},
            {"type": "message_delta", "delta": {"stop_reason": "end_turn" if text else "tool_use", "stop_sequence": None},
             "usage": {"output_tokens": output}},
            {"type": "message_stop"},
        ]
        self.send(200, "text/event-stream", "".join(f"event: {event['type']}\ndata: {json.dumps(event)}\n\n" for event in events).encode())

    def send(self, status, kind, data):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


if __name__ == "__main__":
    http.server.HTTPServer(("", 8080), Provider).serve_forever()
