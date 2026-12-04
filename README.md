# Multi-Agent Code Generation

[![CI](https://github.com/Max6079/multi-agent-codegen/actions/workflows/ci.yml/badge.svg)](https://github.com/Max6079/multi-agent-codegen/actions/workflows/ci.yml)

A multi-agent code-generation pipeline for [OpenCode](https://opencode.ai).
It decomposes a coding request, researches it, implements it in parallel,
reviews and refines it, optimizes it, and finally integrates everything into a
runnable deliverable.

Every specialist is a real OpenCode agent (a child session), so each one owns
its own **agent window** you can watch while it works.

## Pipeline

The pipeline as a UML sequence diagram — fan-out/fan-in, the refinement loop,
the verification loop and the end-of-run acceptance loop:

```mermaid
sequenceDiagram
    autonumber
    actor U as User
    participant O as Orchestrator
    participant P as Planner
    participant R as Researcher
    participant W as Worker
    participant C as Critic
    participant Op as Optimizer
    participant T as Tester
    participant A as Aggregator
    participant Ac as Acceptor

    U->>O: coding request
    O->>P: plan(request)
    P-->>O: plan {subtasks, interfaces}

    O->>R: research each subtask (parallel)
    R-->>O: findings

    O->>W: implement each subtask (parallel)
    W-->>O: files + tests

    loop refinement (max 2 rounds)
        O->>C: review(code)
        C-->>O: {approved, overall_score, issues}
        alt not approved
            O->>W: apply critic fixes
            W-->>O: updated files
        end
    end

    O->>Op: optimize(code)
    Op-->>O: optimized files

    loop verification (max 2 fix rounds)
        O->>T: build + test + lint
        T-->>O: {status, commands, failures}
        alt status = fail
            O->>W: fix reported failures
            W-->>O: updated files
        end
    end

    O->>A: integrate + document
    A-->>O: project structure

    loop acceptance (max 2 rounds)
        O->>Ac: check deliverable vs request
        Ac-->>O: {done, missing, route}
        alt done = false
            O->>W: re-run routed phase
            W-->>O: updated deliverable
        end
    end

    O-->>U: deliverable + summary
```

Each wave is also validated by `skill/scripts/guard.py` before the next phase
starts; a wave that returns an invalid report or changes no files is retried.

1. **Plan** — `planner` decomposes the request into subtasks and dependencies.
2. **Research** — one `researcher` per independent subtask, run in parallel.
3. **Implement** — one `worker` per subtask, run in parallel.
4. **Review** — one `critic` per implementation; unapproved work goes back to
   the `worker` for at most 2 rounds (`approval_threshold: 8.0`).
5. **Optimize** — `optimizer` applies measurable performance improvements.
6. **Verify** — `tester` runs build, tests and lint; failures route back to the
   owning `worker` for at most 2 rounds.
7. **Aggregate** — `aggregator` integrates the code, runs the tests and writes
   the documentation.
8. **Accept** — `acceptor` checks the deliverable against the original request.
   If it is not done, the routed phase and everything after it re-run, for at
   most 2 rounds.

## Agents

| Agent | Role | Model |
|-------|------|-------|
| `multi-agent-orchestrator` | Runs the pipeline, launches every wave | `nvidia/nvidia/nemotron-3-ultra-550b-a55b` |
| `planner` | Task decomposition & architecture | `nvidia/nvidia/nemotron-3-ultra-550b-a55b` |
| `researcher` | Best practices, libraries, patterns | `nvidia/stepfun-ai/step-5-preview` |
| `worker` | Implements the subtasks | `nvidia/nvidia/nemotron-3.5-bolt-e4b` |
| `critic` | Reviews, scores and requests fixes | `nvidia/mistralai/mistral-large-4-1t-a52b` |
| `optimizer` | Performance, memory, scalability | `nvidia/nvidia/nemotron-3.5-super-vl-120b-a12b` |
| `tester` | Build, tests and lint gate | `nvidia/mistralai/mistral-large-4-1t-a52b` |
| `aggregator` | Integrates, tests, writes the docs | `opencode/deepseek-v4.1-flash-free` |
| `acceptor` | Acceptance gate; routes missing work back | `nvidia/nvidia/nemotron-3-ultra-550b-a55b` |

Model ids are plain `provider/model` references. Swap them in `agents/*.md`
and `skill/skill.yaml` to use your own providers.

## Repository layout

```
skill/                              # copy into your OpenCode skills directory
  SKILL.md
  skill.yaml
  models.yaml
  __init__.py
  commands.py
  handlers.py
  README.md
  scripts/
    pipeline_config.py
    sync_models.py
    doctor.py
    state.py
    guard.py
    ship.py
agents/                             # copy into ~/.config/opencode/agents
  multi-agent-orchestrator.md
  planner.md
  researcher.md
  worker.md
  critic.md
  optimizer.md
  tester.md
  aggregator.md
  acceptor.md
commands/multi_agent_codegen/       # copy into ~/.config/opencode/commands
  generate.md
  verify.md
  demo.md
  list-agents.md
  resume.md
  pr.md
  doctor.md
tests/
  test_state.py
  test_ship.py
  test_pipeline_config.py
  test_guard.py
plugins/multi-agent-windows/        # optional TUI dashboard (register in cli.json)
  src/tui.tsx
  test/smoke.tsx
  package.json
scripts/install.ps1                # sync checkout -> live install, or -Check drift
.github/workflows/ci.yml           # tests + model-sync check
```

## Install

> Paths below use `~/.config/opencode`. On older builds the skills directory
> may be `~/.opencode/skill` instead — use whichever your OpenCode install reads.

### Automated install (recommended)

Run the installer from the checkout you want to ship. It mirrors `skill/`,
copies `agents/*.md` and mirrors `commands/multi_agent_codegen` into the
OpenCode config, and leaves local run output (`.opencode/multi_agent_output`)
alone.

```powershell
# preview drift without writing anything
.\scripts\install.ps1 -Check

# install into both the config dir and the legacy ~/.opencode skill path
.\scripts\install.ps1

# or only the standard config dir
.\scripts\install.ps1 -Target config
```

`-Check` ignores line-ending-only differences and exits non-zero when the live
build really differs from the checkout.

### Install with your AI agent

You can skip the manual steps and let your own coding agent install it. Paste
this prompt into OpenCode (or any agent with terminal access):

```text
Install the multi-agent-codegen skill for OpenCode from
https://github.com/Max6079/multi-agent-codegen

1. Clone the repository into a temporary directory and work there.
2. Detect where this OpenCode install reads skills from:
   ~/.config/opencode/skills or the legacy ~/.opencode/skill.
   If you are unsure, install into both.
3. Copy:
   - skill/                        -> <config>/skills/multi_agent_codegen
   - agents/*.md                   -> <config>/agents/
   - commands/multi_agent_codegen  -> <config>/commands/multi_agent_codegen
   On Windows you can run scripts/install.ps1 from the clone instead of
   copying by hand.
4. Never overwrite or delete
   <config>/skills/multi_agent_codegen/.opencode/multi_agent_output
   (existing run checkpoints).
5. List the files you wrote and do not change any other OpenCode settings.
6. When finished, tell me to restart OpenCode or run /reload.
```

The agent only needs network access and permission to write to your OpenCode
config directory. Review the file list it prints before restarting.

### Manual install

#### Windows (PowerShell)

```powershell
$repo = "C:\path\to\multi-agent-codegen"
$cfg  = "$HOME\.config\opencode"

Copy-Item "$repo\skill"    "$cfg\skills\multi_agent_codegen" -Recurse -Force
Copy-Item "$repo\agents\*" "$cfg\agents" -Force
Copy-Item "$repo\commands\multi_agent_codegen" "$cfg\commands\multi_agent_codegen" -Recurse -Force
```

#### macOS / Linux

```bash
repo=/path/to/multi-agent-codegen
cfg="$HOME/.config/opencode"

mkdir -p "$cfg/skills" "$cfg/agents" "$cfg/commands"
cp -r "$repo/skill" "$cfg/skills/multi_agent_codegen"
cp "$repo"/agents/*.md "$cfg/agents/"
cp -r "$repo/commands/multi_agent_codegen" "$cfg/commands/"
```

Restart the TUI (or `/reload`) so the new agents and commands are picked up.

## Usage

```bash
/multi_agent_codegen:generate "Create a REST API for task management with users, projects and tasks"
/multi_agent_codegen:verify
/multi_agent_codegen:resume abc12345
/multi_agent_codegen:pr "Create a REST API for task management"
/multi_agent_codegen:doctor
/multi_agent_codegen:demo
/multi_agent_codegen:list-agents
```

The orchestrator launches each wave with foreground `subagent` calls so the
pipeline continues automatically from one phase to the next.

### Running the orchestrator directly (Shift+Tab)

You can also select `multi-agent-orchestrator` as the active agent in the TUI —
for example by cycling agents with **Shift+Tab** — and type the request there,
without the `/multi_agent_codegen:generate` command.

In that case the agent loads the `multi_agent_codegen` skill itself before it
does anything else, so it still gets the pipeline instructions and the
`<skill>` base directory used by `state.py`, `guard.py` and `ship.py`. The
orchestrator agent declares an explicit `skill` permission for
`multi_agent_codegen`; if the skill cannot be loaded it stops and reports the
problem instead of guessing script paths.

## Checkpoints and resume

Each run writes `.opencode/multi_agent_output/<task_id>/state.json` after every
phase. If a run is interrupted, continue it instead of starting over:

```bash
python skill/scripts/state.py list
python skill/scripts/state.py show --task-id <id>
```

```bash
/multi_agent_codegen:resume <id>
```

The helper is dependency-free and is covered by `tests/test_state.py`:

```bash
python -m unittest discover -s tests
```

## Guardrails

Two loops keep the pipeline honest, driven by `skill/scripts/guard.py`:

**Per-wave manifest and retry loop.** Before each wave the orchestrator records
the expected child ids and a hash snapshot of the project tree:

```bash
python skill/scripts/guard.py wave-start --task-id <id> --phase implement \
  --wave w1 --child <child-id> --child <child-id>
```

Each child's final message is saved to
`.opencode/multi_agent_output/<id>/reports/<phase>/<child_id>.json`. After the
wave:

```bash
python skill/scripts/guard.py wave-check --task-id <id> --phase implement --wave w1
```

`wave-check` returns:

- `wait` — one or more expected reports are missing or invalid; the `missing`
  list names the child ids to re-run. Never advance on `wait`.
- `retry` — every report exists, but an `implement` / `optimize` wave changed no
  files since the before-wave snapshot.
- `revise` — a review is below 8.0, is not approved, or has a high severity
  issue; or a verify failed or had a non-zero command exit. The findings go back
  to the owning worker.
- `proceed` — the wave is complete; checkpoint it and advance.
- `escalate` — retries are exhausted; report the phase as blocked.

A single child report can also be checked with `guard.py wave`, passing the
same `--task-id`, `--phase` and `--wave` so it can use the before-wave snapshot.

**End-of-pipeline acceptance and finish gates.** After aggregation the
`acceptor` compares the deliverable with the original request:

```bash
python skill/scripts/guard.py accept --report-file accept.json \
  --round 1 --max-rounds 2
```

- `proceed` — the request is satisfied;
- `loop` — the report names a `route` (phase) and `missing` items; the pipeline
  re-runs that phase and everything after it, then re-verifies and re-accepts;
- `escalate` — the remaining gaps are reported instead of claiming success.

Finally, `finish` is the hard completion gate:

```bash
python skill/scripts/guard.py finish --task-id <id>
```

It prints `OK` and exits 0 only when every phase is `done`, every wave is
complete, the last verify is `pass` with all command exits zero, and the last
acceptance is `done: true`. Otherwise it prints `NOT OK` and exits non-zero. A
run never reports success while acceptance is `loop`/`escalate` or `finish` is
not `OK`.

## Delivery

The default leaves the assembled project in the working tree. To ship it as a
pull request instead:

```bash
/multi_agent_codegen:pr "Create a REST API for task management"
```

That runs the whole pipeline and then:

1. creates the branch `multi-agent/<task_id>`,
2. commits the assembled project,
3. pushes the branch,
4. opens a PR with `gh pr create`, including the request, the phase summary and
   the verification result.

The same thing can be done manually against an existing run:

```bash
python skill/scripts/ship.py --task-id <id> --title "feat: task API" --dry-run
python skill/scripts/ship.py --task-id <id> --title "feat: task API"
```

It never pushes to the base branch, and it refuses to ship a clean working tree
unless you pass `--allow-empty`.

## Configuration

Edit `skill/skill.yaml` to tune concurrency, refinement and output:

```yaml
config:
  parallel:
    max_concurrent_agents: 8
    researcher_workers: 3
    worker_workers: 4
    critic_workers: 3
    optimizer_workers: 2
  refinement:
    enabled: true
    max_iterations: 2
    approval_threshold: 8.0
  output:
    save_intermediate: true
    output_dir: ".opencode/multi_agent_output"
```

## Models

`skill/models.yaml` is the single source of truth for which model every agent
uses. Change it there, then propagate the change:

```bash
python skill/scripts/sync_models.py           # rewrite the agent files
python skill/scripts/sync_models.py --check   # fail if anything drifted
```

The agent definitions in `agents/*.md`, the subagent block in `skill/skill.yaml`
and the legacy runner in `skill/handlers.py` all read from it, so a model
change can no longer drift between them.

## Doctor

```bash
python skill/scripts/doctor.py
```

It checks the Python version, the skill files, `models.yaml`, every agent file
and its model, the commands, the legacy runner, `git`, `gh` authentication and
the output directory. It exits non-zero when something is broken.

```bash
/multi_agent_codegen:doctor
```

## Dashboard plugin

`plugins/multi-agent-windows/` is a TUI-only OpenCode plugin that shows a live
dashboard of every agent window in the current session (role, status, model,
tokens and latest output). Open it with `/agent-windows`, step through windows
with the arrow keys and press `enter` to jump into one.

Register it in `~/.config/opencode/cli.json`:

```json
{
  "plugins": [{ "package": "/absolute/path/to/multi-agent-codegen/plugins/multi-agent-windows" }]
}
```

Then reload the TUI (`/reload`). See
[`plugins/multi-agent-windows/README.md`](plugins/multi-agent-windows/README.md).

## CI

`.github/workflows/ci.yml` runs on every push and pull request to `main`:

- the Python test suite (`python -m unittest discover -s tests`),
- a model-drift check (`python skill/scripts/sync_models.py --check`),
- the dashboard plugin smoke test (`bun test/smoke.tsx`).

## Development workflow

New work lands as a branch and a pull request, never as a direct push to
`main`. Develop in an isolated git worktree so the live OpenCode install is
never edited while it is running:

```bash
git -C /path/to/multi-agent-codegen worktree add -b feat/my-change ../mac-feat-my-change main
cd ../mac-feat-my-change
# ...edit...
```

```powershell
git -C C:\path\to\multi-agent-codegen worktree add -b feat/my-change C:\dev\mac-feat-my-change main
```

Do **not** edit the live folders directly:

- `~/.opencode/skill/multi_agent_codegen`
- `~/.config/opencode/skills/multi_agent_codegen`
- `~/.config/opencode/agents`
- `~/.config/opencode/commands/multi_agent_codegen`

Change the worktree, run the tests, then install deliberately:

```powershell
.\scripts\install.ps1 -Check   # is the live build behind this checkout?
.\scripts\install.ps1          # sync after the change is reviewed
```

Remove the worktree with `git worktree remove <path>` once its branch has
landed.

```bash
git commit -m "feat: my change"
git push -u origin feat/my-change
gh pr create --fill
# after CI is green:
gh pr merge --merge
```

Merged branches stay alive: do **not** pass `--delete-branch` (the repository
setting `delete_branch_on_merge` is also off), so `feat/my-change` remains on
`origin` after it lands in `main` and can be referenced, cherry-picked or
reopened later. Delete a head branch manually only when you really want it gone:

```bash
git push origin --delete feat/my-change
```

## Notes

- `handlers.py` is a legacy mock pipeline runner kept for reference; the live
  pipeline runs through the `subagent` tool, not the script.
- The default aggregator uses OpenCode's free DeepSeek V4.1 Flash. Most other
  agents use NVIDIA-hosted models — set the matching provider credentials.
- The `agents/` directory shipped with the skill is the source of truth for the
  live agent definitions; `skill/skill.yaml` mirrors them for documentation.

## License

MIT — see [LICENSE](LICENSE).
