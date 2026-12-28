import io
import json
import unittest
import urllib.error
import urllib.request
from email.message import Message

from ops.transport import FixtureError, FixtureTransport, LiveTransport, RequestFailed, SafeRedirects


class FakeReply(io.BytesIO):
    def __init__(self, body, headers=None, status=200):
        super().__init__(body)
        self.status = status
        self.headers = Message()
        for name, value in (headers or {}).items():
            self.headers[name] = value


class FakeOpener:
    def __init__(self, *replies):
        self.replies, self.requests = list(replies), []

    def open(self, request, timeout):
        self.requests.append(request)
        self.timeout = timeout
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def http_error(code, headers=None):
    message = Message()
    for name, value in (headers or {}).items():
        message[name] = value
    return urllib.error.HTTPError("https://api.github.com/x", code, "no", message, io.BytesIO(b"token-secret"))


class LiveTransportTests(unittest.TestCase):
    def live(self, *replies, **kwargs):
        self.opener = FakeOpener(*replies)
        return LiveTransport(opener=self.opener, **kwargs)

    def test_only_reads_from_githubs_api_with_a_timeout(self):
        reply = self.live(FakeReply(b'{"a": 1}')).get("/repos/e/o", {"b": 2, "a": "x y"})
        [request] = self.opener.requests
        self.assertEqual(request.get_method(), "GET")
        self.assertEqual(request.full_url, "https://api.github.com/repos/e/o?a=x+y&b=2")
        self.assertIsNone(request.get_header("Authorization"))
        self.assertGreater(self.opener.timeout, 0)
        self.assertEqual((reply.status, reply.body, reply.has_next), (200, {"a": 1}, False))

    def test_the_token_goes_in_the_header_and_never_in_an_error(self):
        transport = self.live(http_error(500), token="ghp_secret")
        with self.assertRaises(RequestFailed) as caught:
            transport.get("/repos/e/o")
        self.assertEqual(self.opener.requests[0].get_header("Authorization"), "Bearer ghp_secret")
        self.assertNotIn("secret", str(caught.exception))
        self.assertNotIn("secret", repr(transport))

    def test_not_found_and_conflict_are_answers(self):
        transport = self.live(http_error(404), http_error(409))
        self.assertEqual(transport.get("/a").status, 404)
        self.assertEqual(transport.get("/b").status, 409)

    def test_a_next_page_is_seen_in_the_link_header(self):
        link = '<https://evil.example/?page=2>; rel="next"'
        self.assertTrue(self.live(FakeReply(b"[]", {"Link": link})).get("/a").has_next)

    def test_a_rate_limit_stops_further_requests(self):
        transport = self.live(http_error(403, {"X-RateLimit-Remaining": "0"}))
        for path in ("/a", "/b"):
            with self.assertRaisesRegex(RequestFailed, "rate limit"):
                transport.get(path)
        self.assertEqual(len(self.opener.requests), 1)

    def test_other_failures_have_short_reasons(self):
        for reply, reason in [
            (http_error(403), "403"), (http_error(429), "rate limit"),
            (urllib.error.URLError("no route to secret"), "network"), (TimeoutError(), "timed out"),
            (FakeReply(b"<html>"), "JSON"), (FakeReply(b"[" + b"1," * 50 + b"1]"), "large"),
        ]:
            with self.subTest(reason), self.assertRaisesRegex(RequestFailed, reason):
                self.live(reply, max_bytes=50).get("/a")

    def test_the_budget_bounds_the_requests(self):
        transport = self.live(FakeReply(b"[]"), max_requests=1)
        transport.get("/a")
        with self.assertRaisesRegex(RequestFailed, "budget"):
            transport.get("/b")


class RedirectTests(unittest.TestCase):
    def redirect(self, target):
        request = urllib.request.Request("https://api.github.com/repos/e/o", headers={"Authorization": "Bearer x"})
        return SafeRedirects().redirect_request(request, None, 301, "Moved", Message(), target)

    def test_stays_on_githubs_api(self):
        self.assertIsNotNone(self.redirect("https://api.github.com/repositories/1"))
        for target in ("https://evil.example/", "http://api.github.com/x", "https://api.github.com.evil.example/",
                       "https://api.github.com:444/x"):
            with self.subTest(target), self.assertRaisesRegex(RequestFailed, "redirect"):
                self.redirect(target)


class FixtureTransportTests(unittest.TestCase):
    def test_a_request_the_fixture_lacks_is_an_error_of_the_fixture(self):
        with self.assertRaisesRegex(FixtureError, "/repos/e/o"):
            FixtureTransport({"responses": {}}).get("/repos/e/o")

    def test_refuses_a_fixture_of_the_wrong_shape(self):
        for broken in ([], {}, {"responses": []}, {"responses": {"/a": {"body": 1}}}):
            with self.subTest(json.dumps(broken)), self.assertRaises(FixtureError):
                FixtureTransport(broken)
