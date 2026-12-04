# Multi-Agent Code Generation Skill for OpenCode

A sophisticated multi-agent code generation system using NVIDIA models, featuring **parallel fan-out/fan-in execution** and **iterative refinement loops**.

## 🏗️ Architecture

UML sequence diagram of the pipeline, including the parallel waves, the
refinement loop, the verification loop and the acceptance loop:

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
    O->>P: decompose request
    P-->>O: subtasks + interfaces

    par research wave
        O->>R: research subtask A
    and
        O->>R: research subtask B
    end
    R-->>O: findings

    par implementation wave
        O->>W: implement subtask A
    and
        O->>W: implement subtask B
    end
    W-->>O: files + unit tests

    loop refinement (max 2 rounds)
        O->>C: review implementations
        C-->>O: approved / score / issues
        alt not approved
            O->>W: apply critic fixes
            W-->>O: updated files
        end
    end

    O->>Op: optimize
    Op-->>O: optimized files

    loop verification (max 2 fix rounds)
        O->>T: build + test + lint
        T-->>O: status + commands
        alt status = fail
            O->>W: fix failures
            W-->>O: updated files
        end
    end

    O->>A: integrate + document
    A-->>O: project structure

    loop acceptance (max 2 rounds)
        O->>Ac: check deliverable vs request
        Ac-->>O: done / missing / route
        alt done = false
            O->>W: re-run routed phase
            W-->>O: updated deliverable
        end
    end

    O-->>U: deliverable + summary
```

## 🤖 Agent Roles & Models

| Role | Model | Workers | Temperature | Purpose |
|------|-------|---------|-------------|---------|
| **Planner** | Nemotron 3 Ultra 550B | 1 | 0.3 | Task decomposition & architecture planning |
| **Researcher** | Step 5 Preview | 3 | 0.4 | Best practices, library research, patterns |
| **Worker** | Nemotron 3.5 Bolt E4B | 4 | 0.5 | Parallel code implementation |
| **Critic** | Mistral Large 4 | 3 | 0.2 | Code review, scoring, feedback |
| **Optimizer** | Nemotron 3.5 Super VL 120B | 2 | 0.3 | Performance optimization, refactoring |
| **Tester** | Mistral Large 4 | 1 | 0.1 | Build, test and lint verification gate |
| **Aggregator** | DeepSeek V4.1 Flash Free (OpenCode) | 1 | 0.2 | Final integration & deliverable creation |
| **Acceptor** | Nemotron 3 Ultra 550B | 1 | 0.0 | Acceptance gate; routes missing work back |

## 🔄 Parallel Execution Patterns

### 1. Fan-out/Fan-in (Research & Implementation)
- **Fan-out**: Multiple agents work on independent subtasks simultaneously
- **Fan-in**: Results collected and passed to next phase

### 2. Iterative Refinement Loop (Worker ↔ Critic)
```
Worker implements → Critic reviews → Worker refines → Critic reviews → ...
                                    ↑              │
                                    └──────────────┘ (max 2 iterations)
```

### 3. Dependency-Aware Parallel Waves
```
Wave 1: [Subtask A, Subtask B]     ← No dependencies, run in parallel
Wave 2: [Subtask C]                ← Depends on A & B
Wave 3: [Subtask D, Subtask E]     ← Depends on C, run in parallel
```

## 🚀 Installation

### Option 1: Local Skill (Recommended)
```bash
# Copy to your OpenCode skills directory
cp -r .opencode/skill/multi_agent_codegen ~/.opencode/skill/
```

### Option 2: Project Skill
```bash
# Add to your project's .opencode/skill/ directory
mkdir -p .opencode/skill
cp -r .opencode/skill/multi_agent_codegen .opencode/skill/
```

## 📖 Usage

### Generate Code
```bash
/multi_agent_codegen:generate "Create a REST API for task management with users, projects, and tasks. Include authentication, CRUD operations, and proper error handling."
```

### Pick a Task Mode
```bash
/multi_agent_codegen:generate --mode new "Create a REST API for task management"
/multi_agent_codegen:generate --mode feature "Add pagination to GET /tasks"
/multi_agent_codegen:generate --mode bugfix "Fix the 500 on POST /tasks"
```

`new` plans 2-6 subtasks and writes full documentation. `feature` plans 1-4
subtasks, only adds documentation and scopes the optimizer to the changed
code. `bugfix` plans 1-2 subtasks, skips the optimizer and leaves the
documentation alone. `auto` (the default) picks one from the request and the
repository. A mode never weakens a guardrail: an optimizer that claims a
change must really change the files it declares, or report a `no_op_reason`.

### Run Demo
```bash
/multi_agent_codegen:demo
```

### List Agents
```bash
/multi_agent_codegen:list-agents
```

### Select the Orchestrator Directly
Cycle to `multi-agent-orchestrator` with **Shift+Tab** and type the request
there. The agent loads the `multi_agent_codegen` skill itself before it starts,
so the pipeline runs with the same instructions and script paths as the
`/multi_agent_codegen:generate` command.

## ⚙️ Configuration

Pipeline settings such as worker counts and loop limits live in
`skill.yaml`:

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

### Change Models
`models.yaml` is the single source of truth for every agent's model. Edit it,
then propagate the change to the agent definitions:

```bash
python skill/scripts/sync_models.py
```

`sync_models.py --check` fails if `skill.yaml` or an agent file drifts away from
`models.yaml`. Do not edit the `model:` fields in `skill.yaml` by hand.

## 📁 Output Structure

Each run writes a checkpoint and its per-child reports under
`.opencode/multi_agent_output/<task_id>/`:

```text
.opencode/multi_agent_output/<task_id>/
  state.json                    # phase statuses and next_phase for resume
  reports/<phase>/<child>.json  # final contract report from each subagent
  waves/<phase>/<wave>.json     # expected children and the pre-wave snapshot
```

`state.json` is what `state.py show`, `state.py list` and
`/multi_agent_codegen:resume <task_id>` read. The older
`{task_id}_result.json` layout is no longer written by the live pipeline.

## 🔧 Extending the System

### Add New Agent Role
1. Add the role and its model to `models.yaml` (the model is the source of truth)
2. Add the agent definition to `agents/<role>.md`
3. Add the subagent block to `skill.yaml`
4. Run `python skill/scripts/sync_models.py` to propagate the model
5. Schedule the role in `agents/multi-agent-orchestrator.md` and add it to
   `EXPECTED_AGENTS` in `skill/scripts/doctor.py` so the doctor validates it

### Change Loop Limits
Worker counts, refinement rounds and acceptance rounds live in the `config:`
block of `skill.yaml`; the orchestrator reads them from there.

## 📊 Monitoring

- `python skill/scripts/state.py show --task-id <id>` — phase statuses and the
  next phase to resume from
- `python skill/scripts/state.py list` — every run in the output directory
- `python skill/scripts/guard.py wave-check ...` — the validation verdict for a
  wave
- `plugins/multi-agent-windows/` — a live TUI dashboard of every agent window

## ⚠️ Notes

- The pipeline runs through OpenCode's `subagent` tool and the `agents/*.md`
  definitions; there is no script that runs it in-process.
- `scripts/guard.py` is the gate: waves only advance when it says so, and a run
  is shippable only after `guard.py finish` prints `OK`.

## 📄 License

MIT License - Feel free to use and modify for your projects.