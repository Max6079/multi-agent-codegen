"""Unit tests for skill/scripts/task_mode.py (stdlib only)."""
import importlib.util
import unittest
from pathlib import Path

TASK_MODE_PY = Path(__file__).resolve().parents[1] / "skill" / "scripts" / "task_mode.py"
spec = importlib.util.spec_from_file_location("pipeline_task_mode", TASK_MODE_PY)
task_mode = importlib.util.module_from_spec(spec)
assert spec and spec.loader
spec.loader.exec_module(task_mode)


class NormalizeTests(unittest.TestCase):
    def test_empty_means_auto(self):
        self.assertEqual(task_mode.normalize_mode(None), "auto")
        self.assertEqual(task_mode.normalize_mode(""), "auto")
        self.assertEqual(task_mode.normalize_mode("   "), "auto")

    def test_case_and_whitespace_are_ignored(self):
        self.assertEqual(task_mode.normalize_mode(" BUGFIX "), "bugfix")
        self.assertEqual(task_mode.normalize_mode("Feature"), "feature")

    def test_unknown_mode_raises(self):
        with self.assertRaises(ValueError):
            task_mode.normalize_mode("refactor")


class ResolveTests(unittest.TestCase):
    def test_explicit_mode_is_kept(self):
        self.assertEqual(task_mode.resolve_mode("bugfix", "add pagination", True), "bugfix")
        self.assertEqual(task_mode.resolve_mode("new", "fix a bug", False), "new")

    def test_auto_on_empty_repo_is_new(self):
        self.assertEqual(task_mode.resolve_mode("auto", "create a REST API", False), "new")

    def test_auto_with_sources_and_fix_request_is_bugfix(self):
        self.assertEqual(
            task_mode.resolve_mode("auto", "Fix the crash on POST /tasks", True), "bugfix"
        )

    def test_auto_with_sources_and_feature_request_is_feature(self):
        self.assertEqual(
            task_mode.resolve_mode("auto", "Add pagination to GET /tasks", True), "feature"
        )

    def test_error_handling_is_not_mistaken_for_a_bugfix(self):
        self.assertEqual(
            task_mode.resolve_mode("auto", "Add error handling to the upload endpoint", True),
            "feature",
        )

    def test_words_that_merely_contain_a_hint_are_not_bugfixes(self):
        for request in (
            "Add debug logging to the server",
            "Rename the prefix field",
            "Rename the suffix field",
            "Add a fixture for the parser",
            "Serve on port 5000",
        ):
            with self.subTest(request=request):
                self.assertEqual(
                    task_mode.resolve_mode("auto", request, True), "feature"
                )

    def test_a_real_defect_word_is_still_a_bugfix(self):
        for request in (
            "Fix the crash on POST /tasks",
            "The parser has a bug",
            "hotfix the failing test",
            "The endpoint returns 500",
        ):
            with self.subTest(request=request):
                self.assertEqual(
                    task_mode.resolve_mode("auto", request, True), "bugfix"
                )


class ProfileTests(unittest.TestCase):
    def test_new_runs_every_phase_and_documents_fully(self):
        profile = task_mode.profile("new")
        self.assertEqual(profile["optimize"], "run")
        self.assertEqual(profile["optimize_scope"], "full")
        self.assertEqual(profile["docs"], "full")
        self.assertEqual(profile["planner_min_subtasks"], 2)
        self.assertEqual(profile["planner_max_subtasks"], 6)

    def test_feature_scopes_the_optimizer_and_the_docs(self):
        profile = task_mode.profile("feature")
        self.assertEqual(profile["optimize"], "run")
        self.assertEqual(profile["optimize_scope"], "changed")
        self.assertEqual(profile["docs"], "additive")
        self.assertEqual(profile["planner_min_subtasks"], 1)

    def test_bugfix_skips_optimization_and_docs(self):
        profile = task_mode.profile("bugfix")
        self.assertEqual(profile["optimize"], "skip")
        self.assertEqual(profile["optimize_scope"], "none")
        self.assertEqual(profile["docs"], "none")
        self.assertEqual(profile["planner_max_subtasks"], 2)
        self.assertEqual(profile["refinement_iterations"], 1)

    def test_auto_uses_the_strict_new_profile(self):
        profile = task_mode.profile("auto")
        self.assertEqual(profile["mode"], "new")
        self.assertEqual(profile["optimize"], "run")

    def test_profiles_are_copies(self):
        profile = task_mode.profile("new")
        profile["optimize"] = "skip"
        self.assertEqual(task_mode.PROFILES["new"]["optimize"], "run")

    def test_describe_mentions_the_mode(self):
        self.assertIn("mode=bugfix", task_mode.describe("bugfix"))


if __name__ == "__main__":
    unittest.main()
