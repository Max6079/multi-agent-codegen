"""Unit tests for skill/scripts/guard.py (stdlib only)."""
import importlib.util
import subprocess
import tempfile
import unittest
from pathlib import Path

GUARD_PY = Path(__file__).resolve().parents[1] / "skill" / "scripts" / "guard.py"
spec = importlib.util.spec_from_file_location("pipeline_guard", GUARD_PY)
guard = importlib.util.module_from_spec(spec)
assert spec and spec.loader
spec.loader.exec_module(guard)


class ExtractJsonTests(unittest.TestCase):
    def test_plain_json(self):
        self.assertEqual(guard.extract_json('{"done": true}'), {"done": True})

    def test_fenced_json_with_prose(self):
        text = 'Here is the result.\n```json\n{"subtasks": ["a"]}\n```\nDone.'
        self.assertEqual(guard.extract_json(text), {"subtasks": ["a"]})

    def test_last_fenced_block_wins(self):
        text = '```json\n{"a": 1}\n```\nmore\n```json\n{"b": 2}\n```'
        self.assertEqual(guard.extract_json(text), {"b": 2})

    def test_empty_returns_none(self):
        self.assertIsNone(guard.extract_json(""))
        self.assertIsNone(guard.extract_json("no json here"))


class ContractTests(unittest.TestCase):
    def test_plan_requires_non_empty_subtasks(self):
        self.assertEqual(guard.validate_contract("plan", {"subtasks": [{"id": "a"}]}), [])
        self.assertTrue(guard.validate_contract("plan", {"subtasks": []}))
        self.assertTrue(guard.validate_contract("plan", {}))

    def test_worker_requires_files(self):
        self.assertEqual(guard.validate_contract("implement", {"files": ["a.py"]}), [])
        self.assertTrue(guard.validate_contract("implement", {"files": []}))

    def test_verify_requires_status_and_commands(self):
        self.assertEqual(
            guard.validate_contract("verify", {"status": "pass", "commands": ["pytest"]}),
            [],
        )
        self.assertTrue(guard.validate_contract("verify", {"status": "pass", "commands": []}))
        self.assertTrue(guard.validate_contract("verify", {"status": "maybe", "commands": ["x"]}))

    def test_review_requires_types(self):
        self.assertEqual(
            guard.validate_contract("review", {"approved": True, "overall_score": 8.5}),
            [],
        )
        self.assertTrue(guard.validate_contract("review", {"approved": "yes", "overall_score": "8"}))

    def test_acceptance_route_required_when_not_done(self):
        self.assertEqual(guard.validate_contract("acceptance", {"done": True}), [])
        self.assertTrue(guard.validate_contract("acceptance", {"done": False}))
        self.assertEqual(
            guard.validate_contract("acceptance", {"done": False, "route": "implement"}),
            [],
        )

    def test_optimize_no_op_reason_allows_empty_list(self):
        self.assertEqual(
            guard.validate_contract(
                "optimize", {"optimizations": [], "no_op_reason": "already optimal"}
            ),
            [],
        )


class WaveDecisionTests(unittest.TestCase):
    def test_valid_report_proceeds(self):
        result = guard.evaluate_wave("plan", '{"subtasks": [{"id": "a"}]}')
        self.assertEqual(result["decision"], "proceed")
        self.assertEqual(result["problems"], [])

    def test_invalid_report_retries_then_escalates(self):
        bad = '{"subtasks": []}'
        self.assertEqual(guard.evaluate_wave("plan", bad, attempt=1, max_retries=2)["decision"], "retry")
        self.assertEqual(guard.evaluate_wave("plan", bad, attempt=2, max_retries=2)["decision"], "retry")
        self.assertEqual(guard.evaluate_wave("plan", bad, attempt=3, max_retries=2)["decision"], "escalate")

    def test_missing_report_retries(self):
        result = guard.evaluate_wave("plan", "I did the work, trust me")
        self.assertEqual(result["decision"], "retry")
        self.assertIn("no JSON report found", result["problems"])

    def test_no_op_optimization_proceeds_without_changes(self):
        report = '{"optimizations": [], "no_op_reason": "already optimal"}'
        result = guard.evaluate_wave("optimize", report, require_changes=True)
        self.assertEqual(result["decision"], "proceed")


class FileChangeTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = self._tmp.name
        subprocess.run(["git", "init", "-q"], cwd=self.dir, check=True)

    def tearDown(self):
        self._tmp.cleanup()

    def test_implement_without_changes_is_retried(self):
        report = '{"files": ["a.py"], "summary": "done"}'
        result = guard.evaluate_wave("implement", report, cwd=self.dir)
        self.assertEqual(result["decision"], "retry")
        self.assertIn("no files changed", " ".join(result["problems"]))

    def test_implement_with_real_change_proceeds(self):
        Path(self.dir, "a.py").write_text("print('hi')\n", encoding="utf-8")
        report = '{"files": ["a.py"], "summary": "done"}'
        result = guard.evaluate_wave("implement", report, cwd=self.dir)
        self.assertEqual(result["decision"], "proceed")
        self.assertTrue(any("a.py" in item for item in result["changed_files"]))

    def test_output_directory_is_ignored(self):
        out = Path(self.dir, ".opencode", "multi_agent_output", "t1")
        out.mkdir(parents=True)
        (out / "state.json").write_text("{}", encoding="utf-8")
        self.assertEqual(guard.changed_files(self.dir), [])


class AcceptanceTests(unittest.TestCase):
    def test_done_proceeds(self):
        result = guard.evaluate_acceptance('{"done": true, "missing": []}')
        self.assertEqual(result["decision"], "proceed")

    def test_not_done_loops_to_route(self):
        report = '{"done": false, "route": "implement", "missing": ["no DELETE route"]}'
        result = guard.evaluate_acceptance(report, round_number=1, max_rounds=2)
        self.assertEqual(result["decision"], "loop")
        self.assertEqual(result["route"], "implement")
        self.assertIn("no DELETE route", result["missing"])

    def test_not_done_escalates_after_rounds(self):
        report = '{"done": false, "route": "implement", "missing": ["x"]}'
        result = guard.evaluate_acceptance(report, round_number=3, max_rounds=2)
        self.assertEqual(result["decision"], "escalate")

    def test_invalid_acceptance_report_retries(self):
        result = guard.evaluate_acceptance("not json", round_number=1, max_rounds=2)
        self.assertEqual(result["decision"], "retry")


if __name__ == "__main__":
    unittest.main()
