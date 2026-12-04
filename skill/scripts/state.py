#!/usr/bin/env python3
"""Checkpoint state for the multi-agent code-generation pipeline.

The orchestrator writes one JSON checkpoint per task so an interrupted run can
resume from the last completed phase instead of starting over.

State lives at::

    <output_dir>/<task_id>/state.json

Debian-style usage::

    python state.py init       --task-id abc12345 --request "..." --mode bugfix
    python state.py set-mode   --task-id abc12345 --mode feature
    python state.py checkpoint --task-id abc12345 --phase plan --status done
    python state.py checkpoint --task-id abc12345 --phase verify --status failed --note "pytest: 2 failed"
    python state.py show       --task-id abc12345
    python state.py next       --task-id abc12345
    python state.py list

The module is deliberately dependency-free so it runs under any Python 3.8+.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

import task_mode  # noqa: E402  (local helper next to this script)

PHASES: List[str] = [
    "plan",
    "research",
    "implement",
    "review",
    "optimize",
    "verify",
    "aggregate",
    "acceptance",
]

STATUSES = {"pending", "running", "done", "failed", "skipped"}
FINISHED = {"done", "skipped"}
DEFAULT_DIR = ".opencode/multi_agent_output"
TASK_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _task_dir(output_dir: str, task_id: str) -> Path:
    if not isinstance(task_id, str) or not TASK_ID_RE.fullmatch(task_id):
        raise ValueError(
            f"invalid task id {task_id!r}; expected letters, digits, '.', '_' or '-' "
            "(max 64 characters, must start with a letter or digit)"
        )
    return Path(output_dir) / task_id


def state_path(output_dir: str, task_id: str) -> Path:
    return _task_dir(output_dir, task_id) / "state.json"


def _write_atomic(path: Path, data: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".state-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2)
            handle.write("\n")
        os.replace(tmp, path)
    except Exception:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def load(output_dir: str, task_id: str) -> Dict[str, Any]:
    path = state_path(output_dir, task_id)
    if not path.exists():
        raise FileNotFoundError(f"no checkpoint for task {task_id!r} at {path}")
    with path.open("r", encoding="utf-8") as handle:
        state = json.load(handle)
    state = _normalise_state(state, task_id)
    state["next_phase"] = compute_next(state)
    return state


def _normalise_state(state: Any, task_id: Optional[str] = None) -> Dict[str, Any]:
    """Fill in phases and fields a checkpoint from an older version may lack.

    Raises ``ValueError`` when the file is not usable at all (for example a
    JSON array or a ``phases`` value that is not an object).
    """
    if not isinstance(state, dict):
        raise ValueError("checkpoint must be a JSON object")
    phases = state.get("phases")
    if phases is None:
        phases = {}
    elif not isinstance(phases, dict):
        raise ValueError("checkpoint `phases` must be an object")

    for phase in PHASES:
        entry = phases.get(phase)
        if entry is None:
            entry = {}
        elif not isinstance(entry, dict):
            raise ValueError(f"checkpoint phase {phase!r} must be an object")
        else:
            entry = dict(entry)
        entry.setdefault("status", "pending")
        entry.setdefault("attempts", 0)
        entry.setdefault("started_at", None)
        entry.setdefault("completed_at", None)
        entry.setdefault("note", None)
        entry.setdefault("artifacts", [])
        phases[phase] = entry

    state["phases"] = phases
    if task_id is not None:
        state.setdefault("task_id", task_id)
    state.setdefault("next_phase", None)
    state.setdefault("mode", task_mode.DEFAULT_MODE)
    return state


def compute_next(state: Dict[str, Any]) -> Optional[str]:
    phases = state.get("phases") if isinstance(state, dict) else None
    if not isinstance(phases, dict):
        phases = {}
    for phase in PHASES:
        entry = phases.get(phase)
        status = entry.get("status") if isinstance(entry, dict) else None
        if status not in FINISHED:
            return phase
    return None


def init_state(
    task_id: str,
    request: str,
    output_dir: str = DEFAULT_DIR,
    force: bool = False,
    mode: str = task_mode.DEFAULT_MODE,
) -> Dict[str, Any]:
    path = state_path(output_dir, task_id)
    if path.exists() and not force:
        return load(output_dir, task_id)

    now = _now()
    state: Dict[str, Any] = {
        "task_id": task_id,
        "request": request,
        "mode": task_mode.normalize_mode(mode),
        "created_at": now,
        "updated_at": now,
        "next_phase": PHASES[0],
        "phases": {
            phase: {
                "status": "pending",
                "attempts": 0,
                "started_at": None,
                "completed_at": None,
                "note": None,
                "artifacts": [],
            }
            for phase in PHASES
        },
    }
    _write_atomic(path, state)
    return state


def set_mode(task_id: str, mode: str, output_dir: str = DEFAULT_DIR) -> Dict[str, Any]:
    """Record the concrete task mode, for example after resolving ``auto``."""
    state = load(output_dir, task_id)
    state["mode"] = task_mode.normalize_mode(mode)
    state["updated_at"] = _now()
    _write_atomic(state_path(output_dir, task_id), state)
    return state


def checkpoint(
    task_id: str,
    phase: str,
    status: str,
    note: Optional[str] = None,
    artifacts: Optional[List[str]] = None,
    output_dir: str = DEFAULT_DIR,
) -> Dict[str, Any]:
    if phase not in PHASES:
        raise ValueError(f"unknown phase {phase!r}; expected one of {', '.join(PHASES)}")
    if status not in STATUSES:
        raise ValueError(f"unknown status {status!r}; expected one of {', '.join(sorted(STATUSES))}")

    state = load(output_dir, task_id)
    entry = state["phases"][phase]
    now = _now()

    if status == "running" and entry["status"] == "pending":
        entry["started_at"] = now
    if status in {"done", "failed", "skipped"}:
        entry["completed_at"] = now
    if status == "failed":
        entry["attempts"] += 1

    entry["status"] = status
    if note is not None:
        entry["note"] = note
    if artifacts:
        for artifact in artifacts:
            if artifact not in entry["artifacts"]:
                entry["artifacts"].append(artifact)

    state["updated_at"] = now
    state["next_phase"] = compute_next(state)
    _write_atomic(state_path(output_dir, task_id), state)
    return state


def list_tasks(
    output_dir: str = DEFAULT_DIR, warnings: Optional[List[str]] = None
) -> List[Dict[str, Any]]:
    root = Path(output_dir)
    if not root.exists():
        return []
    tasks: List[Dict[str, Any]] = []
    for child in sorted(root.iterdir()):
        path = child / "state.json"
        if not path.is_file():
            continue
        try:
            with path.open("r", encoding="utf-8") as handle:
                state = json.load(handle)
        except (OSError, json.JSONDecodeError):
            if warnings is not None:
                warnings.append(f"{child.name}: cannot read state.json")
            continue
        try:
            state = _normalise_state(state, child.name)
        except ValueError as exc:
            if warnings is not None:
                warnings.append(f"{child.name}: {exc}")
            continue
        tasks.append(
            {
                "task_id": state.get("task_id", child.name),
                "mode": state.get("mode", task_mode.DEFAULT_MODE),
                "next_phase": compute_next(state),
                "updated_at": state.get("updated_at"),
            }
        )
    return tasks


def _cmd_init(args: argparse.Namespace) -> int:
    state = init_state(args.task_id, args.request, args.dir, args.force, mode=args.mode)
    print(json.dumps(state, indent=2))
    return 0


def _cmd_set_mode(args: argparse.Namespace) -> int:
    state = set_mode(args.task_id, args.mode, args.dir)
    print(json.dumps({"task_id": state["task_id"], "mode": state["mode"]}, indent=2))
    return 0


def _cmd_checkpoint(args: argparse.Namespace) -> int:
    state = checkpoint(
        args.task_id,
        args.phase,
        args.status,
        note=args.note,
        artifacts=args.artifact,
        output_dir=args.dir,
    )
    print(json.dumps({"task_id": state["task_id"], "next_phase": state["next_phase"]}, indent=2))
    return 0


def _cmd_show(args: argparse.Namespace) -> int:
    state = load(args.dir, args.task_id)
    if args.json:
        print(json.dumps(state, indent=2))
        return 0
    print(f"task    : {state['task_id']}")
    print(f"request : {state.get('request', '')}")
    print(f"mode    : {state.get('mode', task_mode.DEFAULT_MODE)}")
    print(f"next    : {compute_next(state)}")
    print(f"updated : {state.get('updated_at')}")
    print("-" * 60)
    for phase in PHASES:
        entry = state["phases"][phase]
        note = f"  ({entry['note']})" if entry.get("note") else ""
        print(f"  {phase:10} {entry['status']:9} attempts={entry['attempts']}{note}")
    return 0


def _cmd_next(args: argparse.Namespace) -> int:
    print(compute_next(load(args.dir, args.task_id)) or "done")
    return 0


def _cmd_list(args: argparse.Namespace) -> int:
    warnings: List[str] = []
    tasks = list_tasks(args.dir, warnings)
    for warning in warnings:
        print(f"warning: skipped {warning}", file=sys.stderr)
    if not tasks:
        print("no checkpoints found")
        return 0
    for task in tasks:
        print(
            f"{task['task_id']:20} mode={task['mode']:8} "
            f"next={task['next_phase'] or 'done':10} updated={task['updated_at']}"
        )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Checkpoint state for the multi-agent pipeline")
    parser.add_argument("--dir", default=DEFAULT_DIR, help=f"output directory (default: {DEFAULT_DIR})")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="create a checkpoint for a task")
    p_init.add_argument("--task-id", required=True)
    p_init.add_argument("--request", required=True)
    p_init.add_argument(
        "--mode",
        default=task_mode.DEFAULT_MODE,
        choices=list(task_mode.MODES),
        help="task mode (auto, new, feature, bugfix)",
    )
    p_init.add_argument("--force", action="store_true")
    p_init.set_defaults(func=_cmd_init)

    p_mode = sub.add_parser("set-mode", help="set a task's mode after resolving auto")
    p_mode.add_argument("--task-id", required=True)
    p_mode.add_argument("--mode", required=True, choices=list(task_mode.CONCRETE_MODES))
    p_mode.set_defaults(func=_cmd_set_mode)

    p_cp = sub.add_parser("checkpoint", help="update a phase in a task")
    p_cp.add_argument("--task-id", required=True)
    p_cp.add_argument("--phase", required=True, choices=PHASES)
    p_cp.add_argument("--status", required=True, choices=sorted(STATUSES))
    p_cp.add_argument("--note", default=None)
    p_cp.add_argument("--artifact", action="append", default=None, help="path produced by the phase (repeatable)")
    p_cp.set_defaults(func=_cmd_checkpoint)

    p_show = sub.add_parser("show", help="print a task checkpoint")
    p_show.add_argument("--task-id", required=True)
    p_show.add_argument("--json", action="store_true")
    p_show.set_defaults(func=_cmd_show)

    p_next = sub.add_parser("next", help="print the next phase")
    p_next.add_argument("--task-id", required=True)
    p_next.set_defaults(func=_cmd_next)

    p_list = sub.add_parser("list", help="list tasks with checkpoints")
    p_list.set_defaults(func=_cmd_list)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (FileNotFoundError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
