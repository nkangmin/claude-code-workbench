"""templates/high-risk/limits.py, and the guard's parsing for the high-risk commands."""
import io
import os
import sys
import threading
import unittest
from contextlib import redirect_stdout
from decimal import ROUND_DOWN, Decimal, localcontext
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "templates" / "high-risk"), str(ROOT / "setup" / "hooks")]
import workbench_guard  # noqa: E402
from limits import Gate, LimitError, Limits, amount  # noqa: E402


def caps(**changes):
    values = dict(max_order="100", max_total="250", max_actions=100, per_seconds=60, max_diff=10)
    values.update(changes)
    return Limits(**values)


class GateTests(unittest.TestCase):
    def setUp(self):
        self.sent, self.printed = [], io.StringIO()
        quiet = redirect_stdout(self.printed)
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)

    def send(self, gate, notional="1", diff=1):
        return gate.run(lambda: self.sent.append(notional) or "ok", notional=notional, diff=diff)

    def live(self, **changes):
        return Gate(caps(**changes), live=True, unsafe_test_ask=lambda prompt: "LIVE")

    def test_dry_run_is_the_default_and_asks_nothing(self):
        gate = Gate(caps(), unsafe_test_ask=lambda prompt: self.fail("asked"))
        self.assertFalse(gate.live)
        self.assertIsNone(self.send(gate))
        self.assertEqual(self.sent, [])
        self.assertIn("DRY RUN", self.printed.getvalue())

    def test_live_needs_the_flag_and_the_typed_phrase(self):
        for typed in ("", "y", "yes", "live", " LIVE", None):
            with self.assertRaises(LimitError):
                Gate(caps(), live=True, unsafe_test_ask=lambda prompt: typed)
        for flag in ("false", "true", 1, 0, None):
            with self.assertRaises(LimitError):
                Gate(caps(), live=flag, unsafe_test_ask=lambda prompt: "LIVE")

        def closed(prompt):
            raise EOFError

        with self.assertRaises(LimitError):
            Gate(caps(), live=True, unsafe_test_ask=closed)
        self.assertEqual(self.send(self.live()), "ok")
        self.assertEqual(self.sent, ["1"])

    def test_default_prompt_refuses_without_a_terminal(self):
        for stdin in (io.StringIO("LIVE\n"), None):
            with mock.patch("sys.stdin", stdin), mock.patch("builtins.input", lambda prompt: self.fail("asked")):
                with self.assertRaises(LimitError):
                    Gate(caps(), live=True)
        terminal = mock.Mock(isatty=lambda: True)
        with mock.patch("sys.stdin", terminal), mock.patch("builtins.input", lambda prompt: "LIVE"):
            self.assertTrue(Gate(caps(), live=True).live)

    def test_live_cannot_be_switched_on_later(self):
        with self.assertRaises(AttributeError):
            Gate(caps()).live = True

    def test_the_callers_decimal_context_cannot_bend_the_total(self):
        gate = self.live(max_order="400", max_total="500")
        with localcontext() as context:
            context.prec, context.rounding = 2, ROUND_DOWN
            self.send(gate, "144")
            with self.assertRaises(LimitError):
                self.send(gate, "360")
        self.assertEqual(self.sent, ["144"])
        with self.assertRaises(LimitError):  # too fine to add exactly
            self.send(gate, "1E-200")

    def test_bad_numbers_are_refused(self):
        bad = [float("nan"), 1.5, "NaN", "sNaN", "Infinity", "-Infinity", "-1", -1, Decimal("NaN"), "abc", "", None, True]
        gate = self.live()
        for value in bad:
            with self.assertRaises(LimitError, msg=repr(value)):
                amount(value)
            with self.assertRaises(LimitError, msg=repr(value)):
                self.send(gate, notional=value)
            with self.assertRaises(LimitError, msg=repr(value)):
                self.send(gate, diff=value)
            for name in ("max_order", "max_total", "max_diff", "per_seconds"):
                with self.assertRaises(LimitError, msg=(name, value)):
                    caps(**{name: value})
        for value in (-1, 1.0, "5", True, None):
            with self.assertRaises(LimitError):
                caps(max_actions=value)
        with self.assertRaises(LimitError):
            caps(per_seconds=0)
        self.assertEqual(self.sent, [])

    def test_order_total_and_diff_caps_raise_before_the_action(self):
        gate = self.live()
        for kwargs in (dict(notional="100.01"), dict(diff=11)):
            with self.assertRaises(LimitError):
                self.send(gate, **kwargs)
        self.send(gate, "100", 10)
        self.send(gate, "100")
        with self.assertRaises(LimitError):
            self.send(gate, "50.01")
        self.send(gate, "50")
        self.assertEqual(self.sent, ["100", "100", "50"])

    def test_dry_run_is_capped_too(self):
        with self.assertRaises(LimitError):
            self.send(Gate(caps()), "101")

    def test_rate_limit_window(self):
        now = [0.0]
        gate = Gate(caps(max_actions=2, per_seconds=10), clock=lambda: now[0])
        self.send(gate)
        self.send(gate)
        with self.assertRaises(LimitError):
            self.send(gate)
        now[0] = 10.0
        self.send(gate)

    def test_a_failed_action_still_counts(self):
        gate = self.live(max_total="1")

        def boom():
            raise RuntimeError("timeout")

        with self.assertRaises(RuntimeError):
            gate.run(boom, notional=1, diff=0)
        with self.assertRaises(LimitError):
            self.send(gate)

    def test_caps_hold_across_threads(self):
        gate, start = self.live(max_total="20", max_actions=1000), threading.Barrier(16)

        def work():
            start.wait()
            for _ in range(10):
                try:
                    self.send(gate)
                except LimitError:
                    pass

        threads = [threading.Thread(target=work) for _ in range(16)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(len(self.sent), 20)


class GuardParsing(unittest.TestCase):
    def test_new_reasons_are_explained(self):
        for command in ("psql -c 'drop table t'", "prisma migrate reset", "alembic downgrade -1", "terraform destroy",
                        "kubectl delete pod x", "docker system prune -a", "npm publish", "env"):
            reason = workbench_guard.check(command)
            self.assertIn(reason, workbench_guard.WHY, command)

    def test_secret_variables_and_node_drain_are_explained(self):
        for command, reason in (("echo $API_TOKEN", "printing a secret variable"),
                                ("kubectl drain n1", "draining a node")):
            self.assertEqual(workbench_guard.check(command), reason)
            with mock.patch.dict(os.environ, WORKBENCH_LANG="en"):  # whatever this computer speaks
                text = workbench_guard.explain(reason)
            self.assertIn(workbench_guard.WHY[reason][0], text)
            self.assertIn(workbench_guard.WHY[reason][2], text)

    def test_older_rules_answer_first(self):
        self.assertEqual(workbench_guard.check("sudo terraform destroy"), "sudo")
        self.assertEqual(workbench_guard.check("cat ~/.ssh/id_rsa"), "reading a secret file")

    def test_odd_input_does_not_raise(self):
        for command in ("", "'", '"', "`", "$(", "<<EOF", "a |", "\\", "> ", "$(" * 2000, '"$(' * 2000,
                        "(" * 5000, "bash -c " * 50):
            workbench_guard.check(command)


if __name__ == "__main__":
    unittest.main()
