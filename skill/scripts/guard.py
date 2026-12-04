#!/usr/bin/env python3
"""Guardrails for the multi-agent pipeline.

Jobs:

* ``wave-start``  - record the expected child ids for a wave and take a hash
                    snapshot of the project tree before the wave starts.
* ``wave-check``  - wait until every expected child report exists and is valid,
                    then check the wave as a whole (including real file changes).
* ``wave``        - validate one child report. Returns proceed / retry /
                    escalate, plus revise for review/verify findings.
* ``accept``      - after aggregation, check the acceptance report. Returns
                    proceed / loop (route back to a phase) / escalate.
* ``finish``      - refuse to call a run complete unless every phase is done
                    (or explicitly skipped), every wave is complete, the last
                    verify passed and acceptance is done.

The orchestrator saves each child's final message to
``reports/<phase>/<child_id>.json`` and calls this script. Decisions are printed
as JSON so the orchestrator can branch on them.

Exit codes: 0 for every successful evaluation, 1 when ``finish`` refuses to
accept a run, 2 for a usage or parse error.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

import task_mode  # noqa: E402  (local helper next to this script)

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
APPROVAL_THRESHOLD = 8.0
TASK_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")

# Directories that are never part of the project tree for change detection.
IGNORED_DIRS = {
    ".git",
    ".opencode",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".tox",
    "node_modules",
    ".venv",
    "venv",
}


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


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


def _safe_name(value: str) -> str:
    """Keep ids usable as file names without allowing path traversal."""
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", str(value)).strip("._")
    if not safe:
        raise ValueError(f"invalid name {value!r}")
    return safe


def _task_dir(output_dir: str, task_id: str) -> Path:
    if not isinstance(task_id, str) or not TASK_ID_RE.fullmatch(task_id):
        raise ValueError(
            f"invalid task id {task_id!r}; expected letters, digits, '.', '_' or '-' "
            "(max 64 characters, must start with a letter or digit)"
        )
    return Path(output_dir) / task_id


def _manifest_path(task_dir: Path, phase: str, wave: str) -> Path:
    return task_dir / "waves" / phase / f"{_safe_name(wave)}.json"


def report_path(task_dir: Path, phase: str, child_id: str) -> Path:
    return task_dir / "reports" / phase / f"{_safe_name(child_id)}.json"


def _write_json(path: Path, data: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _read_json(path: Path) -> Optional[Dict[str, Any]]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return value if isinstance(value, dict) else None


def _is_ignored(relative: Path) -> bool:
    return any(part in IGNORED_DIRS for part in relative.parts)


def _task_mode(task_dir: Path) -> str:
    """Mode recorded on the checkpoint; ``auto`` when it was never resolved."""
    state = _read_json(task_dir / "state.json") or {}
    return task_mode.normalize_mode(state.get("mode"))


def _concrete_mode(task_dir: Path) -> str:
    """A concrete mode for a run; unresolved ``auto`` falls back to ``new``."""
    mode = _task_mode(task_dir)
    return task_mode.FALLBACK_MODE if mode == task_mode.DEFAULT_MODE else mode


def snapshot_tree(cwd: str = ".") -> Dict[str, str]:
    """Hash every project file so before/after comparisons need no git repo."""
    root = Path(cwd)
    snapshot: Dict[str, str] = {}
    if not root.exists():
        return snapshot
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        try:
            relative = path.relative_to(root)
        except ValueError:
            continue
        if _is_ignored(relative):
            continue
        try:
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
        except OSError:
            continue
        snapshot[relative.as_posix()] = digest
    return snapshot


def changed_files(cwd: str = ".", baseline: Optional[Dict[str, str]] = None) -> List[str]:
    """Files added, modified or removed relative to a previous snapshot."""
    current = snapshot_tree(cwd)
    before = baseline or {}
    changed = [name for name, digest in current.items() if before.get(name) != digest]
    removed = [name for name in before if name not in current]
    return sorted(set(changed) | set(removed))


def _is_empty(value: Any) -> bool:
    return isinstance(value, (list, dict, str, tuple)) and len(value) == 0


def _verify_command_problems(report: Dict[str, Any]) -> List[str]:
    """Every verify command must carry its own integer exit status.

    A bare string such as ``"pytest -q"`` is not accepted: without an exit code
    a failing command could be reported as a passing verification.
    """
    commands = report.get("commands")
    if commands is None:
        return []
    if not isinstance(commands, list):
        return ["`commands` must be a list of command objects"]

    problems: List[str] = []
    for index, command in enumerate(commands, 1):
        if not isinstance(command, dict):
            problems.append(
                f"command {index} must be an object with `cmd` and an integer `exit`"
            )
            continue
        name = command.get("cmd", command.get("command"))
        if not isinstance(name, str) or not name.strip():
            problems.append(f"command {index} is missing a non-empty `cmd`")
        exit_code = command.get("exit", command.get("exit_code"))
        if isinstance(exit_code, bool) or not isinstance(exit_code, int):
            problems.append(f"command {index} is missing an integer `exit`")
    return problems


def _structural_problems(phase: str, report: Dict[str, Any]) -> List[str]:
    """Problems with the shape of a report (missing fields, wrong types)."""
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
        problems.extend(_verify_command_problems(report))
    elif phase == "acceptance":
        if not isinstance(report.get("done"), bool):
            problems.append("`done` must be a boolean")
        else:
            missing = report.get("missing")
            if report["done"] is False:
                if report.get("route") not in PHASES or report.get("route") == "acceptance":
                    problems.append(
                        "`route` must name a phase other than acceptance when `done` is false"
                    )
                if not isinstance(missing, list) or not missing:
                    problems.append("`missing` must be a non-empty list when `done` is false")
            elif isinstance(missing, list) and missing:
                problems.append("`missing` must be empty when `done` is true")
    return problems


def _command_exit_failures(report: Dict[str, Any]) -> List[str]:
    """Commands that reported a non-zero exit code."""
    failures: List[str] = []
    commands = report.get("commands")
    if not isinstance(commands, list):
        return failures
    for index, command in enumerate(commands, 1):
        if not isinstance(command, dict):
            continue
        exit_code = command.get("exit", command.get("exit_code"))
        if isinstance(exit_code, (int, float)) and exit_code != 0:
            name = command.get("cmd") or command.get("command") or "?"
            failures.append(f"command {index} ({name}) exited with {exit_code}")
    return failures


def _quality_problems(phase: str, report: Dict[str, Any]) -> List[str]:
    """Problems with what a validly-shaped report says."""
    problems: List[str] = []
    if phase == "review":
        score = report.get("overall_score")
        if isinstance(score, (int, float)) and score < APPROVAL_THRESHOLD:
            problems.append(
                f"`overall_score` {score} is below the {APPROVAL_THRESHOLD} threshold"
            )
        issues = report.get("issues")
        if isinstance(issues, list):
            high = [
                issue
                for issue in issues
                if isinstance(issue, dict)
                and str(issue.get("severity", "")).strip().lower() == "high"
            ]
            if high:
                problems.append(f"review has {len(high)} high severity issue(s)")
        if report.get("approved") is False:
            problems.append("review is not approved")
    elif phase == "verify":
        problems.extend(_command_exit_failures(report))
    return problems


def validate_contract(phase: str, report: Dict[str, Any]) -> List[str]:
    return _structural_problems(phase, report) + _quality_problems(phase, report)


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
    baseline: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    report = extract_json(report_text)
    problems: List[str] = []
    structural: List[str] = []
    if report is None:
        problems.append("no JSON report found")
        report = {}
    else:
        structural.extend(_structural_problems(phase, report))
        problems.extend(structural)
        problems.extend(_quality_problems(phase, report))

    changes: List[str] = []
    requires = CONTRACTS.get(phase, {}).get("require_changes", False)
    if require_changes is not None:
        requires = require_changes
    if requires and report and not problems:
        no_op = report.get("no_op_reason")
        if not (isinstance(no_op, str) and no_op.strip()):
            if baseline is None:
                problems.append("no baseline snapshot for the change check")
            else:
                changes = changed_files(cwd, baseline)
                if not changes:
                    problems.append("no files changed since the wave snapshot")

    failures = report.get("failures") if isinstance(report.get("failures"), list) else []
    issues = report.get("issues") if isinstance(report.get("issues"), list) else []

    if phase == "review" and report and not structural:
        if _quality_problems(phase, report) or report.get("approved") is not True:
            if not problems:
                problems.append("review is not approved")
            decision = "revise"
        else:
            decision = "proceed"
    elif phase == "verify" and report and not structural:
        if report.get("status") == "fail" or _command_exit_failures(report):
            if report.get("status") == "fail" and not problems:
                problems.append("verification status is fail")
            decision = "revise"
        else:
            decision = "proceed"
    else:
        decision = _decide(problems, attempt, max_retries)

    return {
        "decision": decision,
        "phase": phase,
        "problems": problems,
        "attempt": attempt,
        "max_retries": max_retries,
        "changed_files": changes,
        "failures": failures,
        "issues": issues,
    }


def _normalise_declared_path(value: Any) -> Optional[str]:
    if not isinstance(value, str):
        return None
    text = value.strip().replace("\\", "/")
    if not text:
        return None
    path = Path(text)
    if path.is_absolute() or ".." in path.parts:
        return None
    relative = path.as_posix()
    while relative.startswith("./"):
        relative = relative[2:]
    if not relative or relative == ".":
        return None
    return relative


def _declared_file_problems(
    child: str, report: Dict[str, Any], changes: List[str]
) -> List[str]:
    """Problems with the files a child claims it created or changed."""
    declared = report.get("files")
    if not isinstance(declared, list):
        return []
    changed = set(changes)
    problems: List[str] = []
    for item in declared:
        relative = _normalise_declared_path(item)
        if relative is None:
            problems.append(f"{child}: invalid file path {item!r}")
        elif relative not in changed:
            problems.append(f"{child}: declared file `{relative}` was not created or changed")
    return problems


def _wave_manifests_for_phase(
    task_dir: Path, phase: str
) -> List[Tuple[Dict[str, Any], Path]]:
    """Every saved wave manifest for a phase, oldest first."""
    phase_dir = task_dir / "waves" / phase
    found: List[Tuple[Dict[str, Any], Path]] = []
    if not phase_dir.is_dir():
        return found
    for path in sorted(phase_dir.glob("*.json")):
        manifest = _read_json(path)
        if manifest is not None:
            found.append((manifest, path))
    found.sort(key=lambda item: (str(item[0].get("started_at") or ""), str(item[1])))
    return found


def _require_previous_wave_complete(
    task_dir: Path, phase: str, current_wave: str
) -> None:
    """Refuse to start a new wave until the previous wave's reports are read.

    A wave counts as read when every expected child report exists, is valid
    and the wave as a whole evaluates to ``proceed``. This stops code from
    slipping into a new wave before the previous wave was reviewed.
    """
    previous = [
        manifest
        for manifest, _ in _wave_manifests_for_phase(task_dir, phase)
        if str(manifest.get("wave")) != current_wave
    ]
    if not previous:
        return  # first wave of this phase: nothing to read yet
    last = previous[-1]
    result = evaluate_wave_manifest(last, task_dir, check_quality=True)
    if result["decision"] == "proceed":
        return
    reason = ", ".join(result.get("problems") or []) or "incomplete"
    raise ValueError(
        "cannot start wave %s for %s: previous wave %s has not been read yet (%s)"
        % (current_wave, phase, last.get("wave"), reason)
    )


def start_wave(
    task_id: str,
    phase: str,
    wave: str,
    children: List[str],
    cwd: str = ".",
    output_dir: str = OUTPUT_DIR,
) -> Dict[str, Any]:
    """Record expected children and the pre-wave project snapshot."""
    if phase not in PHASES:
        raise ValueError(f"unknown phase {phase!r}")
    if not children:
        raise ValueError("a wave needs at least one --child")
    unique: List[str] = []
    for child in children:
        if child not in unique:
            unique.append(child)

    root = Path(cwd).resolve()
    task_dir = _task_dir(output_dir, task_id)
    _require_previous_wave_complete(task_dir, phase, wave)
    report_mtimes: Dict[str, Optional[int]] = {}
    for child in unique:
        path = report_path(task_dir, phase, child)
        try:
            report_mtimes[child] = path.stat().st_mtime_ns
        except OSError:
            report_mtimes[child] = None
    manifest: Dict[str, Any] = {
        "task_id": task_id,
        "phase": phase,
        "wave": wave,
        "mode": _concrete_mode(_task_dir(output_dir, task_id)),
        "children": unique,
        "started_at": _now(),
        "cwd": str(root),
        "snapshot": snapshot_tree(str(root)),
        "report_mtimes": report_mtimes,
    }
    _write_json(_manifest_path(task_dir, phase, wave), manifest)
    return manifest


def load_manifest(
    task_id: str,
    phase: str,
    wave: str,
    output_dir: str = OUTPUT_DIR,
) -> Dict[str, Any]:
    path = _manifest_path(_task_dir(output_dir, task_id), phase, wave)
    manifest = _read_json(path)
    if manifest is None:
        raise FileNotFoundError(f"no wave manifest at {path}")
    return manifest


def _child_report(
    task_dir: Path, phase: str, child_id: str
) -> Tuple[Optional[Dict[str, Any]], List[str]]:
    path = report_path(task_dir, phase, child_id)
    if not path.is_file():
        return None, ["report file is missing"]
    text = path.read_text(encoding="utf-8")
    report = extract_json(text)
    if report is None:
        return None, ["no JSON report found"]
    problems: List[str] = []
    problems.extend(_structural_problems(phase, report))
    return report, problems


def evaluate_wave_manifest(
    manifest: Dict[str, Any],
    task_dir: Path,
    cwd: Optional[str] = None,
    check_quality: bool = True,
) -> Dict[str, Any]:
    """Check all expected child reports and the wave's real file changes."""
    phase = str(manifest.get("phase"))
    wave = manifest.get("wave")
    children = manifest.get("children") or []
    missing: List[str] = []
    invalid: Dict[str, List[str]] = {}
    reports: Dict[str, Dict[str, Any]] = {}

    previous_mtimes = manifest.get("report_mtimes")
    if not isinstance(previous_mtimes, dict):
        previous_mtimes = {}

    for child in children:
        child = str(child)
        previous = previous_mtimes.get(child)
        path = report_path(task_dir, phase, child)
        if previous is not None and path.is_file() and path.stat().st_mtime_ns == previous:
            invalid[child] = ["report is from a previous wave"]
            missing.append(child)
            continue
        report, problems = _child_report(task_dir, phase, child)
        if problems:
            invalid[child] = problems
            missing.append(child)
        elif report is not None:
            reports[child] = report

    if missing:
        details = [f"{child}: {', '.join(invalid.get(child, ['missing report']))}" for child in missing]
        return {
            "decision": "wait",
            "phase": phase,
            "wave": wave,
            "missing": missing,
            "invalid": invalid,
            "problems": details,
            "changed_files": [],
        }

    if check_quality:
        revise: List[str] = []
        problems: List[str] = []
        failures: List[Any] = []
        for child, report in reports.items():
            quality = _quality_problems(phase, report)
            if phase == "review" and (quality or report.get("approved") is not True):
                if not quality:
                    quality = ["review is not approved"]
                revise.append(child)
                problems.extend(f"{child}: {item}" for item in quality)
                issues = report.get("issues")
                if isinstance(issues, list):
                    problems.extend(
                        f"{child}: issue: {issue}" for issue in issues if isinstance(issue, str)
                    )
            elif phase == "verify":
                command_failures = _command_exit_failures(report)
                if report.get("status") == "fail" or command_failures:
                    revise.append(child)
                    if report.get("status") == "fail":
                        problems.append(f"{child}: verification status is fail")
                    problems.extend(f"{child}: {item}" for item in command_failures)
                    if isinstance(report.get("failures"), list):
                        failures.extend(report["failures"])
        if revise:
            return {
                "decision": "revise",
                "phase": phase,
                "wave": wave,
                "missing": [],
                "invalid": {},
                "revise": revise,
                "problems": problems,
                "failures": failures,
                "changed_files": [],
            }

    changes: List[str] = []
    requires = CONTRACTS.get(phase, {}).get("require_changes", False)
    if requires:
        wave_cwd = cwd or manifest.get("cwd") or "."
        baseline = manifest.get("snapshot")
        if not isinstance(baseline, dict):
            baseline = {}
        changes = changed_files(str(wave_cwd), baseline)
        no_op = False
        if phase == "optimize":
            no_op = all(
                isinstance(report.get("no_op_reason"), str)
                and bool(report["no_op_reason"].strip())
                for report in reports.values()
            )
        declared_problems: List[str] = []
        for child, report in reports.items():
            if phase == "optimize" and (
                isinstance(report.get("no_op_reason"), str)
                and report["no_op_reason"].strip()
            ):
                continue
            declared_problems.extend(_declared_file_problems(child, report, changes))
        if declared_problems:
            return {
                "decision": "retry",
                "phase": phase,
                "wave": wave,
                "missing": [],
                "invalid": {},
                "problems": declared_problems,
                "changed_files": changes,
            }
        if not changes and not no_op:
            return {
                "decision": "retry",
                "phase": phase,
                "wave": wave,
                "missing": [],
                "invalid": {},
                "problems": ["no files changed since the wave snapshot"],
                "changed_files": [],
            }

    return {
        "decision": "proceed",
        "phase": phase,
        "wave": wave,
        "missing": [],
        "invalid": {},
        "problems": [],
        "changed_files": changes,
    }


