#!/usr/bin/env python3
"""Check that a multi-agent installation is complete and consistent.

Usage::

    python skill/scripts/doctor.py
    python skill/scripts/doctor.py --config-dir ~/.config/opencode

Reports one line per check and exits non-zero when something is broken.
"""
from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from pipeline_config import (  # noqa: E402
    agent_dirs,
    config_dir,
    read_agent_model,
    read_models,
    read_skill_models,
    repo_root,
    skill_dir,
)

EXPECTED_AGENTS = [
    "multi-agent-orchestrator",
    "planner",
    "researcher",
    "worker",
    "critic",
    "optimizer",
    "tester",
    "aggregator",
    "acceptor",
]

EXPECTED_COMMANDS = ["generate", "verify", "resume", "pr", "demo", "list-agents"]

SKILL_FILES = ["SKILL.md", "skill.yaml", "models.yaml", "scripts/state.py", "scripts/ship.py"]

MODEL_LITERAL = re.compile(r'"(?:nvidia|opencode|anthropic|google)/[^"]+"')


class Report:
    def __init__(self) -> None:
        self.failures = 0
        self.warnings = 0

    def ok(self, message: str) -> None:
        print(f"[ok]   {message}")

    def warn(self, message: str) -> None:
        self.warnings += 1
        print(f"[warn] {message}")

    def fail(self, message: str) -> None:
        self.failures += 1
        print(f"[fail] {message}")


def check_python(report: Report) -> None:
    if sys.version_info >= (3, 8):
        report.ok(f"python {sys.version.split()[0]}")
    else:
        report.fail(f"python {sys.version.split()[0]} is too old, need 3.8+")


def check_skill_files(report: Report) -> None:
    base = skill_dir()
    for name in SKILL_FILES:
        path = base / name
        if path.is_file():
            report.ok(f"skill file {name}")
        else:
            report.fail(f"missing skill file {name} (expected in {base})")


def check_models(report: Report) -> Dict[str, str]:
    try:
        models = read_models()
    except OSError as exc:
        report.fail(f"cannot read models.yaml: {exc}")
        return {}
    if not models:
        report.fail("models.yaml has no agents")
        return models
    for agent in EXPECTED_AGENTS:
        if agent in models:
            report.ok(f"models.yaml defines {agent}")
        else:
            report.fail(f"models.yaml is missing {agent}")
    return models


def check_agents(report: Report, models: Dict[str, str]) -> None:
    directories = agent_dirs()
    if not directories:
        report.fail("no agents directory found (expected agents/ or ~/.config/opencode/agents)")
        return
    for directory in directories:
        for agent, expected in models.items():
            path = directory / f"{agent}.md"
            if not path.is_file():
                report.fail(f"{path} is missing")
                continue
            current = read_agent_model(path)
            if current == expected:
                report.ok(f"{path.name} uses {expected}")
            else:
                report.fail(f"{path.name} uses {current}, expected {expected}")


def check_skill_yaml(report: Report, models: Dict[str, str]) -> None:
    path = skill_dir() / "skill.yaml"
    if not path.is_file():
        return
    current = read_skill_models(path)
    for agent, expected in models.items():
        if agent not in current:
            continue
        if current[agent] == expected:
            report.ok(f"skill.yaml {agent} uses {expected}")
        else:
            report.fail(f"skill.yaml {agent} uses {current[agent]}, expected {expected}")


def check_commands(report: Report, config: Path) -> None:
    locations: List[Path] = []
    root = repo_root()
    if root is not None:
        locations.append(root / "commands" / "multi_agent_codegen")
    installed = config / "commands" / "multi_agent_codegen"
    if installed.is_dir():
        locations.append(installed)

    if not locations:
        report.warn("no commands directory found")
        return

    for location in locations:
        for command in EXPECTED_COMMANDS:
            path = location / f"{command}.md"
            if path.is_file():
                report.ok(f"command {command} in {location}")
            else:
                report.fail(f"missing command {command} in {location}")


def check_handlers(report: Report) -> None:
    path = skill_dir() / "handlers.py"
    if not path.is_file():
        return
    literals = MODEL_LITERAL.findall(path.read_text(encoding="utf-8"))
    if literals:
        report.fail(f"handlers.py hardcodes {len(literals)} model literal(s); read them from models.yaml")
    else:
        report.ok("handlers.py reads models from models.yaml")


def check_tools(report: Report) -> None:
    if shutil.which("git"):
        report.ok("git is on PATH")
    else:
        report.fail("git is not on PATH")

    if not shutil.which("gh"):
        report.warn("gh is not on PATH (pull-request delivery will not work)")
        return
    result = subprocess.run(["gh", "auth", "status"], capture_output=True, text=True)
    if result.returncode == 0:
        report.ok("gh is authenticated")
    else:
        report.warn("gh is installed but not authenticated (run: gh auth login)")


def check_output_dir(report: Report, output_dir: Path) -> None:
    try:
        output_dir.mkdir(parents=True, exist_ok=True)
        probe = output_dir / ".doctor-probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        report.ok(f"output directory {output_dir} is writable")
    except OSError as exc:
        report.fail(f"output directory {output_dir} is not writable: {exc}")


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Validate a multi-agent installation")
    parser.add_argument("--config-dir", default=None, help="OpenCode config directory")
    parser.add_argument("--output-dir", default=".opencode/multi_agent_output")
    args = parser.parse_args(argv)

    config = Path(args.config_dir).expanduser() if args.config_dir else config_dir()
    report = Report()

    print("multi-agent-codegen doctor")
    print("-" * 60)
    check_python(report)
    check_skill_files(report)
    models = check_models(report)
    check_agents(report, models)
    check_skill_yaml(report, models)
    check_commands(report, config)
    check_handlers(report)
    check_tools(report)
    check_output_dir(report, Path(args.output_dir))

    print("-" * 60)
    print(f"{report.failures} failure(s), {report.warnings} warning(s)")
    return 1 if report.failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
