"""Where responses come from: GitHub's API, or a file. The rest of the code can't tell which."""

from __future__ import annotations

import http.client
import json
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any

HOST = "api.github.com"
# "It isn't there" and "the repository is empty" are answers. Everything else that isn't a success is a failure.
ANSWERS = {200, 404, 409}


class RequestFailed(Exception):
    """A request without a usable answer. The message is ours, and never has what the server sent."""


class FixtureError(Exception):
    """The fixture itself is wrong. Not a ValueError, which would pass for an odd response."""


@dataclass(frozen=True)
class Reply:
    status: int
    body: Any
    has_next: bool = False


def request_key(path: str, params: dict | None = None) -> str:
    return f"{path}?{urllib.parse.urlencode(sorted(params.items()))}" if params else path


def _failure(status: int, rate_limited: bool) -> RequestFailed:
    if rate_limited or status == 429:
        return RequestFailed(f"rate limit reached (HTTP {status})")
    return RequestFailed(f"HTTP {status}")


class FixtureTransport:
    """Answers from recorded or made-up responses."""

    def __init__(self, data: Any) -> None:
        responses = data.get("responses") if isinstance(data, dict) else None
        if not isinstance(responses, dict) or not all(
            isinstance(reply, dict) and isinstance(reply.get("status"), int) and "body" in reply
            for reply in responses.values()
        ):
            raise FixtureError("a fixture needs responses, each with a status and a body")
        self._responses = responses

    def get(self, path: str, params: dict | None = None) -> Reply:
        key = request_key(path, params)
        if key not in self._responses:
            raise FixtureError(f"the fixture has no response for {key}")
        reply = self._responses[key]
        if reply["status"] not in ANSWERS:
            raise _failure(reply["status"], reply.get("rate_limited", False))
        return Reply(reply["status"], reply["body"], reply.get("next", False))


class SafeRedirects(urllib.request.HTTPRedirectHandler):
    """Follows a redirect only within GitHub's API, because urllib sends the token along."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urllib.parse.urlsplit(newurl)
        if (target.scheme, target.netloc) != ("https", HOST):
            raise RequestFailed("redirect to another host refused")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


@dataclass
class LiveTransport:
    """Public, read-only requests, with a limit on their number, time and size."""

    token: str | None = field(default=None, repr=False)
    max_requests: int = 50
    max_bytes: int = 10_000_000
    timeout: float = 20
    opener: Any = field(default=None, repr=False)

    def __post_init__(self) -> None:
        self.opener = self.opener or urllib.request.build_opener(SafeRedirects)
        self._sent = 0
        self._rate_limited = False

    def get(self, path: str, params: dict | None = None) -> Reply:
        if self._rate_limited:
            raise RequestFailed("not sent, because the rate limit was reached before")
        if self._sent >= self.max_requests:
            raise RequestFailed(f"not sent, because the budget of {self.max_requests} requests is used up")
        self._sent += 1

        request = urllib.request.Request(f"https://{HOST}{request_key(path, params)}", headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "roomkit-health",
            "X-GitHub-Api-Version": "2022-11-28",
        })
        if self.token:
            request.add_header("Authorization", f"Bearer {self.token}")
        try:
            with self.opener.open(request, timeout=self.timeout) as response:
                raw = response.read(self.max_bytes + 1)
                link = response.headers.get("Link", "")
        except urllib.error.HTTPError as error:
            error.close()
            if error.code in ANSWERS:
                return Reply(error.code, None)
            remaining = error.headers.get("X-RateLimit-Remaining")
            self._rate_limited = error.code == 429 or (
                error.code == 403 and (remaining == "0" or error.headers.get("Retry-After") is not None)
            )
            raise _failure(error.code, self._rate_limited) from None
        except TimeoutError:
            raise RequestFailed("the request timed out") from None
        except (OSError, http.client.HTTPException) as error:
            timed_out = isinstance(getattr(error, "reason", None), TimeoutError)
            raise RequestFailed("the request timed out" if timed_out else "network error") from None

        if len(raw) > self.max_bytes:
            raise RequestFailed("the response is too large")
        try:
            body = json.loads(raw)
        except ValueError:
            raise RequestFailed("the response isn't JSON") from None
        return Reply(200, body, 'rel="next"' in link)
