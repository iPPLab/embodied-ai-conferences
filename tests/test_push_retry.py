import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from subprocess import CompletedProcess
from unittest.mock import call, patch

from scripts.push_with_retry import push


def result(message="", code=128):
    return CompletedProcess([], code, stderr=message)


OFFLINE = "fatal: unable to access 'https://github.com/example/': Failed to connect to github.com port 443 after 11 ms: Could not connect to server"


class PushTests(unittest.TestCase):
    def simulate(self, outcomes):
        with patch("scripts.push_with_retry.subprocess.run", side_effect=outcomes) as git, \
             patch("scripts.push_with_retry.time.sleep") as wait, \
             redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()):
            code = push()
        for invocation in git.call_args_list:
            self.assertEqual(invocation.args[0], ["git", "push", "origin", "HEAD:main"])
        return code, git.call_count, wait.call_args_list

    def test_transient_failure_then_success_stops_immediately(self):
        self.assertEqual(self.simulate([result(OFFLINE), result(code=0)]), (0, 2, [call(15)]))

    def test_exhausted_retries_propagate_final_failure(self):
        outcomes = [result(OFFLINE), result("RPC failed; HTTP 503"),
                    result("Could not resolve host: github.com"), result(OFFLINE, 1)]
        self.assertEqual(self.simulate(outcomes), (1, 4, [call(15), call(30), call(60)]))

    def test_non_transient_errors_are_not_retried(self):
        for message in ("Authentication failed", "The requested URL returned error: 403",
                        "! [rejected] HEAD -> main (fetch first)",
                        "[remote rejected] protected branch; remote end hung up unexpectedly",
                        "fatal: unknown failure"):
            with self.subTest(message=message):
                self.assertEqual(self.simulate([result(message)]), (128, 1, []))