def _load_manifests(task_dir: Path) -> List[Tuple[Dict[str, Any], Path]]:
    root = task_dir / "waves"
    manifests: List[Tuple[Dict[str, Any], Path]] = []
    if not root.exists():
        return manifests
    for path in sorted(root.rglob("*.json")):
        manifest = _read_json(path)
        if manifest is not None and manifest.get("phase") in PHASES:
            manifests.append((manifest, path))
    return manifests


def evaluate_finish(task_id: str, output_dir: str = OUTPUT_DIR) -> Dict[str, Any]:
    """Return ok only when the whole run really is finished."""
    task_dir = _task_dir(output_dir, task_id)
    problems: List[str] = []
    mode = _concrete_mode(task_dir)
    profile = task_mode.profile(mode)

    state = _read_json(task_dir / "state.json")
    if state is None:
        problems.append(f"no checkpoint at {task_dir / 'state.json'}")
        phases: Dict[str, Any] = {}
    else:
        raw_phases = state.get("phases")
        phases = raw_phases if isinstance(raw_phases, dict) else {}

    skipped: set = set()
    for phase in PHASES:
        entry = phases.get(phase)
        status = entry.get("status") if isinstance(entry, dict) else None
        if status == "done":
            continue
        if status == "skipped":
            skipped.add(phase)
            if phase == "optimize" and profile["optimize"] != "skip":
                problems.append(
                    "phase optimize is skipped; only a bugfix run may skip it"
                )
            continue
        problems.append(f"phase {phase} is {status or 'missing'}, expected done or skipped")

    manifests = _load_manifests(task_dir)
    if not manifests:
        problems.append("no wave manifests found")
    by_phase: Dict[str, List[Tuple[Dict[str, Any], Path]]] = {}
    for manifest, path in manifests:
        by_phase.setdefault(str(manifest.get("phase")), []).append((manifest, path))

    for phase in PHASES:
        if phase not in by_phase and phase not in skipped:
            problems.append(f"no wave manifest for phase {phase}")

    for manifest, path in manifests:
        result = evaluate_wave_manifest(manifest, task_dir, check_quality=False)
        if result["decision"] != "proceed":
            reason = ", ".join(result.get("problems") or [])
            problems.append(
                f"wave {manifest.get('phase')}/{manifest.get('wave')} is not complete: {reason}"
            )

    verify_waves = by_phase.get("verify") or []
    if verify_waves and "verify" not in skipped:
        last_manifest, last_path = max(
            verify_waves,
            key=lambda item: (str(item[0].get("started_at") or ""), str(item[1])),
        )
        for child in last_manifest.get("children") or []:
            report, report_problems = _child_report(task_dir, "verify", str(child))
            if report_problems:
                problems.append(
                    f"last verify report {child} is invalid: {', '.join(report_problems)}"
                )
                continue
            assert report is not None
            if report.get("status") != "pass":
                problems.append(
                    f"last verify report {child} has status {report.get('status')!r}, expected 'pass'"
                )
            command_failures = _command_exit_failures(report)
            if command_failures:
                problems.extend(f"last verify {child}: {item}" for item in command_failures)

    acceptance_waves = by_phase.get("acceptance") or []
    if acceptance_waves and "acceptance" not in skipped:
        last_manifest, last_path = max(
            acceptance_waves,
            key=lambda item: (str(item[0].get("started_at") or ""), str(item[1])),
        )
        for child in last_manifest.get("children") or []:
            report, report_problems = _child_report(task_dir, "acceptance", str(child))
            if report_problems:
                problems.append(
                    f"last acceptance report {child} is invalid: {', '.join(report_problems)}"
                )
                continue
            assert report is not None
            if report.get("done") is not True:
                problems.append(f"last acceptance report {child} is not done")

    return {
        "ok": not problems,
        "status": "OK" if not problems else "NOT OK",
        "task_id": task_id,
        "problems": problems,
        "waves": len(manifests),
    }


