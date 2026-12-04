# Audit

Audit of the multi-agent-codegen repository after the three Step 1 fixes.
Every item below was reproduced with a command or a short test; none of these
extra items were fixed in this change.

## High

### 1. `ship.py` can ship a failed / incomplete run

**File:** `skill/scripts/ship.py` (`main`, around line 123)

**What is wrong:** `ship.py` reads `state.json` only to render the PR body. It
never checks that verification passed, that acceptance is done, or that
`guard.py finish` is OK, so a run with `verify: failed` and
`acceptance: failed` still creates the branch/commit/push/PR plan.

**How confirmed:** a temporary state with `verify` and `acceptance` set to
`failed` still exits 0 under `--dry-run`:

```text
dry-run exit with failed verify+acceptance: 0
+ git checkout -B multi-agent/bad
+ git add -A
+ git commit -m x
+ git push -u origin multi-agent/bad
+ gh pr create --base main ...
```

**Severity:** high

**Proposed fix:** before building the plan, require the same conditions as
`guard.py finish` (all phases done, last verify `pass`, last acceptance done),
or call `guard.evaluate_finish` directly and abort with a non-zero exit. Add a
test with a failed verification state.

### 2. `ship.py` branches from the current HEAD and force-resets branches

**File:** `skill/scripts/ship.py` (`build_plan`, around line 66)

**What is wrong:** the first command is `git checkout -B <branch>` with no base
argument. If the user is on a feature branch, the delivery branch is created
from that branch instead of `--base main`. `-B` also resets an existing
`multi-agent/<id>` branch. `--base` is only used in `gh pr create`.

**How confirmed:** `build_plan(..., base="main")` returns
`['git', 'checkout', '-B', 'multi-agent/bad']` as the first command; `main`
appears only in the final `gh pr create` command.

**Severity:** high

**Proposed fix:** fetch/checkout the requested base first, then create the
branch from it, and refuse to overwrite an existing branch unless explicitly
forced. Add tests for the base branch and existing-branch cases.

### 3. Stale child reports satisfy a new wave

**File:** `skill/scripts/guard.py` (`start_wave` / `evaluate_wave_manifest`,
around lines 341 and 403)

**What is wrong:** reports live at `reports/<phase>/<child_id>.json`, so a new
wave that expects the same child id reuses the previous wave's report. The
manifest has a start time but the check never compares report freshness.

**How confirmed:** a verify wave `w1` wrote a passing report; a later verify
wave `w2` was started without writing a new report and still returned
`proceed`:

```text
first wave: proceed
second wave with no new report (same old file): proceed
```

**Severity:** high

**Proposed fix:** require the report file to be newer than the wave's
`started_at` (or store a per-wave report path / wave id inside the report), and
treat an old report as missing. Add a regression test for the second wave.

### 4. The wave file-change check is aggregate, not per child

**File:** `skill/scripts/guard.py` (`evaluate_wave_manifest`, around line 403)

**What is wrong:** `changed_files` compares the project before and after the
whole wave. If one child changes a file, every other child in the wave passes,
even if its own reported `files` were never created. The guard only knows the
wave changed something, not which child did it.

**How confirmed:** two implement children `a` and `b` both reported files, but
only `a.py` was actually created. The wave still returned `proceed` with
`changed_files=['a.py']`.

**Severity:** high

**Proposed fix:** take a snapshot per child (or record hashes of each child's
declared files) and require each child's own files to be created/changed.
Alternatively, use separate report/change checks per child before the wave
check. Add a test where one child claims a file but does not write it.

### 5. `task_id` is not validated and can escape the output directory

**File:** `skill/scripts/state.py` (`_task_dir` / `state_path`, around line 57);
the same pattern exists in `guard.py` and `ship.py`.

**What is wrong:** `Path(output_dir) / task_id` accepts separators and `..`.
A task id such as `../escaped` writes a checkpoint outside
`.opencode/multi_agent_output`.

**How confirmed:** `state.init_state("../escaped", ...)` created
`<temp>/escaped/state.json` outside the requested output directory:

```text
task id ../escaped wrote outside output dir: True
state path reported: ...\out\..\escaped\state.json
```

**Severity:** high

**Proposed fix:** validate task ids against a strict pattern (for example
`^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$`) and reject `.`/`..`/separators in
`state.py`, `guard.py` and `ship.py`. Add traversal tests.

## Medium

### 6. `ship.py --allow-empty` does not work

**File:** `skill/scripts/ship.py` (`build_plan`, around line 78)

**What is wrong:** `--allow-empty` skips the dirty-tree check, but the commit
command remains `git commit -m <title>`, which still fails on a clean tree. The
help text and README claim it commits even with a clean tree.

