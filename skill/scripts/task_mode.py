#!/usr/bin/env python3
"""Task modes for the multi-agent pipeline.

A run is not always a greenfield build. The same pipeline also has to add a
feature to an existing repository and fix a single bug without rewriting the
project around it. A *task mode* tells the pipeline how much process the
request deserves:

``new``
    Build a new project or a new standalone component. Full pipeline, full
    documentation, the optimizer must produce measurable changes.

``feature``
    Extend an existing repository. Research, implement and review still run;
    optimization is optional and may report a no-op; documentation is additive
    and existing docs are left alone.

``bugfix``
    Fix a defect in an existing repository. The plan stays at one or two
    subtasks, the optimizer is skipped unless the bug is about performance, and
    the aggregator does not touch the documentation.

``auto``
    Let the orchestrator resolve the mode from the request and the repository.
    It resolves before the checkpoint is created, so the checkpoint (and the
    guardrails) always see one of the three concrete modes.

The module is deliberately dependency-free (Python 3.8+) and shared by
``state.py`` and ``guard.py`` so both agree on the same profile.
"""
from __future__ import annotations

import re
from typing import Any, Dict

MODES = ("auto", "new", "feature", "bugfix")
CONCRETE_MODES = ("new", "feature", "bugfix")
DEFAULT_MODE = "auto"
FALLBACK_MODE = "new"

# Hints that a request is a defect report rather than a new capability. Only
# strong, unambiguous words are listed: "error" or "issue" alone also show up
# in feature requests ("add error handling").
BUGFIX_HINTS = (
    "bug",
    "bugs",
    "broken",
    "crash",
    "crashes",
    "crashing",
    "regression",
    "traceback",
    "hotfix",
    "failing",
    "fails",
    "failure",
    "fix",
    "fixes",
    "fixing",
    "doesn't work",
    "does not work",
    "not working",
    "stopped working",
    "500",
)

# Per-mode pipeline profile. ``optimize`` is one of ``required``, ``optional``
# or ``skip``; ``docs`` is ``full``, ``additive`` or ``none``.
PROFILES: Dict[str, Dict[str, Any]] = {
    "new": {
        "planner_min_subtasks": 2,
        "planner_max_subtasks": 6,
        "optimize": "required",
        "docs": "full",
        "refinement_iterations": 2,
        "require_changes": {"implement": True, "optimize": True},
        "scope": "Build the requested project or component from scratch.",
    },
    "feature": {
        "planner_min_subtasks": 1,
        "planner_max_subtasks": 4,
        "optimize": "optional",
        "docs": "additive",
        "refinement_iterations": 2,
        "require_changes": {"implement": True, "optimize": False},
        "scope": "Extend the existing repository without restructuring it.",
    },
    "bugfix": {
        "planner_min_subtasks": 1,
        "planner_max_subtasks": 2,
        "optimize": "skip",
        "docs": "none",
        "refinement_iterations": 1,
        "require_changes": {"implement": True, "optimize": False},
        "scope": "Fix the reported defect and add a regression test.",
    },
}


def normalize_mode(mode: Any) -> str:
    """Return a valid lowercase mode; empty/None means ``auto``."""
    if mode is None or (isinstance(mode, str) and not mode.strip()):
        return DEFAULT_MODE
    value = str(mode).strip().lower()
    if value not in MODES:
        raise ValueError(f"unknown mode {mode!r}; expected one of {', '.join(MODES)}")
    return value


def suggest_mode(request: str, has_sources: bool) -> str:
    """Best-effort mode for ``auto``: new project, bug fix, or feature."""
    if not has_sources:
        return "new"
    text = (request or "").lower()
    if any(hint in text for hint in BUGFIX_HINTS):
        return "bugfix"
    return "feature"


def resolve_mode(mode: Any, request: str = "", has_sources: bool = False) -> str:
    """Turn ``auto`` into a concrete mode; keep an explicit mode as given."""
    value = normalize_mode(mode)
    if value == "auto":
        return suggest_mode(request, has_sources)
    return value


def profile(mode: Any) -> Dict[str, Any]:
    """Return the profile for a concrete mode.

    ``auto`` falls back to the ``new`` profile, the strictest one, so a run
    that never resolved its mode cannot silently skip work.
    """
    value = normalize_mode(mode)
    if value == "auto":
        value = FALLBACK_MODE
    base = PROFILES[value]
    # Return a copy so callers cannot mutate the shared profile.
    result = dict(base)
    result["require_changes"] = dict(base["require_changes"])
    result["mode"] = value
    return result


def optimize_policy(mode: Any) -> str:
    return str(profile(mode)["optimize"])


def docs_policy(mode: Any) -> str:
    return str(profile(mode)["docs"])


def requires_changes(mode: Any, phase: str) -> bool:
    """Whether a phase must change real files in this mode."""
    return bool(profile(mode)["require_changes"].get(phase, False))


def planner_limits(mode: Any) -> Dict[str, int]:
    value = profile(mode)
    return {
        "min": int(value["planner_min_subtasks"]),
        "max": int(value["planner_max_subtasks"]),
    }


def describe(mode: Any) -> str:
    value = profile(mode)
    limits = planner_limits(value["mode"])
    return (
        f"mode={value['mode']}, subtasks={limits['min']}-{limits['max']}, "
        f"optimize={value['optimize']}, docs={value['docs']}, "
        f"refinement_iterations={value['refinement_iterations']}"
    )


if __name__ == "__main__":
    import sys

    try:
        print(describe(sys.argv[1] if len(sys.argv) > 1 else DEFAULT_MODE))
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(2)
