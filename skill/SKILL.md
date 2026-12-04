---
name: multi_agent_codegen
description: Multi-agent code generation with parallel fan-out/fan-in, critic refinement and a live dashboard of every agent window
---

# Multi-Agent Code Generation

A multi-agent code generation system. It decomposes a coding task, runs
specialised agents in parallel, refines through critic review, optimizes for
performance, and aggregates everything into a final deliverable.

Every specialist is a real OpenCode subagent, so every specialist owns its own
**agent window** (a child session) that you can watch while it generates.

## Agents

| Role | Agent id | Model | Job |
|------|----------|-------|-----|
| Orchestrator | `multi-agent-orchestrator` | nemotron-3.5-super-vl (nvidia) | Runs the pipeline, launches every wave |
| Planner | `planner` | nemotron-3.5-super-vl (nvidia) | Decomposes the request into subtasks with dependencies |
| Researcher | `researcher` | nemotron-3-ultra (nvidia) | Best practices, libraries and patterns per subtask |
| Worker | `worker` | gpt-oss-20b (groq) | Implements the subtasks in the repository |
| Critic | `critic` | nemotron-3-ultra (nvidia) | Reviews the implementation, scores it, requests fixes |
| Optimizer | `optimizer` | nemotron-3.5-super-vl (nvidia) | Performance, memory and scalability pass |
| Tester | `tester` | gpt-oss-20b (groq) | Runs build, tests and lint; reports pass/fail |
| Aggregator | `aggregator` | gpt-oss-20b (groq) | Integrates everything, tests it, writes the docs |
| Acceptor | `acceptor` | nemotron-3-ultra (nvidia) | Checks the deliverable against the request; routes gaps |

Models use a `provider/model` reference: Groq (`groq/openai/gpt-oss-20b`)
alongside NVIDIA (`nvidia/nvidia/nemotron-3-ultra-550b-a55b`,
`nvidia/nvidia/nemotron-3.5-super-vl-120b-a12b`). Swap them in
`skill/models.yaml` and re-run `skill/scripts/sync_models.py`.

## Commands

### `/multi_agent_codegen/generate <request>`

Run the whole pipeline for a request. An optional `--mode` selects how much
process the request gets.

```
/multi_agent_codegen/generate "Create a REST API for task management with users, projects, tasks"
/multi_agent_codegen/generate --mode feature "Add pagination to GET /tasks"
/multi_agent_codegen/generate --mode bugfix "Fix the 500 on POST /tasks"
```

### `/multi_agent_codegen/verify`

Run only the verification gate (build, tests, lint) on the current project.

### `/multi_agent_codegen/resume <task_id>`

Resume an interrupted run from its last checkpoint.

### `/multi_agent_codegen/pr <request>`

Run the whole pipeline and open a pull request with the verified result.

### `/multi_agent_codegen/doctor`

Check that the installation is complete and consistent.

### `/multi_agent_codegen/demo`

Run the pipeline with a canned REST API request.

### `/multi_agent_codegen/list-agents`

List the specialists, their models, and how to watch their windows.

## Task modes

A run is `new`, `feature` or `bugfix`. Pass it as the first argument to
`/generate` or `/pr`; `auto` (the default) resolves it from the request and the
repository before the checkpoint is created.

| Mode | When | Plan | Optimize | Documentation |
| --- | --- | --- | --- | --- |
| `new` | Empty repo, or a new standalone component | 2-6 subtasks, interfaces defined | Runs over the whole result | Full README, API and deployment docs |
| `feature` | Adding a capability to an existing repo | 1-4 subtasks, reuse existing contracts | Runs, scoped to the code the request touches | Additive only; never rewrite existing docs |
| `bugfix` | A defect, crash, regression or failing test | 1-2 subtasks: reproduce, fix, regression test | Skipped and checkpointed as `skipped` | No doc rewrite; at most a changelog line |

Rules: resolve `auto` before `state.py init`, record the mode with
`--mode <mode>`, and keep the diff inside the mode's scope. A mode never
weakens a guardrail: an optimizer that claims a change must really change the
files it declares, or report a `no_op_reason`. `guard.py` reads the mode from
the checkpoint, so `finish` only accepts a skipped `optimize` in `bugfix` mode.

## Agent windows

Each specialist runs through the `subagent` tool, which starts a child session.
That child session is the agent's window.

| Action | How |
|--------|-----|
| Live dashboard of every window | `/agent-windows` |
| Step to the next / previous agent window | `right` / `left` |
| Pick a window from the composer picker | `up` in the composer, then `enter` |
| Back to the orchestrator | `up` |
| Open a dashboard row in its own window | `enter` (with the dashboard focused) |

The dashboard shows one row per window with the agent role, `running`/`idle`
state, the model, token usage and the latest text the agent produced. It
refreshes once per second while it is open.

## Pipeline

1. **Planning** - `planner` decomposes the request into subtasks, dependencies
   and a parallelization strategy.
2. **Research** - one `researcher` per independent subtask, launched in one
   wave so they run in parallel.
3. **Implementation** - one `worker` per subtask, launched in one wave.
4. **Refinement** - one `critic` per implementation. Unapproved work goes back
   to the `worker` with the review, for at most 2 rounds.