**How confirmed:** in a temporary git repo with a clean tree,
`ship.py --allow-empty --no-pr` exited 1 with
`git commit -m empty failed: nothing to commit`.

**Severity:** medium

**Proposed fix:** use `git commit --allow-empty -m <title>` when the flag is
set, or remove the flag and the misleading documentation.

### 7. `state.py list/show` crashes on an incomplete or old checkpoint

**File:** `skill/scripts/state.py` (`compute_next`, around line 83;
`list_tasks`, around line 161)

**What is wrong:** `compute_next` indexes `state["phases"][phase]` for every
current phase. A checkpoint written by an older version, or a partially written
file, raises `KeyError` in `list`, `show` and `next` instead of being skipped or
reported cleanly.

**How confirmed:** a temporary state containing only a `plan` phase caused
`state.list_tasks(tmp)` to raise `KeyError: 'research'`.

**Severity:** medium

**Proposed fix:** use `.get` with a safe default, validate the state schema on
load, and skip malformed task directories in `list_tasks` while reporting them
as warnings.

### 8. Acceptance can route to itself, and `done: true` ignores `missing`

**File:** `skill/scripts/guard.py` (`validate_contract` / `evaluate_acceptance`,
around lines 213 and 607)

**What is wrong:** `route` is accepted if it is any phase, including
`acceptance`, which creates a self-loop. Also, a report with `done: true` and
non-empty `missing` still returns `proceed`.

**How confirmed:**

```text
done=false route=acceptance -> loop route acceptance
done=true with missing items -> proceed missing ['DELETE route missing']
```

**Severity:** medium

**Proposed fix:** reject `acceptance` as a route (only earlier phases are
valid), require non-empty `missing` when `done` is false, and require `missing`
to be empty when `done` is true. Add tests for both cases.

### 9. `verify: pass` with bare string commands bypasses the exit-code check

**File:** `skill/scripts/guard.py` (`_command_exit_failures`, around line 220)

**What is wrong:** the guard inspects only dictionary commands with an `exit`
field. A report using strings (`"commands": ["pytest -q"]`) is accepted as
`pass` even though the exit status is unknown, so a non-zero command can be
hidden.

**How confirmed:**

```text
verify pass with bare string command -> proceed
```

**Severity:** medium

**Proposed fix:** require every command to be an object with a `cmd` and an
integer `exit`, or reject `pass` when an exit status is missing. Add a test for
string commands.

### 10. `MIN_REPORT_CHARS` rejects valid short contracts

**File:** `skill/scripts/guard.py` (around line 55; used around lines 289 and 397)

**What is wrong:** report validity is partly judged by raw character count.
A structurally valid report such as `{"done": true}` is rejected as "too short
to be useful".

**How confirmed:**

```text
short but valid acceptance report -> retry ['report is too short to be useful']
```

**Severity:** medium

**Proposed fix:** remove the raw-length gate and rely on parsed contract
validation (and non-empty report text), or apply a much smaller threshold only
to non-JSON prose. Add tests for minimal valid JSON reports.

### 11. Configuration values in `skill.yaml` are not wired to the scripts

**File:** `skill/skill.yaml` (lines around 188-215)

**What is wrong:** `approval_threshold`, `max_iterations`, `max_fix_rounds`,
`max_agent_retries` and `max_rounds` look configurable, but no script reads
them. `guard.py` hardcodes `APPROVAL_THRESHOLD = 8.0` and CLI defaults; the
prompt hardcodes the round counts.

**How confirmed:** a search across `skill/scripts/*.py` finds no reads of those
config keys, only the hardcoded `APPROVAL_THRESHOLD` and defaults.

**Severity:** medium

**Proposed fix:** add a small stdlib config reader and pass the values into
`guard.py`/prompts, or remove the unused knobs and document the fixed values.

### 12. Doctor checks almost none of the pipeline scripts or the doctor command

**File:** `skill/scripts/doctor.py` (`SKILL_FILES`, line 48; `EXPECTED_COMMANDS`,
line 46)

**What is wrong:** `SKILL_FILES` omits `scripts/guard.py`,
`scripts/sync_models.py`, `scripts/pipeline_config.py` and `commands.py`.
`EXPECTED_COMMANDS` omits the shipped `doctor` command. A missing
or broken `guard.py` (now central to the pipeline) would not fail doctor.

**How confirmed:**

