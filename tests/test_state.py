"""Unit tests for skill/scripts/state.py (stdlib only)."""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

STATE_PY = Path(__file__).resolve().parents[1] / "skill" / "scripts" / "state.py"
spec = importlib.util.spec_from_file_location("pipeline_state", STATE_PY)
state = importlib.util.module_from_spec(spec)
assert spec and spec.loader
spec.loader.exec_module(state)


class StateTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = self._tmp.name
        state.init_state("task1", "build a todo api", self.dir)

    def tearDown(self):
        self._tmp.cleanup()

    def test_init_creates_all_phases_pending(self):
        data = state.load(self.dir, "task1")
        self.assertEqual(set(data["phases"]), set(state.PHASES))
        for phase in state.PHASES:
            self.assertEqual(data["phases"][phase]["status"], "pending")
            self.assertEqual(data["phases"][phase]["attempts"], 0)
        self.assertEqual(data["next_phase"], "plan")

    def test_init_defaults_to_auto_mode(self):
        self.assertEqual(state.load(self.dir, "task1")["mode"], "auto")

    def test_checkpoint_without_a_mode_gets_the_default(self):
        path = state.state_path(self.dir, "legacy")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps({"task_id": "legacy", "phases": {}}), encoding="utf-8"
        )
        self.assertEqual(state.load(self.dir, "legacy")["mode"], "auto")

    def test_init_records_a_concrete_mode(self):
        state.init_state("task2", "fix the login crash", self.dir, mode="bugfix")
        self.assertEqual(state.load(self.dir, "task2")["mode"], "bugfix")

    def test_init_rejects_an_unknown_mode(self):
        with self.assertRaises(ValueError):
            state.init_state("task2", "x", self.dir, mode="refactor")
        self.assertFalse(state.state_path(self.dir, "task2").exists())

    def test_set_mode_updates_the_checkpoint(self):
        state.set_mode("task1", "feature", self.dir)
        self.assertEqual(state.load(self.dir, "task1")["mode"], "feature")
        with self.assertRaises(ValueError):
            state.set_mode("task1", "nope", self.dir)

    def test_next_phase_advances_as_phases_complete(self):
        state.checkpoint("task1", "plan", "done", output_dir=self.dir)
        self.assertEqual(state.load(self.dir, "task1")["next_phase"], "research")

        state.checkpoint("task1", "research", "done", output_dir=self.dir)
        self.assertEqual(state.load(self.dir, "task1")["next_phase"], "implement")

    def test_failed_phase_stays_next_and_counts_attempts(self):
        state.checkpoint("task1", "plan", "done", output_dir=self.dir)
        state.checkpoint("task1", "research", "failed", note="no results", output_dir=self.dir)
        data = state.load(self.dir, "task1")
        self.assertEqual(data["next_phase"], "research")
        self.assertEqual(data["phases"]["research"]["attempts"], 1)
        self.assertEqual(data["phases"]["research"]["note"], "no results")

    def test_skipped_phase_is_treated_as_finished(self):
        state.checkpoint("task1", "plan", "done", output_dir=self.dir)
        state.checkpoint("task1", "research", "skipped", output_dir=self.dir)
        self.assertEqual(state.load(self.dir, "task1")["next_phase"], "implement")

    def test_all_done_returns_none(self):
        for phase in state.PHASES:
            state.checkpoint("task1", phase, "done", output_dir=self.dir)
        data = state.load(self.dir, "task1")
        self.assertIsNone(state.compute_next(data))
        self.assertIsNone(data["next_phase"])

    def test_artifacts_are_recorded_once(self):
        state.checkpoint("task1", "plan", "done", artifacts=["plan.json"], output_dir=self.dir)
        state.checkpoint("task1", "plan", "done", artifacts=["plan.json"], output_dir=self.dir)
        data = state.load(self.dir, "task1")
        self.assertEqual(data["phases"]["plan"]["artifacts"], ["plan.json"])

    def test_invalid_phase_and_status_raise(self):
        with self.assertRaises(ValueError):
            state.checkpoint("task1", "nope", "done", output_dir=self.dir)
        with self.assertRaises(ValueError):
            state.checkpoint("task1", "plan", "nope", output_dir=self.dir)

    def test_load_missing_task_raises(self):
        with self.assertRaises(FileNotFoundError):
            state.load(self.dir, "missing")

    def test_list_tasks_reports_next_phase(self):
        state.checkpoint("task1", "plan", "done", output_dir=self.dir)
        tasks = state.list_tasks(self.dir)
        self.assertEqual(len(tasks), 1)
        self.assertEqual(tasks[0]["task_id"], "task1")
        self.assertEqual(tasks[0]["mode"], "auto")
        self.assertEqual(tasks[0]["next_phase"], "research")

    def test_init_is_idempotent_without_force(self):
        state.checkpoint("task1", "plan", "done", output_dir=self.dir)
        state.init_state("task1", "ignored", self.dir)
        self.assertEqual(state.load(self.dir, "task1")["phases"]["plan"]["status"], "done")

    def test_task_id_traversal_is_rejected(self):
        for task_id in ("../escaped", "a/b", "a\\b", "..", ".hidden"):
            with self.subTest(task_id=task_id):
                with self.assertRaises(ValueError):
                    state.init_state(task_id, "request", self.dir)

    def test_state_file_is_valid_json(self):
        path = state.state_path(self.dir, "task1")
        with open(path, encoding="utf-8") as handle:
            json.load(handle)

    def test_compute_next_tolerates_missing_phases(self):
        partial = {"phases": {"plan": {"status": "done"}}}
        self.assertEqual(state.compute_next(partial), "research")
        self.assertEqual(state.compute_next({}), "plan")

    def test_load_fills_phases_missing_from_an_old_checkpoint(self):
        path = state.state_path(self.dir, "task-old")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps({"task_id": "task-old", "phases": {"plan": {"status": "done"}}}),
            encoding="utf-8",
        )
        data = state.load(self.dir, "task-old")
        self.assertEqual(data["next_phase"], "research")
        for phase in state.PHASES:
            self.assertIn(phase, data["phases"])
        self.assertEqual(data["phases"]["research"]["status"], "pending")

    def test_list_tasks_skips_malformed_checkpoints_with_warnings(self):
        state.checkpoint("task1", "plan", "done", output_dir=self.dir)
        bad_dir = Path(self.dir) / "bad"
        bad_dir.mkdir(parents=True)
        (bad_dir / "state.json").write_text("not json", encoding="utf-8")
        wrong_shape = Path(self.dir) / "wrong-shape"
        wrong_shape.mkdir(parents=True)
        (wrong_shape / "state.json").write_text('{"phases": []}', encoding="utf-8")

        warnings = []
        tasks = state.list_tasks(self.dir, warnings)
        self.assertEqual([task["task_id"] for task in tasks], ["task1"])
        self.assertEqual(len(warnings), 2)
        self.assertTrue(any("bad" in warning for warning in warnings))
        self.assertTrue(any("wrong-shape" in warning for warning in warnings))


if __name__ == "__main__":
    unittest.main()