def evaluate_acceptance(
    report_text: str,
    round_number: int = 1,
    max_rounds: int = 2,
    mode: str = "new",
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

    route = report.get("route")
    if not done and route == "optimize" and task_mode.optimize_policy(mode) == "skip":
        # The mode skips optimization, so send the fix back to implementation.
        route = "implement"

    missing = report.get("missing") or problems
    return {
        "decision": decision,
        "done": done,
        "route": route,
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


def _baseline_for(args: argparse.Namespace) -> Optional[Dict[str, str]]:
    if getattr(args, "snapshot_file", None):
        data = _read_json(Path(args.snapshot_file))
        if data is None:
            raise ValueError(f"cannot read snapshot file {args.snapshot_file}")
        return data
    if getattr(args, "task_id", None):
        manifest = load_manifest(
            args.task_id,
            args.phase,
            getattr(args, "wave", "default"),
            args.output_dir,
        )
        snapshot = manifest.get("snapshot")
        return snapshot if isinstance(snapshot, dict) else None
    return None


def _cmd_wave(args: argparse.Namespace) -> int:
    payload = evaluate_wave(
        args.phase,
        _read_report(args),
        attempt=args.attempt,
        max_retries=args.max_retries,
        require_changes=args.require_changes,
        cwd=args.cwd,
        baseline=_baseline_for(args),
    )
    print(json.dumps(payload, indent=2))
    return 0


def _cmd_wave_start(args: argparse.Namespace) -> int:
    manifest = start_wave(
        args.task_id,
        args.phase,
        args.wave,
        args.child,
        cwd=args.cwd,
        output_dir=args.output_dir,
    )
    summary = {
        "task_id": manifest["task_id"],
        "phase": manifest["phase"],
        "wave": manifest["wave"],
        "mode": manifest["mode"],
        "children": manifest["children"],
        "snapshot_files": len(manifest["snapshot"]),
        "manifest": str(_manifest_path(_task_dir(args.output_dir, args.task_id), args.phase, args.wave)),
    }
    print(json.dumps(summary, indent=2))
    return 0


def _cmd_wave_check(args: argparse.Namespace) -> int:
    manifest = load_manifest(args.task_id, args.phase, args.wave, args.output_dir)
    payload = evaluate_wave_manifest(
        manifest,
        _task_dir(args.output_dir, args.task_id),
        cwd=args.cwd,
    )
    print(json.dumps(payload, indent=2))
    return 0


def _cmd_finish(args: argparse.Namespace) -> int:
    payload = evaluate_finish(args.task_id, args.output_dir)
    print(json.dumps(payload, indent=2))
    print("OK" if payload["ok"] else "NOT OK")
    return 0 if payload["ok"] else 1


def _cmd_accept(args: argparse.Namespace) -> int:
    mode = args.mode
    if mode is None and args.task_id:
        mode = _concrete_mode(_task_dir(args.output_dir, args.task_id))
    if mode is None:
        mode = task_mode.FALLBACK_MODE
    payload = evaluate_acceptance(
        _read_report(args),
        round_number=args.round,
        max_rounds=args.max_rounds,
        mode=mode,
    )
    print(json.dumps(payload, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Guardrails for the multi-agent pipeline")
    sub = parser.add_subparsers(dest="command", required=True)

    wave_start = sub.add_parser("wave-start", help="record a wave's expected children and snapshot")
    wave_start.add_argument("--task-id", required=True)
    wave_start.add_argument("--phase", required=True, choices=PHASES)
    wave_start.add_argument("--wave", default="default")
    wave_start.add_argument("--child", action="append", required=True, help="expected child id (repeatable)")
    wave_start.add_argument("--cwd", default=".")
    wave_start.add_argument("--output-dir", default=OUTPUT_DIR)
    wave_start.set_defaults(func=_cmd_wave_start)

    wave_check = sub.add_parser("wave-check", help="wait for all expected reports, then check the wave")
    wave_check.add_argument("--task-id", required=True)
    wave_check.add_argument("--phase", required=True, choices=PHASES)
    wave_check.add_argument("--wave", default="default")
    wave_check.add_argument("--cwd", default=None)
    wave_check.add_argument("--output-dir", default=OUTPUT_DIR)
    wave_check.set_defaults(func=_cmd_wave_check)

    wave = sub.add_parser("wave", help="validate the report of one phase")
    wave.add_argument("--phase", required=True, choices=PHASES)
    wave.add_argument("--report-file", default=None)
    wave.add_argument("--report", default=None)
    wave.add_argument("--attempt", type=int, default=1)
    wave.add_argument("--max-retries", type=int, default=2)
    wave.add_argument("--require-changes", dest="require_changes", action="store_true", default=None)
    wave.add_argument("--no-require-changes", dest="require_changes", action="store_false")
    wave.add_argument("--cwd", default=".")
    wave.add_argument("--snapshot-file", default=None)
    wave.add_argument("--task-id", default=None)
    wave.add_argument("--wave", default="default")
    wave.add_argument("--output-dir", default=OUTPUT_DIR)
    wave.set_defaults(func=_cmd_wave)

    accept = sub.add_parser("accept", help="validate the acceptance report")
    accept.add_argument("--report-file", default=None)
    accept.add_argument("--report", default=None)
    accept.add_argument("--round", type=int, default=1)
    accept.add_argument("--max-rounds", type=int, default=2)
    accept.add_argument(
        "--mode",
        default=None,
        choices=list(task_mode.MODES),
        help="task mode; defaults to the mode on the checkpoint given by --task-id",
    )
    accept.add_argument("--task-id", default=None)
    accept.add_argument("--output-dir", default=OUTPUT_DIR)
    accept.set_defaults(func=_cmd_accept)

    finish = sub.add_parser("finish", help="refuse to finish unless the whole run is complete")
    finish.add_argument("--task-id", required=True)
    finish.add_argument("--output-dir", default=OUTPUT_DIR)
    finish.set_defaults(func=_cmd_finish)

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
