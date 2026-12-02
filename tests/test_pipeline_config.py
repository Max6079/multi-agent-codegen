"""Unit tests for skill/scripts/pipeline_config.py (stdlib only)."""
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "skill" / "scripts"
sys.path.insert(0, str(SCRIPTS))

import pipeline_config  # noqa: E402

AGENT_MD = """---
description: Example agent
mode: subagent
model: nvidia/nvidia/nemotron-3.5-bolt-e4b
color: "#73daca"
---

Body text.
"""


class PipelineConfigTests(unittest.TestCase):
    def test_read_models_parses_the_agents_mapping(self):
        models = pipeline_config.read_models()
        self.assertIn("aggregator", models)
        self.assertIn("tester", models)
        for value in models.values():
            self.assertRegex(value, r"^[a-z0-9_.-]+(?:/[a-zA-Z0-9._-]+)+$")

    def test_read_agent_model_reads_frontmatter(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "worker.md"
            path.write_text(AGENT_MD, encoding="utf-8")
            self.assertEqual(
                pipeline_config.read_agent_model(path),
                "nvidia/nvidia/nemotron-3.5-bolt-e4b",
            )

    def test_read_agent_model_without_frontmatter(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "worker.md"
            path.write_text("no frontmatter here", encoding="utf-8")
            self.assertIsNone(pipeline_config.read_agent_model(path))

    def test_set_agent_model_replaces_only_the_frontmatter(self):
        updated = pipeline_config.set_agent_model(AGENT_MD, "opencode/deepseek-v4.1-flash-free")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "worker.md"
            path.write_text(updated, encoding="utf-8")
            self.assertEqual(
                pipeline_config.read_agent_model(path),
                "opencode/deepseek-v4.1-flash-free",
            )
        self.assertIn("Body text.", updated)
        self.assertNotIn("nemotron-3.5-bolt", updated)

    def test_set_agent_model_requires_frontmatter(self):
        with self.assertRaises(ValueError):
            pipeline_config.set_agent_model("plain text", "x/y")

    def test_read_skill_models_reads_subagent_blocks(self):
        models = pipeline_config.read_skill_models()
        self.assertIn("planner", models)
        self.assertIn("aggregator", models)

    def test_set_skill_models_updates_only_known_agents(self):
        text = (
            'subagents:\n'
            '  - name: "planner"\n'
            '    model: "old/model"\n'
            '  - name: "other"\n'
            '    model: "keep/model"\n'
        )
        updated = pipeline_config.set_skill_models(text, {"planner": "new/model"})
        self.assertIn('model: "new/model"', updated)
        self.assertIn('model: "keep/model"', updated)

    def test_models_and_skill_yaml_agree(self):
        models = pipeline_config.read_models()
        skill_models = pipeline_config.read_skill_models()
        for agent, model in skill_models.items():
            if agent in models:
                self.assertEqual(model, models[agent], f"{agent} drifted from models.yaml")


if __name__ == "__main__":
    unittest.main()
