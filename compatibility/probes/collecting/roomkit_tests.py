"""A test runner that writes down how each test ended, so that nobody has to guess it from the output.

A probe puts this folder on PYTHONPATH and starts the tests with --testrunner roomkit_tests.Runner. The project's own runner does
the work. The file is written when all tests are through: if it isn't there, there's no evidence.
"""

import json
import os
from pathlib import Path

from django.conf import settings
from django.test.utils import get_runner

FILE = "ROOMKIT_TESTS_FILE"


def recording(base):
    class Recording(base):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.roomkit_tests = []

        def _note(self, test, status, reason=""):
            whole = getattr(test, "test_case", test)  # A part of a test counts for the test.
            self.roomkit_tests.append({"name": getattr(whole, "_testMethodName", None) or whole.id(), "id": whole.id(),
                                       "status": status, "reason": str(reason)[:300]})

        def addSuccess(self, test):
            super().addSuccess(test)
            self._note(test, "passed")

        def addFailure(self, test, err):
            super().addFailure(test, err)
            self._note(test, "failed", err[1])

        def addError(self, test, err):
            super().addError(test, err)
            self._note(test, "error", err[1])

        def addSkip(self, test, reason):
            super().addSkip(test, reason)
            self._note(test, "skipped", reason)

        def addExpectedFailure(self, test, err):
            super().addExpectedFailure(test, err)
            self._note(test, "expected failure", err[1])

        def addUnexpectedSuccess(self, test):
            super().addUnexpectedSuccess(test)
            self._note(test, "unexpected success")

        def addSubTest(self, test, subtest, err):
            super().addSubTest(test, subtest, err)
            if err is not None:
                self._note(test, "failed" if issubclass(err[0], test.failureException) else "error", err[1])

    return Recording


class Runner(get_runner(settings)):
    def get_resultclass(self):
        from unittest import TextTestResult

        return recording(super().get_resultclass() or TextTestResult)

    def run_suite(self, suite, **kwargs):
        result = super().run_suite(suite, **kwargs)
        Path(os.environ[FILE]).write_text(json.dumps({"ran": result.testsRun, "tests": result.roomkit_tests}), encoding="utf-8")
        return result
