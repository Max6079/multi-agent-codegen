"""Unit tests for skill/scripts/guard.py (stdlib only)."""
import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path

GUARD_PY = Path(__file__).resolve().parents[1] / "skill" / "scripts" / "guard.py"
spec = importlib.util.spec_from_file_location("pipeline_guard", GUARD_PY)
guard = importlib.util.module_from_spec(spec)
assert spec and spec.loader
spec.loader.exec_module(guard)


def report_text(payload):
    return json.dumps(payload)


def write_report(task_dir, phase, child, payload):
    path = guard.report_path(task_dir, phase, child)
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(payload, str):
        path.write_text(payload, encoding="utf-8")
    else:
        path.write_text(report_text(payload), encoding="utf-8")
    return path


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
            guard.validate_contract(
                "verify", {"status": "pass", "commands": [{"cmd": "pytest", "exit": 0}]}
            ),
            [],
        )
        self.assertTrue(guard.validate_contract("verify", {"status": "pass", "commands": []}))
        self.assertTrue(
            guard.validate_contract(
                "verify", {"status": "maybe", "commands": [{"cmd": "pytest", "exit": 0}]}
            )
        )

    def test_verify_commands_must_be_objects_with_exit_status(self):
        problems = guard.validate_contract("verify", {"status": "pass", "commands": ["pytest -q"]})
        self.assertTrue(problems)
        self.assertIn("object", " ".join(problems))

        problems = guard.validate_contract(
            "verify", {"status": "pass", "commands": [{"cmd": "pytest -q"}]}
        )
        self.assertIn("integer `exit`", " ".join(problems))

        problems = guard.validate_contract(
            "verify", {"status": "pass", "commands": [{"cmd": "", "exit": 0}]}
        )
        self.assertIn("non-empty `cmd`", " ".join(problems))

    def test_review_requires_types(self):
        self.assertEqual(
            guard.validate_contract("review", {"approved": True, "overall_score": 8.5}),
            [],
        )
        self.assertTrue(guard.validate_contract("review", {"approved": "yes", "overall_score": "8"}))

    def test_acceptance_route_required_when_not_done(self):
        self.assertEqual(guard.validate_contract("acceptance", {"done": True}), [])
        self.assertTrue(guard.validate_contract("acceptance", {"done": False}))
        self.assertTrue(
            guard.validate_contract(
                "acceptance", {"done": False, "route": "implement", "missing": ["x"]}
            )
            == []
        )
        self.assertTrue(
            guard.validate_contract(
                "acceptance", {"done": False, "route": "acceptance", "missing": ["x"]}
            )
        )
        self.assertTrue(
            guard.validate_contract(
                "acceptance", {"done": False, "route": "implement", "missing": []}
            )
        )

    def test_acceptance_done_requires_no_missing_items(self):
        self.assertEqual(
            guard.validate_contract("acceptance", {"done": True, "missing": []}), []
        )
        self.assertTrue(
            guard.validate_contract("acceptance", {"done": True, "missing": ["DELETE route"]})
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

    def test_short_but_valid_json_report_proceeds(self):
        report = '{"subtasks": ["a"]}'
        self.assertLess(len(report), 20)
        result = guard.evaluate_wave("plan", report)
        self.assertEqual(result["decision"], "proceed")
        self.assertEqual(result["problems"], [])

    def test_minimal_acceptance_json_proceeds(self):
        report = '{"done": true}'
        self.assertLess(len(report), 20)
        self.assertEqual(guard.evaluate_wave("acceptance", report)["decision"], "proceed")

    def test_bare_string_command_does_not_pass_verify(self):
        report = '{"status": "pass", "commands": ["pytest -q"]}'
        result = guard.evaluate_wave("verify", report)
        self.assertNotEqual(result["decision"], "proceed")
        self.assertTrue(result["problems"])

    def test_optimize_without_changes_retries(self):
        report = '{"optimizations": ["cache the hot path"]}'
        result = guard.evaluate_wave("optimize", report)
        self.assertEqual(result["decision"], "retry")
        self.assertIn("no baseline snapshot", " ".join(result["problems"]))

    def test_optimize_without_a_reason_is_invalid(self):
        report = '{"optimizations": []}'
        result = guard.evaluate_wave("optimize", report)
        self.assertEqual(result["decision"], "retry")
        self.assertIn("optimizations", " ".join(result["problems"]))


class ReviewAndVerifyTests(unittest.TestCase):
    def test_low_score_is_not_approved_even_when_flagged_approved(self):
        report = report_text({"approved": True, "overall_score": 3.0, "issues": []})
        result = guard.evaluate_wave("review", report)
        self.assertEqual(result["decision"], "revise")
        self.assertIn("below the 8.0 threshold", " ".join(result["problems"]))

    def test_high_severity_issue_is_not_approved(self):
        report = report_text(
            {
                "approved": True,
                "overall_score": 9.0,
                "issues": [{"severity": "high", "message": "SQL injection"}],
            }
        )
        result = guard.evaluate_wave("review", report)
        self.assertEqual(result["decision"], "revise")
        self.assertIn("high severity", " ".join(result["problems"]))

    def test_unapproved_review_revises(self):
        report = report_text({"approved": False, "overall_score": 9.0, "issues": []})
        self.assertEqual(guard.evaluate_wave("review", report)["decision"], "revise")

    def test_good_review_proceeds(self):
        report = report_text(
            {
                "approved": True,
                "overall_score": 8.0,
                "issues": [{"severity": "medium", "message": "improve naming"}],
            }
        )
        self.assertEqual(guard.evaluate_wave("review", report)["decision"], "proceed")

    def test_failed_verify_revises(self):
        report = report_text(
            {
                "status": "fail",
                "commands": [{"cmd": "pytest -q", "exit": 1}],
                "failures": [{"file": "src/api.py", "message": "boom"}],
            }
        )
        result = guard.evaluate_wave("verify", report, attempt=3, max_retries=2)
        self.assertEqual(result["decision"], "revise")
        self.assertEqual(result["failures"][0]["file"], "src/api.py")

    def test_pass_with_non_zero_exit_is_rejected(self):
        report = report_text(
            {"status": "pass", "commands": [{"cmd": "pytest -q", "exit": 1}]}
        )
        self.assertTrue(guard.validate_contract("verify", guard.extract_json(report)))
        self.assertEqual(guard.evaluate_wave("verify", report)["decision"], "revise")

    def test_pass_with_all_zero_exits_proceeds(self):
        report = report_text(
            {
                "status": "pass",
                "commands": [
                    {"cmd": "build", "exit": 0},
                    {"cmd": "pytest -q", "exit": 0},
                ],
            }
        )
        self.assertEqual(guard.evaluate_wave("verify", report)["decision"], "proceed")


class FileChangeTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = self._tmp.name

    def tearDown(self):
        self._tmp.cleanup()

    def test_implement_without_changes_is_retried(self):
        baseline = guard.snapshot_tree(self.dir)
        report = report_text({"files": ["a.py"], "summary": "done"})
        result = guard.evaluate_wave("implement", report, cwd=self.dir, baseline=baseline)
        self.assertEqual(result["decision"], "retry")
        self.assertIn("no files changed", " ".join(result["problems"]))

    def test_implement_with_real_change_proceeds(self):
        baseline = guard.snapshot_tree(self.dir)
        Path(self.dir, "a.py").write_text("print('hi')\n", encoding="utf-8")
        report = report_text({"files": ["a.py"], "summary": "done"})
        result = guard.evaluate_wave("implement", report, cwd=self.dir, baseline=baseline)
        self.assertEqual(result["decision"], "proceed")
        self.assertTrue(any("a.py" in item for item in result["changed_files"]))

    def test_deleted_file_counts_as_a_change(self):
        Path(self.dir, "old.py").write_text("old\n", encoding="utf-8")
        baseline = guard.snapshot_tree(self.dir)
        Path(self.dir, "old.py").unlink()
        self.assertEqual(guard.changed_files(self.dir, baseline), ["old.py"])

    def test_change_check_works_outside_a_git_repo(self):
        baseline = guard.snapshot_tree(self.dir)
        Path(self.dir, "a.py").write_text("x = 1\n", encoding="utf-8")
        self.assertEqual(guard.changed_files(self.dir, baseline), ["a.py"])

    def test_output_directory_is_ignored(self):
        out = Path(self.dir, ".opencode", "multi_agent_output", "t1")
        out.mkdir(parents=True)
        (out / "state.json").write_text("{}", encoding="utf-8")
        self.assertEqual(guard.snapshot_tree(self.dir), {})
        self.assertEqual(guard.changed_files(self.dir, {}), [])

    def test_optimize_must_change_files(self):
        baseline = guard.snapshot_tree(self.dir)
        report = report_text({"optimizations": ["cache the hot path"]})
        result = guard.evaluate_wave("optimize", report, cwd=self.dir, baseline=baseline)
        self.assertEqual(result["decision"], "retry")
        self.assertIn("no files changed", " ".join(result["problems"]))

    def test_optimize_no_op_with_a_reason_may_change_nothing(self):
        baseline = guard.snapshot_tree(self.dir)
        report = report_text({"optimizations": [], "no_op_reason": "nothing to optimize"})
        result = guard.evaluate_wave("optimize", report, cwd=self.dir, baseline=baseline)
        self.assertEqual(result["decision"], "proceed")
        self.assertEqual(result["changed_files"], [])


class WaveManifestTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.out = self.dir / ".opencode" / "multi_agent_output"
        self.task_dir = self.out / "task1"
        self.cwd = str(self.dir)

    def tearDown(self):
        self._tmp.cleanup()

    def start(self, phase, wave, children):
        return guard.start_wave(
            "task1", phase, wave, children, cwd=self.cwd, output_dir=str(self.out)
        )

    def check(self, phase, wave):
        manifest = guard.load_manifest("task1", phase, wave, str(self.out))
        return guard.evaluate_wave_manifest(manifest, self.task_dir)

    def write_state(self, mode):
        self.task_dir.mkdir(parents=True, exist_ok=True)
        path = self.task_dir / "state.json"
        path.write_text(json.dumps({"task_id": "task1", "mode": mode}), encoding="utf-8")

    def test_wave_start_records_expected_children_and_snapshot(self):
        manifest = self.start("implement", "w1", ["a", "b"])
        self.assertEqual(manifest["children"], ["a", "b"])
        self.assertIn("snapshot", manifest)
        loaded = guard.load_manifest("task1", "implement", "w1", str(self.out))
        self.assertEqual(loaded["children"], ["a", "b"])

    def test_cli_wave_start_and_wave_check(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = guard.main(
                [
                    "wave-start",
                    "--task-id",
                    "task1",
                    "--phase",
                    "implement",
                    "--wave",
                    "w1",
                    "--child",
                    "a",
                    "--cwd",
                    self.cwd,
                    "--output-dir",
                    str(self.out),
                ]
            )
        self.assertEqual(code, 0)
        write_report(
            self.task_dir,
            "implement",
            "a",
            {"files": ["a.py"], "summary": "wrote a"},
        )
        (self.dir / "a.py").write_text("x = 1\n", encoding="utf-8")
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = guard.main(
                [
                    "wave-check",
                    "--task-id",
                    "task1",
                    "--phase",
                    "implement",
                    "--wave",
                    "w1",
                    "--output-dir",
                    str(self.out),
                ]
            )
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(output.getvalue())["decision"], "proceed")

    def test_missing_reports_return_wait_with_ids(self):
        self.start("implement", "w1", ["a", "b"])
        write_report(self.task_dir, "implement", "a", {"files": ["a.py"], "summary": "wrote a"})
        result = self.check("implement", "w1")
        self.assertEqual(result["decision"], "wait")
        self.assertEqual(result["missing"], ["b"])

    def test_invalid_report_is_listed_as_missing(self):
        self.start("implement", "w1", ["a", "b"])
        write_report(self.task_dir, "implement", "a", {"files": ["a.py"], "summary": "wrote a"})
        write_report(self.task_dir, "implement", "b", "not json")
        result = self.check("implement", "w1")
        self.assertEqual(result["decision"], "wait")
        self.assertEqual(result["missing"], ["b"])
        self.assertIn("b", result["invalid"])

    def test_all_reports_but_no_changes_retries(self):
        self.start("implement", "w1", ["a", "b"])
        write_report(self.task_dir, "implement", "a", {"files": ["a.py"], "summary": "wrote a"})
        write_report(self.task_dir, "implement", "b", {"files": ["b.py"], "summary": "wrote b"})
        result = self.check("implement", "w1")
        self.assertEqual(result["decision"], "retry")

    def test_all_reports_and_real_changes_proceed(self):
        self.start("implement", "w1", ["a", "b"])
        write_report(self.task_dir, "implement", "a", {"files": ["a.py"], "summary": "wrote a"})
        write_report(self.task_dir, "implement", "b", {"files": ["b.py"], "summary": "wrote b"})
        (self.dir / "a.py").write_text("x = 1\n", encoding="utf-8")
        (self.dir / "b.py").write_text("y = 1\n", encoding="utf-8")
        result = self.check("implement", "w1")
        self.assertEqual(result["decision"], "proceed")
        self.assertIn("a.py", result["changed_files"])

    def test_one_child_without_its_own_file_change_retries(self):
        self.start("implement", "w1", ["a", "b"])
        write_report(self.task_dir, "implement", "a", {"files": ["a.py"], "summary": "wrote a"})
        write_report(self.task_dir, "implement", "b", {"files": ["b.py"], "summary": "wrote b"})
        (self.dir / "a.py").write_text("x = 1\n", encoding="utf-8")
        result = self.check("implement", "w1")
        self.assertEqual(result["decision"], "retry")
        self.assertTrue(any("b.py" in problem for problem in result["problems"]))

    def test_report_reused_from_an_earlier_wave_is_rejected(self):
        self.start("verify", "w1", ["t"])
        write_report(
            self.task_dir,
            "verify",
            "t",
            {"status": "pass", "commands": [{"cmd": "pytest", "exit": 0}]},
        )
        self.assertEqual(self.check("verify", "w1")["decision"], "proceed")

        self.start("verify", "w2", ["t"])
        result = self.check("verify", "w2")
        self.assertEqual(result["decision"], "wait")
        self.assertEqual(result["missing"], ["t"])
        self.assertIn("previous wave", " ".join(result["invalid"]["t"]))

    def test_start_wave_rejects_task_id_traversal(self):
        with self.assertRaises(ValueError):
            guard.start_wave(
                "../escaped", "implement", "w1", ["a"], cwd=self.cwd, output_dir=str(self.out)
            )

    def test_manifest_records_the_task_mode(self):
        self.write_state("bugfix")
        manifest = self.start("implement", "w1", ["a"])
        self.assertEqual(manifest["mode"], "bugfix")

    def test_start_wave_first_wave_is_allowed(self):
        manifest = self.start("implement", "w1", ["a"])
        self.assertEqual(manifest["children"], ["a"])

    def test_start_wave_blocks_until_previous_wave_is_read(self):
        self.start("implement", "w1", ["a"])
        with self.assertRaises(ValueError) as ctx:
            self.start("implement", "w2", ["a"])
        self.assertIn("previous wave", str(ctx.exception))
        self.assertIn("not been read yet", str(ctx.exception))

    def test_start_wave_allows_after_previous_wave_complete(self):
        self.start("implement", "w1", ["a"])
        write_report(
            self.task_dir, "implement", "a", {"files": ["a.py"], "summary": "wrote a"}
        )
        (self.dir / "a.py").write_text("x = 1\n", encoding="utf-8")
        self.assertEqual(self.check("implement", "w1")["decision"], "proceed")
        manifest = self.start("implement", "w2", ["a"])
        self.assertEqual(manifest["wave"], "w2")
        self.assertEqual(manifest["children"], ["a"])

    def test_optimize_no_op_with_a_reason_proceeds(self):
        self.write_state("feature")
        self.start("optimize", "w1", ["o"])
        write_report(
            self.task_dir,
            "optimize",
            "o",
            {"optimizations": [], "no_op_reason": "the change is not on a hot path"},
        )
        result = self.check("optimize", "w1")
        self.assertEqual(result["decision"], "proceed")
        self.assertEqual(result["changed_files"], [])

    def test_optimize_must_change_files(self):
        self.write_state("new")
        self.start("optimize", "w1", ["o"])
        write_report(self.task_dir, "optimize", "o", {"optimizations": ["cache the hot path"]})
        result = self.check("optimize", "w1")
        self.assertEqual(result["decision"], "retry")

    def test_wave_check_enforces_review_quality(self):
        self.start("review", "w1", ["c"])
        write_report(
            self.task_dir,
            "review",
            "c",
            {"approved": True, "overall_score": 3.0, "issues": []},
        )
        result = self.check("review", "w1")
        self.assertEqual(result["decision"], "revise")

    def test_wave_check_enforces_verify_failures(self):
        self.start("verify", "w1", ["t"])
        write_report(
            self.task_dir,
            "verify",
            "t",
            {"status": "fail", "commands": [{"cmd": "pytest", "exit": 1}]},
        )
        result = self.check("verify", "w1")
        self.assertEqual(result["decision"], "revise")


class FinishTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.out = self.dir / ".opencode" / "multi_agent_output"
        self.task_dir = self.out / "task1"

    def tearDown(self):
        self._tmp.cleanup()

    def start(self, phase, wave, children):
        return guard.start_wave(
            "task1", phase, wave, children, cwd=str(self.dir), output_dir=str(self.out)
        )

    def build_complete_run(self):
        # A file changed during implement and again during optimize.
        for index, phase in enumerate(guard.PHASES):
            self.start(phase, "w1", [f"{phase}-1"])
            if phase == "implement":
                (self.dir / "a.py").write_text("x = 1\n", encoding="utf-8")
            if phase == "optimize":
                (self.dir / "a.py").write_text("x = 2\n", encoding="utf-8")

        self.write_report("plan", "plan-1", {"subtasks": [{"id": "a"}], "interfaces": {}})
        self.write_report("research", "research-1", {"findings": ["use stdlib"], "patterns": {}})
        self.write_report("implement", "implement-1", {"files": ["a.py"], "summary": "wrote a.py"})
        self.write_report(
            "review", "review-1", {"approved": True, "overall_score": 9.0, "issues": []}
        )
        self.write_report("optimize", "optimize-1", {"optimizations": ["cache"], "files": ["a.py"]})
        self.write_report(
            "verify",
            "verify-1",
            {"status": "pass", "commands": [{"cmd": "pytest", "exit": 0}]},
        )
        self.write_report("aggregate", "aggregate-1", {"project_structure": {"src/": ["a.py"]}})
        self.write_report("acceptance", "acceptance-1", {"done": True, "missing": [], "notes": "all good"})
        self.write_state()

    def write_report(self, phase, child, payload):
        write_report(self.task_dir, phase, child, payload)

    def write_state(self, statuses=None, mode=None):
        statuses = statuses or {}
        state = {
            "task_id": "task1",
            "phases": {
                phase: {"status": statuses.get(phase, "done")} for phase in guard.PHASES
            },
        }
        if mode is not None:
            state["mode"] = mode
        path = self.task_dir / "state.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(state), encoding="utf-8")

    def drop_optimize(self):
        guard._manifest_path(self.task_dir, "optimize", "w1").unlink()
        guard.report_path(self.task_dir, "optimize", "optimize-1").unlink()

    def test_complete_run_finishes(self):
        self.build_complete_run()
        result = guard.evaluate_finish("task1", str(self.out))
        self.assertTrue(result["ok"], result["problems"])

    def test_finish_command_exits_zero(self):
        self.build_complete_run()
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = guard.main(["finish", "--task-id", "task1", "--output-dir", str(self.out)])
        self.assertEqual(code, 0)
        self.assertIn("OK", output.getvalue())

    def test_missing_report_blocks_finish(self):
        self.build_complete_run()
        guard.report_path(self.task_dir, "research", "research-1").unlink()
        result = guard.evaluate_finish("task1", str(self.out))
        self.assertFalse(result["ok"])
        self.assertTrue(any("research" in problem for problem in result["problems"]))

    def test_unfinished_phase_blocks_finish(self):
        self.build_complete_run()
        self.write_state({"verify": "failed"})
        result = guard.evaluate_finish("task1", str(self.out))
        self.assertFalse(result["ok"])
        self.assertTrue(any("phase verify" in problem for problem in result["problems"]))

    def test_failed_last_verify_blocks_finish(self):
        self.build_complete_run()
        self.write_report(
            "verify",
            "verify-1",
            {"status": "fail", "commands": [{"cmd": "pytest", "exit": 1}]},
        )
        with contextlib.redirect_stdout(io.StringIO()):
            code = guard.main(["finish", "--task-id", "task1", "--output-dir", str(self.out)])
        self.assertEqual(code, 1)

    def test_non_zero_command_with_status_pass_blocks_finish(self):
        self.build_complete_run()
        self.write_report(
            "verify",
            "verify-1",
            {"status": "pass", "commands": [{"cmd": "pytest", "exit": 1}]},
        )
        result = guard.evaluate_finish("task1", str(self.out))
        self.assertFalse(result["ok"])

    def test_not_done_acceptance_blocks_finish(self):
        self.build_complete_run()
        self.write_report(
            "acceptance",
            "acceptance-1",
            {"done": False, "route": "implement", "missing": ["x"]},
        )
        result = guard.evaluate_finish("task1", str(self.out))
        self.assertFalse(result["ok"])

    def test_later_verify_pass_overrides_earlier_failure(self):
        self.build_complete_run()
        # Add an earlier failing verify wave and a later passing one.
        self.start("verify", "w0", ["verify-old"])
        self.write_report(
            "verify",
            "verify-old",
            {"status": "fail", "commands": [{"cmd": "pytest", "exit": 1}]},
        )
        self.start("verify", "w2", ["verify-new"])
        self.write_report(
            "verify",
            "verify-new",
            {"status": "pass", "commands": [{"cmd": "pytest", "exit": 0}]},
        )
        result = guard.evaluate_finish("task1", str(self.out))
        self.assertTrue(result["ok"], result["problems"])

    def test_explicitly_skipped_phase_does_not_block_finish(self):
        self.build_complete_run()
        self.write_state({"research": "skipped"})
        guard._manifest_path(self.task_dir, "research", "w1").unlink()
        result = guard.evaluate_finish("task1", str(self.out))
        self.assertTrue(result["ok"], result["problems"])

    def test_failed_phase_still_blocks_finish(self):
        self.build_complete_run()
        self.write_state({"research": "failed"})
        result = guard.evaluate_finish("task1", str(self.out))
        self.assertFalse(result["ok"])
        self.assertTrue(any("phase research" in problem for problem in result["problems"]))

    def test_bugfix_skipped_optimize_finishes(self):
        self.build_complete_run()
        self.drop_optimize()
        self.write_state({"optimize": "skipped"}, mode="bugfix")
        result = guard.evaluate_finish("task1", str(self.out))
        self.assertTrue(result["ok"], result["problems"])

    def test_feature_skipped_optimize_is_not_enough(self):
        self.build_complete_run()
        self.drop_optimize()
        self.write_state({"optimize": "skipped"}, mode="feature")
        result = guard.evaluate_finish("task1", str(self.out))
        self.assertFalse(result["ok"])
        self.assertTrue(any("optimize" in problem for problem in result["problems"]))

    def test_new_mode_may_not_skip_optimize(self):
        self.build_complete_run()
        self.drop_optimize()
        self.write_state({"optimize": "skipped"}, mode="new")
        result = guard.evaluate_finish("task1", str(self.out))
        self.assertFalse(result["ok"])
        self.assertTrue(any("optimize" in problem for problem in result["problems"]))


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

    def test_acceptance_cannot_route_to_itself(self):
        report = '{"done": false, "route": "acceptance", "missing": ["x"]}'
        result = guard.evaluate_acceptance(report, round_number=1, max_rounds=2)
        self.assertEqual(result["decision"], "retry")

    def test_done_true_with_missing_items_retries(self):
        report = '{"done": true, "missing": ["DELETE route missing"]}'
        result = guard.evaluate_acceptance(report, round_number=1, max_rounds=2)
        self.assertEqual(result["decision"], "retry")
        self.assertIn("DELETE route missing", result["missing"])

    def test_not_done_without_missing_items_retries(self):
        report = '{"done": false, "route": "implement"}'
        result = guard.evaluate_acceptance(report, round_number=1, max_rounds=2)
        self.assertEqual(result["decision"], "retry")

    def test_bugfix_reroutes_optimize_to_implement(self):
        report = '{"done": false, "route": "optimize", "missing": ["x"]}'
        result = guard.evaluate_acceptance(report, mode="bugfix")
        self.assertEqual(result["route"], "implement")

    def test_new_mode_keeps_an_optimize_route(self):
        report = '{"done": false, "route": "optimize", "missing": ["x"]}'
        result = guard.evaluate_acceptance(report, mode="new")
        self.assertEqual(result["route"], "optimize")

    def test_accept_cli_reads_the_mode_from_the_checkpoint(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp, ".opencode", "multi_agent_output")
            task_dir = out / "task1"
            task_dir.mkdir(parents=True)
            (task_dir / "state.json").write_text(
                json.dumps({"task_id": "task1", "mode": "bugfix"}), encoding="utf-8"
            )
            report = '{"done": false, "route": "optimize", "missing": ["x"]}'
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                code = guard.main(
                    [
                        "accept",
                        "--report",
                        report,
                        "--task-id",
                        "task1",
                        "--output-dir",
                        str(out),
                    ]
                )
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(output.getvalue())["route"], "implement")


if __name__ == "__main__":
    unittest.main()
