"""Unit tests for skill/scripts/ship.py (stdlib only)."""
import importlib.util
import unittest
from pathlib import Path

SHIP_PY = Path(__file__).resolve().parents[1] / "skill" / "scripts" / "ship.py"
spec = importlib.util.spec_from_file_location("pipeline_ship", SHIP_PY)
ship = importlib.util.module_from_spec(spec)
assert spec and spec.loader
spec.loader.exec_module(ship)


class ShipTests(unittest.TestCase):
    def test_branch_name_is_namespaced_and_sanitised(self):
        self.assertEqual(ship.branch_name("abc12345"), "multi-agent/abc12345")
        self.assertEqual(ship.branch_name("Task ID!"), "multi-agent/task-id")
        self.assertEqual(ship.branch_name("a_b_c"), "multi-agent/a-b-c")

    def test_branch_name_rejects_empty_ids(self):
        with self.assertRaises(ValueError):
            ship.branch_name("!!!")

    def test_render_body_contains_request_and_phases(self):
        body = ship.render_body(
            "abc12345",
            request="Build a task API",
            phases={"plan": "done", "verify": "done"},
            verification="tests: 42 passed",
        )
        self.assertIn("Build a task API", body)
        self.assertIn("`plan`: done", body)
        self.assertIn("tests: 42 passed", body)
        self.assertIn("abc12345", body)

    def test_render_body_without_optional_sections(self):
        body = ship.render_body("abc12345")
        self.assertIn("abc12345", body)
        self.assertNotIn("## Request", body)
        self.assertNotIn("## Phases", body)

    def test_build_plan_order(self):
        plan = ship.build_plan("abc12345", "feat: x", "body", base="main")
        self.assertEqual(plan[0], ["git", "checkout", "-B", "multi-agent/abc12345"])
        self.assertEqual(plan[1], ["git", "add", "-A"])
        self.assertEqual(plan[2], ["git", "commit", "-m", "feat: x"])
        self.assertEqual(plan[3], ["git", "push", "-u", "origin", "multi-agent/abc12345"])
        self.assertEqual(plan[4][:3], ["gh", "pr", "create"])
        self.assertIn("--base", plan[4])
        self.assertIn("--head", plan[4])

    def test_build_plan_without_pr(self):
        plan = ship.build_plan("abc12345", "t", "b", open_pr=False)
        self.assertFalse(any(cmd[0] == "gh" for cmd in plan))
        self.assertEqual(len(plan), 4)

    def test_plan_never_pushes_to_base(self):
        plan = ship.build_plan("abc12345", "t", "b", base="main")
        pushes = [cmd for cmd in plan if cmd[:2] == ["git", "push"]]
        self.assertTrue(pushes)
        for cmd in pushes:
            self.assertNotIn("main", cmd[3:])

    def test_load_state_missing_returns_empty(self):
        self.assertEqual(ship.load_state("does-not-exist", output_dir="nowhere-at-all"), {})


if __name__ == "__main__":
    unittest.main()
