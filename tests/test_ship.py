"""Unit tests for skill/scripts/ship.py (stdlib only)."""
import contextlib
import importlib.util
import io
import json
import tempfile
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
        self.assertEqual(ship.branch_name("a_b_c"), "multi-agent/a-b-c")
        self.assertEqual(ship.branch_name("a.b"), "multi-agent/a-b")

    def test_branch_name_rejects_invalid_ids(self):
        for task_id in ("!!!", "../escaped", "with space", "..", "-leading"):
            with self.subTest(task_id=task_id):
                with self.assertRaises(ValueError):
                    ship.branch_name(task_id)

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

    def test_build_plan_fetches_base_and_branches_from_it(self):
        plan = ship.build_plan("abc12345", "feat: x", "body", base="main")
        self.assertEqual(plan[0], ["git", "fetch", "origin", "main"])
        self.assertEqual(
            plan[1],
            ["git", "checkout", "-b", "multi-agent/abc12345", "--no-track", "origin/main"],
        )
        self.assertEqual(plan[2], ["git", "add", "-A"])
        self.assertEqual(plan[3], ["git", "commit", "-m", "feat: x"])
        self.assertEqual(plan[4], ["git", "push", "-u", "origin", "multi-agent/abc12345"])
        self.assertEqual(plan[5][:3], ["gh", "pr", "create"])
        self.assertIn("--base", plan[5])
        self.assertIn("--head", plan[5])

    def test_build_plan_without_pr(self):
        plan = ship.build_plan("abc12345", "t", "b", open_pr=False)
        self.assertFalse(any(cmd[0] == "gh" for cmd in plan))
        self.assertEqual(len(plan), 5)

    def test_force_resets_an_existing_branch(self):
        plan = ship.build_plan("abc12345", "t", "b", force=True)
        self.assertEqual(plan[1][2], "-B")

    def test_allow_empty_commit_flag(self):
        plan = ship.build_plan("abc12345", "t", "b", allow_empty=True)
        self.assertIn("--allow-empty", plan[3])

    def test_plan_never_pushes_to_base(self):
        plan = ship.build_plan("abc12345", "t", "b", base="main")
        pushes = [cmd for cmd in plan if cmd[:2] == ["git", "push"]]
        self.assertTrue(pushes)
        for cmd in pushes:
            self.assertNotIn("main", cmd[3:])

    def test_load_state_missing_returns_empty(self):
        self.assertEqual(ship.load_state("does-not-exist", output_dir="nowhere-at-all"), {})

    def test_load_state_rejects_traversal(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError):
                ship.load_state("../escaped", output_dir=tmp)


class ShipFinishGateTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.out = self.dir / ".opencode" / "multi_agent_output"
        self.task_dir = self.out / "task1"
        self.guard = ship._guard_module()

    def tearDown(self):
        self._tmp.cleanup()

    def write_report(self, phase, child, payload):
        path = self.task_dir / "reports" / phase / f"{child}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload), encoding="utf-8")

    def write_state(self, statuses=None):
        statuses = statuses or {}
        state = {
            "task_id": "task1",
            "phases": {
                phase: {"status": statuses.get(phase, "done")} for phase in self.guard.PHASES
            },
        }
        path = self.task_dir / "state.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(state), encoding="utf-8")

    def build_complete_run(self):
        for phase in self.guard.PHASES:
            self.guard.start_wave(
                "task1", phase, "w1", [f"{phase}-1"], cwd=str(self.dir), output_dir=str(self.out)
            )
        (self.dir / "a.py").write_text("x = 1\n", encoding="utf-8")
        self.write_report("plan", "plan-1", {"subtasks": [{"id": "a"}]})
        self.write_report("research", "research-1", {"findings": ["use stdlib"]})
        self.write_report("implement", "implement-1", {"files": ["a.py"], "summary": "wrote a.py"})
        self.write_report(
            "review", "review-1", {"approved": True, "overall_score": 9.0, "issues": []}
        )
        self.write_report("optimize", "optimize-1", {"optimizations": ["cache"], "files": ["a.py"]})
        self.write_report(
            "verify", "verify-1", {"status": "pass", "commands": [{"cmd": "pytest", "exit": 0}]}
        )
        self.write_report("aggregate", "aggregate-1", {"project_structure": {"src/": ["a.py"]}})
        self.write_report("acceptance", "acceptance-1", {"done": True, "missing": []})
        self.write_state()

    def test_finished_run_has_no_problems(self):
        self.build_complete_run()
        self.assertEqual(ship.finish_problems("task1", str(self.out)), [])

    def test_failed_verify_blocks_ship(self):
        self.build_complete_run()
        self.write_report(
            "verify", "verify-1", {"status": "fail", "commands": [{"cmd": "pytest", "exit": 1}]}
        )
        problems = ship.finish_problems("task1", str(self.out))
        self.assertTrue(any("verify" in problem for problem in problems))

    def test_dry_run_aborts_on_failed_verify(self):
        self.build_complete_run()
        self.write_report(
            "verify", "verify-1", {"status": "fail", "commands": [{"cmd": "pytest", "exit": 1}]}
        )
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = ship.main(
                [
                    "--task-id",
                    "task1",
                    "--title",
                    "feat: x",
                    "--output-dir",
                    str(self.out),
                    "--dry-run",
                ]
            )
        self.assertEqual(code, 1)
        self.assertEqual(stdout.getvalue(), "")
        self.assertIn("refusing to ship", stderr.getvalue())

    def test_dry_run_prints_plan_for_finished_run(self):
        self.build_complete_run()
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = ship.main(
                [
                    "--task-id",
                    "task1",
                    "--title",
                    "feat: x",
                    "--output-dir",
                    str(self.out),
                    "--dry-run",
                ]
            )
        self.assertEqual(code, 0)
        output = stdout.getvalue()
        self.assertIn("+ git fetch origin main", output)
        self.assertIn("--no-track origin/main", output)


if __name__ == "__main__":
    unittest.main()