5. **Optimization** - `optimizer` applies measurable performance improvements.
   The phase runs in `new` and `feature` mode and is skipped in `bugfix` mode.
6. **Verification** - `tester` runs build, tests and lint. Failures go back to
   the owning `worker` for at most 2 fix rounds; a failing build never reaches
   aggregation.
7. **Aggregation** - `aggregator` integrates the components, runs the tests
   and writes the documentation the mode allows: full docs for `new`, additive
   docs for `feature`, none for `bugfix`.
8. **Acceptance** - `acceptor` checks the deliverable against the original
   request. If it is not done, the routed phase and everything after it re-run,
   for at most 2 rounds.

## Guardrails

Every wave records its expected children before it starts:

```bash
python scripts/guard.py wave-start --task-id <id> --phase implement \
  --wave w1 --child <child-id> --child <child-id>
```

Each child's final message is saved to `reports/<phase>/<child_id>.json`, and
`python scripts/guard.py wave-check --task-id <id> --phase implement --wave w1`
waits (`wait`, with the missing ids) until every expected report exists and is
valid. `implement` and `optimize` must also change real files, measured against
the hash snapshot `wave-start` took before the wave. An `optimize` wave that
changes nothing has to say why with a `no_op_reason`; in `bugfix` mode the
phase is skipped entirely. `wave` and `wave-check`
enforce the review threshold (8.0, no high severity issue) and the verify gate;
a failed verify returns `revise` so the failures go back to a worker.

`scripts/guard.py accept` drives the end-of-run loop: `proceed`, `loop` (route
back to a phase) or `escalate`. Pass `--task-id <id>` so the command reads the
task mode from the checkpoint, or `--mode new|feature|bugfix` to set it
explicitly. Before reporting success the orchestrator runs
`python scripts/guard.py finish --task-id <id>`, which prints `OK` and exits 0
only when every phase is `done` (or explicitly `skipped`), every wave is
complete, the last verify passed with all command exits zero, and the last
acceptance is done. A run never reports success while acceptance is
`loop`/`escalate` or `finish` is `NOT OK`. Any phase may be explicitly skipped,
but only a `bugfix` run may skip the `optimize` phase.

## Checkpoints and resume

Every run writes a checkpoint to
`.opencode/multi_agent_output/<task_id>/state.json` after each phase. The
orchestrator uses `scripts/state.py` to create and update it.

```bash
python scripts/state.py init       --task-id <id> --request "<request>" --mode <mode>
python scripts/state.py checkpoint --task-id <id> --phase verify --status failed --note "pytest: 2 failed"
python scripts/state.py show       --task-id <id>
python scripts/state.py list
```

The checkpoint stores the task mode (`new`, `feature` or `bugfix`). Resolve
`auto` before `init`, or record it later with `scripts/state.py set-mode
--task-id <id> --mode <mode>`.

Resume an interrupted run with `/multi_agent_codegen:resume <task_id>`; the
orchestrator starts at `next_phase` and does not re-run a phase that was already
`done` in the interrupted run. A phase re-opened by the acceptance loop or a
failed verify is recorded as a new wave, not as a repeat of the old one.

## Rules

- Launch a wave with one `subagent` call per agent, all in the same message.
- Call `subagent` in the **foreground** so each child's report comes back
  inline and the pipeline continues into the next phase by itself.
- Never end the turn to "wait" for a wave; never invent a child result.
- Respect the plan's dependencies: dependent subtasks run in a later wave.
- Checkpoint every phase so an interrupted run can be resumed.
- Keep the request's language and the project's existing conventions.

## Configuration

- Max concurrent agents: 8
- Researcher workers: 3
- Worker workers: 4
- Critic workers: 3
- Optimizer workers: 2
- Refinement max iterations: 2 (`new`, `feature`), 1 (`bugfix`)
- Approval threshold: 8.0
- Verification max fix rounds: 2
- Checkpoint output: `.opencode/multi_agent_output`
- Delivery mode: `working-tree` (use `/multi_agent_codegen:pr` for a PR)
- Guardrails: 2 agent retries, file changes required for code phases
- Acceptance loop: 2 rounds
- Task modes: `new`, `feature`, `bugfix` (default `auto`)
- Plan size: 2-6 subtasks (`new`), 1-4 (`feature`), 1-2 (`bugfix`)
- Optimize: required (`new`), optional (`feature`), skipped (`bugfix`)
- Docs: full (`new`), additive (`feature`), none (`bugfix`)

## Supporting files

- `skill.yaml` - agent definitions, models and pipeline configuration
- `models.yaml` - single source of truth for every agent's model
- `scripts/pipeline_config.py` - reads and writes model configuration
- `scripts/sync_models.py` - propagates models.yaml into the agent files
- `scripts/doctor.py` - validates the whole installation
- `scripts/task_mode.py` - task mode profiles shared by `state.py` and `guard.py`
- `scripts/state.py` - checkpoint and resume helper for interrupted runs
- `scripts/guard.py` - wave validation, retry loop and acceptance loop
- `scripts/ship.py` - creates the branch, commit and pull request for a run
- `commands.py` - legacy command registry, kept for reference only
- `README.md` - full documentation
