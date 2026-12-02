#!/usr/bin/env python3
"""Propagate models.yaml into the agent definitions and skill.yaml.

Usage::

    python skill/scripts/sync_models.py            # rewrite the files
    python skill/scripts/sync_models.py --check    # fail if anything drifted

`--check` is the one to run in CI: it exits non-zero as soon as an agent file
or skill.yaml disagrees with models.yaml.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from pipeline_config import (  # noqa: E402
    agent_dirs,
    read_agent_model,
    read_models,
    read_skill_models,
    repo_root,
    set_agent_model,
    set_skill_models,
    skill_dir,
)


def agent_files(models: Dict[str, str]) -> List[Tuple[Path, str]]:
    """Every agent markdown file that should exist, with its expected model."""
    targets: List[Tuple[Path, str]] = []
    for directory in agent_dirs():
        for agent, model in models.items():
            path = directory / f"{agent}.md"
            if path.is_file():
                targets.append((path, model))
    return targets


def sync(check: bool = False) -> int:
    models = read_models()
    if not models:
        print("error: models.yaml has no agents", file=sys.stderr)
        return 1

    drift: List[str] = []
    changed: List[Path] = []

    for path, expected in agent_files(models):
        current = read_agent_model(path)
        if current == expected:
            continue
        drift.append(f"{path}: {current} -> {expected}")
        if not check:
            text = path.read_text(encoding="utf-8")
            path.write_text(set_agent_model(text, expected), encoding="utf-8")
            changed.append(path)

    skill_yaml = skill_dir() / "skill.yaml"
    if skill_yaml.is_file():
        current_models = read_skill_models(skill_yaml)
        for agent, expected in models.items():
            if agent not in current_models:
                continue
            if current_models[agent] != expected:
                drift.append(f"{skill_yaml}: {agent} {current_models[agent]} -> {expected}")
                if not check:
                    text = skill_yaml.read_text(encoding="utf-8")
                    skill_yaml.write_text(set_skill_models(text, models), encoding="utf-8")
                    changed.append(skill_yaml)
                break

    if check:
        if drift:
            print("model drift detected:")
            for line in drift:
                print(f"  - {line}")
            print("run: python skill/scripts/sync_models.py")
            return 1
        print("models are in sync")
        return 0

    if changed:
        for path in changed:
            print(f"updated {path}")
    else:
        print("nothing to update")
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Sync models.yaml into the agent files")
    parser.add_argument("--check", action="store_true", help="report drift instead of fixing it")
    args = parser.parse_args(argv)
    return sync(check=args.check)


if __name__ == "__main__":
    raise SystemExit(main())