```text
SKILL_FILES: ['SKILL.md', 'skill.yaml', 'models.yaml', 'scripts/state.py', 'scripts/ship.py']
guard.py checked: False
EXPECTED_COMMANDS: ['generate', 'verify', 'resume', 'pr', 'demo', 'list-agents']
doctor command checked: False
```

**Severity:** medium

**Proposed fix:** list every shipped script and command, and add a
`test_doctor.py` that exercises the checks.

### 13. Plan dependencies are documented but not enforced

**File:** `agents/multi-agent-orchestrator.md` (Rules) and
`skill/scripts/guard.py`

**What is wrong:** the orchestrator is told to respect the plan's dependencies,
but wave manifests store only child ids. No script sees `dependencies`, so a
wave can launch a dependent child before its prerequisite is complete and the
guard cannot detect it.

**How confirmed:** searching `skill/scripts/*.py` for `depend` finds no
dependency handling at all.

**Severity:** medium

**Proposed fix:** let `wave-start` record each child's dependencies (or the
plan's `dependencies`) and have `wave-check`/`finish` reject waves whose
prerequisites are not complete. Add a test with an unmet dependency.

### 14. CI only tests Python 3.12

**File:** `.github/workflows/ci.yml` (line 18)

**What is wrong:** the project promises Python 3.8+, but CI runs only 3.12.
A 3.8-incompatible construct would pass CI and fail for users.

**How confirmed:** the workflow pins `python-version: "3.12"` with no matrix.

**Severity:** medium

**Proposed fix:** run the Python tests on a matrix including 3.8 and 3.12 (or
the oldest supported version and current).

### 15. The legacy handler ignores a failed verification and reports success

**File:** `skill/handlers.py` (around lines 337-348)

**What is wrong:** when the tester returns `fail`, `generate_code` prints the
failures and then continues to aggregation, prints "completed", and writes the
result. It also imports `yaml` in `load_config`, which violates the repository's
stdlib-only rule for the legacy command path.

**How confirmed:** monkeypatching the legacy tester to return `fail` showed
that the aggregator still ran and the run printed "Code generation completed".
The source contains `import yaml` in `load_config`.

**Severity:** medium (legacy path, but it is still shipped and documented)

**Proposed fix:** either delete the legacy runner or make it abort on a failed
verify, return a non-zero status, and replace the PyYAML dependency with the
existing stdlib config reader.

**Status:** resolved by deletion. `skill/handlers.py` was removed along with
its `handler:` metadata and the doctor check that looked for it; the live
pipeline never imported it.

## Low

### 16. `skill/README.md` contradicts the current model/state layout

**File:** `skill/README.md` (lines 166-178)

**What is wrong:** it tells users to change models in `skill.yaml`, while the
main README and `models.yaml` say `models.yaml` is the single source of truth.
It also documents output at
`.opencode/multi_agent_output/{task_id}_result.json`, which is the legacy
handler layout, not the live per-task `state.json` / `reports/` layout.

**How confirmed:** those lines are still present while `models.yaml` and the
main README document the newer source-of-truth and checkpoint layout.

**Severity:** low

**Proposed fix:** update `skill/README.md` or mark it as legacy documentation.

### 17. `state.py` treats `skipped` as finished but `finish` requires `done`

**File:** `skill/scripts/state.py` line 45; `skill/scripts/guard.py`
(`evaluate_finish`, around line 529)

**What is wrong:** `state.compute_next` advances past a `skipped` phase, but
`guard.evaluate_finish` only accepts the literal status `done`. A run with an
intentionally skipped phase can never print `OK`.

**How confirmed:**

```text
state treats skipped as finished: True
finish requires literal done: True
```

**Severity:** low

**Proposed fix:** decide on one semantic: either let `finish` accept
`skipped` (explicitly recorded), or make `state.py` stop using `skipped` as a
finished status. Add a test for the chosen behaviour.

### 18. `skill/commands.py` metadata is stale

**File:** `skill/commands.py` (lines 7-50)

**What is wrong:** the legacy command registry lists only `generate`, `demo`
and `list-agents`, and `SKILL_METADATA.subagents` lists six roles, omitting
`tester` and `acceptor`. `skill.yaml` and the shipped command files define more
commands and eight specialist roles.

**How confirmed:** comparing `COMMANDS` in `skill/commands.py` with
`skill/skill.yaml` and `commands/multi_agent_codegen/` shows the missing
commands and roles.

**Severity:** low

**Proposed fix:** remove the stale legacy registry or generate it from
`skill.yaml`/`models.yaml` so it cannot drift.

**Status:** partly resolved. The `handler:` entries that pointed at the deleted
`skill/handlers.py` were removed. The registry still lists fewer commands and
roles than `skill.yaml` and the shipped command files.
