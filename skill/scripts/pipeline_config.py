"""Helpers for reading and writing the pipeline's model configuration.

`models.yaml` is the single source of truth for which model every agent uses.
This module is dependency-free on purpose: the skill must work in any Python
3.8+ environment without installing PyYAML.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List, Optional

MODELS_FILENAME = "models.yaml"


def skill_dir() -> Path:
    """Directory that holds SKILL.md, skill.yaml, models.yaml and scripts/."""
    return Path(__file__).resolve().parents[1]


def repo_root() -> Optional[Path]:
    """Repository root when running from a checkout, otherwise None."""
    parent = skill_dir().parent
    if (parent / "agents").is_dir() and (parent / "commands").is_dir():
        return parent
    return None


def config_dir() -> Path:
    """OpenCode user configuration directory."""
    return Path.home() / ".config" / "opencode"


def models_path() -> Path:
    return skill_dir() / MODELS_FILENAME


def read_models(path: Optional[Path] = None) -> Dict[str, str]:
    """Read the `agents:` mapping from models.yaml."""
    target = Path(path) if path else models_path()
    models: Dict[str, str] = {}
    in_agents = False
    for raw in target.read_text(encoding="utf-8").splitlines():
        if not raw.strip() or raw.strip().startswith("#"):
            continue
        if not raw.startswith((" ", "\t")):
            in_agents = raw.strip() == "agents:"
            continue
        if not in_agents or ":" not in raw:
            continue
        key, _, value = raw.strip().partition(":")
        models[key.strip().strip("\"'")] = value.strip().strip("\"'")
    return models


def agent_dirs() -> List[Path]:
    """Every directory that holds agent definition files."""
    found: List[Path] = []
    root = repo_root()
    if root is not None:
        found.append(root / "agents")
    installed = config_dir() / "agents"
    if installed.is_dir():
        found.append(installed)
    return found


def read_agent_model(path: Path) -> Optional[str]:
    """Read the `model:` field from an agent markdown frontmatter block."""
    text = Path(path).read_text(encoding="utf-8")
    if not text.startswith("---"):
        return None
    end = text.find("\n---", 3)
    frontmatter = text[3:end] if end != -1 else text
    match = re.search(r"^model:\s*(\S+)\s*$", frontmatter, re.MULTILINE)
    return match.group(1) if match else None


def set_agent_model(text: str, model: str) -> str:
    """Replace the `model:` field in an agent markdown frontmatter block."""
    if not text.startswith("---"):
        raise ValueError("agent file has no frontmatter")
    end = text.find("\n---", 3)
    if end == -1:
        raise ValueError("agent file has no closing frontmatter")
    frontmatter = text[3:end]
    updated, count = re.subn(
        r"^model:\s*\S+\s*$",
        f"model: {model}",
        frontmatter,
        count=1,
        flags=re.MULTILINE,
    )
    if count == 0:
        raise ValueError("agent frontmatter has no model field")
    return text[:3] + updated + text[end:]


def read_skill_models(path: Optional[Path] = None) -> Dict[str, str]:
    """Read the `model:` field of every subagent declared in skill.yaml."""
    target = Path(path) if path else skill_dir() / "skill.yaml"
    models: Dict[str, str] = {}
    current: Optional[str] = None
    for raw in target.read_text(encoding="utf-8").splitlines():
        name_match = re.match(r'^\s*-\s*name:\s*"?([^"\s]+)"?', raw)
        if name_match:
            current = name_match.group(1)
            continue
        model_match = re.match(r'^\s*model:\s*"?([^"\s]+)"?', raw)
        if model_match and current:
            models[current] = model_match.group(1)
    return models


def set_skill_models(text: str, models: Dict[str, str]) -> str:
    """Rewrite the `model:` field of every subagent block in skill.yaml."""
    lines = text.splitlines(keepends=True)
    current: Optional[str] = None
    for index, raw in enumerate(lines):
        name_match = re.match(r'^\s*-\s*name:\s*"?([^"\s]+)"?', raw)
        if name_match:
            current = name_match.group(1)
            continue
        model_match = re.match(r'^(\s*model:\s*)"?[^"\s]+"?(.*)$', raw.rstrip("\n"))
        if model_match and current in models:
            newline = "\n" if raw.endswith("\n") else ""
            lines[index] = f'{model_match.group(1)}"{models[current]}"{model_match.group(2)}{newline}'
            current = None
    return "".join(lines)
