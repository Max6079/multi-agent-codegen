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
`{task_id}_result.json` layout belonged to the legacy mock handlers and is no
longer written by the live pipeline.

## 🔧 Extending the System

### Add New Agent Role
1. Add subagent config to `skill.yaml`
2. Add handler logic in `handlers.py`
3. Register in `__init__.py`

### Custom Refinement Logic
Override the refinement loop in `handlers.py`:
```python
async def custom_refinement_loop(context, ...):
    # Your custom logic
    pass
```

## 📊 Monitoring

The system provides structured logging:
- Each agent execution logs model calls
- Execution times tracked per phase
- Refinement iteration status reported
- Final deliverable summary displayed

## ⚠️ Notes

- This skill uses **mock agent responses** for demonstration
- For production, integrate with actual OpenCode subagent API
- Replace `call_agent()` in `handlers.py` with real subagent invocations
- Consider adding caching, persistence, and observability for production use

## 📄 License

MIT License - Feel free to use and modify for your projects.