#!/usr/bin/env python3
"""Guardrails for the multi-agent pipeline.

Two jobs:

* ``wave``   - after a phase, check that the agent actually did its job:
               a valid JSON contract, non-empty output, and (for code phases)
               real file changes. Returns proceed / retry / escalate.
* ``accept`` - after aggregation, check the acceptance report. Returns
               proceed / loop (route back to a phase) / escalate.

The orchestrator saves each child's final message to a file and calls this
script. Decisions are printed as JSON so the orchestrator can branch on them.

Exit codes: 0 for every successful evaluation, 2 for a usage or parse error.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

PHASES = ["plan", "research", "implement", "review", "optimize", "verify", "aggregate", "acceptance"]

# What a complete report must contain for each phase.
CONTRACTS: Dict[str, Dict[str, Any]] = {
    "plan": {"required": ["subtasks"], "nonempty": ["subtasks"]},
    "research": {"required": ["findings"], "nonempty": ["findings"]},
    "implement": {"required": ["files"], "nonempty": ["files"], "require_changes": True},
    "review": {"required": ["approved", "overall_score"]},
    "optimize": {
        "required": ["optimizations"],
        "nonempty": ["optimizations"],
        "require_changes": True,
    },
    "verify": {"required": ["status", "commands"], "nonempty": ["commands"]},
    "aggregate": {"required": ["project_structure"], "nonempty": ["project_structure"]},
    "acceptance": {"required": ["done"]},
}

OUTPUT_DIR = ".opencode/multi_agent_output"
MIN_REPORT_CHARS = 20


def extract_json(text: str) -> Optional[Dict[str, Any]]:
    """Pull a JSON object out of a report that may contain prose and fences."""
    if not text or not text.strip():
        return None

    stripped = text.strip()
    try:
        value = json.loads(stripped)
        if isinstance(value, dict):
            return value
    except json.JSONDecodeError:
        pass

    # Prefer the last fenced block: agents put the contract at the end.
    blocks = re.findall(r"```(?:json)?\s*(.*?)```", text, flags=re.DOTALL | re.IGNORECASE)
    for block in reversed(blocks):
        try:
            value = json.loads(block.strip())
            if isinstance(value, dict):
                return value
        except json.JSONDecodeError:
            continue

    # Fall back to the last balanced object in the text.
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        try:
            value = json.loads(text[start : end + 1])
            if isinstance(value, dict):
                return value
        except json.JSONDecodeError:
            pass
    return None


def changed_files(cwd: str = ".") -> List[str]:
    """Files changed in the working tree, ignoring pipeline bookkeeping."""
    try:
        result = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=cwd,
            capture_output=True,
            text=True,
        )
    except OSError:
        return []
    if result.returncode != 0:
        return []
    files: List[str] = []
    for line in result.stdout.splitlines():
        if not line.strip():
            continue
        path = line[3:].strip()
        normalized = path.replace("\\", "/")
        # Ignore pipeline bookkeeping (checkpoints, reports, guard output).
        if normalized == ".opencode" or normalized.startswith(".opencode/") or OUTPUT_DIR in normalized:
            continue
        files.append(path)
    return files


def _is_empty(value: Any) -> bool:
    return isinstance(value, (list, dict, str, tuple)) and len(value) == 0


def validate_contract(phase: str, report: Dict[str, Any]) -> List[str]:
    contract = CONTRACTS.get(phase)
    if contract is None:
        return [f"unknown phase `{phase}`"]

    problems: List[str] = []
    no_op = isinstance(report.get("no_op_reason"), str) and bool(report["no_op_reason"].strip())
    for key in contract.get("required", []):
        if key not in report:
            problems.append(f"missing `{key}`")
        elif report[key] is None:
            problems.append(f"`{key}` is null")
    for key in contract.get("nonempty", []):
        if key == "optimizations" and no_op:
            continue
        if _is_empty(report.get(key)):
            problems.append(f"`{key}` is empty")

    if phase == "review":
        if not isinstance(report.get("approved"), bool):
            problems.append("`approved` must be a boolean")
        if not isinstance(report.get("overall_score"), (int, float)):
            problems.append("`overall_score` must be a number")
    elif phase == "verify":
        if report.get("status") not in ("pass", "fail"):
            problems.append("`status` must be `pass` or `fail`")
    elif phase == "acceptance":
        if not isinstance(report.get("done"), bool):
            problems.append("`done` must be a boolean")
        elif report["done"] is False and report.get("route") not in PHASES:
            problems.append("`route` must name a phase when `done` is false")
    return problems


def _decide(problems: List[str], attempt: int, max_retries: int) -> str:
    if not problems:
        return "proceed"
    return "retry" if attempt <= max_retries else "escalate"


def evaluate_wave(
    phase: str,
    report_text: str,
    attempt: int = 1,
    max_retries: int = 2,
    require_changes: Optional[bool] = None,
    cwd: str = ".",
) -> Dict[str, Any]:
    report = extract_json(report_text)
    problems: List[str] = []
    if report is None:
        problems.append("no JSON report found")
        report = {}
    elif len(report_text.strip()) < MIN_REPORT_CHARS:
        problems.append("report is too short to be useful")

    if report:
        problems.extend(validate_contract(phase, report))

    changes: List[str] = []
    requires = CONTRACTS.get(phase, {}).get("require_changes", False)
    if require_changes is not None:
        requires = require_changes
    if requires and report and not problems:
        no_op = report.get("no_op_reason")
        if not (isinstance(no_op, str) and no_op.strip()):
            changes = changed_files(cwd)
            if not changes:
                problems.append("no files changed in the working tree")

    decision = _decide(problems, attempt, max_retries)
    return {
        "decision": decision,
        "phase": phase,
        "problems": problems,
        "attempt": attempt,
        "max_retries": max_retries,
        "changed_files": changes,
    }


def evaluate_acceptance(
    report_text: str,
    round_number: int = 1,
    max_rounds: int = 2,
) -> Dict[str, Any]:
    report = extract_json(report_text)
    if report is None:
        problems = ["no JSON report found"]
        decision = "retry" if round_number <= max_rounds else "escalate"
        return {
            "decision": decision,
            "done": False,
            "route": None,
            "missing": problems,
            "round": round_number,
            "max_rounds": max_rounds,
        }

    problems = validate_contract("acceptance", report)
    done = report.get("done") is True
    if problems:
        decision = "retry" if round_number <= max_rounds else "escalate"
    elif done:
        decision = "proceed"
    else:
        decision = "loop" if round_number <= max_rounds else "escalate"

    missing = report.get("missing") or problems
    return {
        "decision": decision,
        "done": done,
        "route": report.get("route"),
        "missing": missing,
        "round": round_number,
        "max_rounds": max_rounds,
    }


def _read_report(args: argparse.Namespace) -> str:
    if getattr(args, "report", None):
        return args.report
    if getattr(args, "report_file", None):
        return Path(args.report_file).read_text(encoding="utf-8")
    raise ValueError("provide --report-file or --report")


def _cmd_wave(args: argparse.Namespace) -> int:
    payload = evaluate_wave(
        args.phase,
        _read_report(args),
        attempt=args.attempt,
        max_retries=args.max_retries,
        require_changes=args.require_changes,
        cwd=args.cwd,
    )
    print(json.dumps(payload, indent=2))
    return 0


def _cmd_accept(args: argparse.Namespace) -> int:
    payload = evaluate_acceptance(
        _read_report(args),
        round_number=args.round,
        max_rounds=args.max_rounds,
    )
    print(json.dumps(payload, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Guardrails for the multi-agent pipeline")
    sub = parser.add_subparsers(dest="command", required=True)

    wave = sub.add_parser("wave", help="validate the report of one phase")
    wave.add_argument("--phase", required=True, choices=PHASES)
    wave.add_argument("--report-file", default=None)
    wave.add_argument("--report", default=None)
    wave.add_argument("--attempt", type=int, default=1)
    wave.add_argument("--max-retries", type=int, default=2)
    wave.add_argument("--require-changes", dest="require_changes", action="store_true", default=None)
    wave.add_argument("--no-require-changes", dest="require_changes", action="store_false")
    wave.add_argument("--cwd", default=".")
    wave.set_defaults(func=_cmd_wave)

    accept = sub.add_parser("accept", help="validate the acceptance report")
    accept.add_argument("--report-file", default=None)
    accept.add_argument("--report", default=None)
    accept.add_argument("--round", type=int, default=1)
    accept.add_argument("--max-rounds", type=int, default=2)
    accept.set_defaults(func=_cmd_accept)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
