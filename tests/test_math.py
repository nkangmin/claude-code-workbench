"""Exact values and edge cases for setup/hooks/workbench_math.py."""
import math
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "setup" / "hooks"))
import workbench_math as m  # noqa: E402

NAN, INF = float("nan"), float("inf")


class Laws(unittest.TestCase):
    def test_reread_cost(self):
        self.assertEqual(m.cumulative_cost(100, [10, 20, 30]), 3 * 100 + 3 * 10 + 2 * 20 + 30)
        self.assertEqual(m.cumulative_cost(100, []), 0)
        self.assertEqual(m.reread_tax(100, []), 1.0)
        self.assertAlmostEqual(m.reread_tax(100, [10, 20, 30]), 400 / 160)

    def test_reset_horizon_is_the_minimum_of_the_per_turn_cost(self):
        best = m.optimal_reset_turns(20000, 100)
        self.assertEqual(best, 20)
        cost = lambda n: 20000 / n + 100 * n / 2
        self.assertLessEqual(cost(best), min(cost(best - 1), cost(best + 1)))
        for g in (0, -5, NAN, INF, None):
            self.assertEqual(m.optimal_reset_turns(20000, g), 200)
        self.assertEqual(m.optimal_reset_turns(0, 100), 3)

    def test_cache_cost_and_hit_ratio(self):
        self.assertAlmostEqual(m.cache_effective_cost(100, 100, 100, 100), 100 + 125 + 10 + 500)
        self.assertEqual(m.cache_hit_ratio(90, 100), 0.9)
        self.assertEqual(m.cache_hit_ratio(1, 0), 0.0)

    def test_entropy_and_density(self):
        self.assertEqual(m.shannon_entropy(b""), 0.0)
        self.assertEqual(m.shannon_entropy(b"aaaa"), 0.0)
        self.assertEqual(m.shannon_entropy(bytes(range(256))), 8.0)
        self.assertEqual(m.info_density(b""), 1.0)
        self.assertLess(m.info_density(b"x = 1\n" * 3000), 0.05)
        self.assertEqual(m.info_density(bytes(range(256))), 1.0)

    def test_context_health(self):
        clean = m.context_health(50000, 1000)
        self.assertFalse(clean["rot_warning"])
        self.assertGreater(clean["snr_db"], 0)
        self.assertTrue(m.context_health(10000, 60000)["rot_warning"])
        self.assertTrue(m.context_health(5000, 5000, fail_streak=3)["rot_warning"])
        empty = m.context_health(0, 0)
        self.assertEqual((empty["snr_db"], empty["free_energy"], empty["rot_warning"]), (0.0, 0.0, False))
        for value in m.context_health(NAN, INF).values():
            self.assertTrue(math.isfinite(value))

    def test_fan_out_bound(self):
        self.assertEqual(m.optimal_parallel_agents(0.9, 0.1), 3)
        self.assertEqual(m.optimal_parallel_agents(1, 0.0001), 4)
        self.assertEqual(m.optimal_parallel_agents(1, 0), 4)
        self.assertEqual(m.optimal_parallel_agents(0, 0.1), 1)
        self.assertEqual(m.optimal_parallel_agents(0.1, 1), 1)

    def test_stuck_posterior(self):
        self.assertAlmostEqual(m.bayesian_stuck_prob(0), 0.2)
        self.assertAlmostEqual(m.bayesian_stuck_prob(2), 0.162 / (0.162 + 0.072))
        self.assertGreater(m.bayesian_stuck_prob(4), 0.9)
        self.assertAlmostEqual(m.bayesian_stuck_prob(10 ** 9), 1.0)

    def test_expected_cost(self):
        self.assertAlmostEqual(m.expected_model_cost(10, 0.8, 100, 2), 50)
        self.assertEqual(m.expected_model_cost(10, 1, 100), 10)

    def test_escalation_is_clamped_by_role(self):
        self.assertEqual(m.escalation_model("reviewer"), "opus")
        self.assertEqual(m.escalation_model("architect"), "opus")
        for role in ("implementer", "debugger", "web-reader", "scout", "general-purpose"):
            self.assertEqual(m.escalation_model(role, "haiku"), "sonnet", role)
            self.assertEqual(m.escalation_model(role, "sonnet"), "sonnet", role)
            self.assertEqual(m.escalation_model(role, "opus"), "sonnet", role)

    def test_damping(self):
        self.assertEqual(m.damping_state([]), "damped")
        self.assertEqual(m.damping_state([5, 3]), "damped")
        self.assertEqual(m.damping_state([3, 3]), "undamped")
        self.assertEqual(m.damping_state([2, 5]), "diverging")
        self.assertEqual(m.damping_state([0, 0]), "damped")
        self.assertEqual(m.damping_state(["a", "b", "a"]), "oscillating")
        self.assertEqual(m.damping_state(["a", "a"]), "undamped")
        self.assertEqual(m.damping_state(["a", "b", "c"]), "damped")


if __name__ == "__main__":
    unittest.main()
