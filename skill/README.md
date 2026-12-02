# Multi-Agent Code Generation Skill for OpenCode

A sophisticated multi-agent code generation system using NVIDIA models, featuring **parallel fan-out/fan-in execution** and **iterative refinement loops**.

## 🏗️ Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                    MULTI-AGENT ORCHESTRATOR                      │
└─────────────────────────────────────────────────────────────────┘
                              │
        ┌─────────────────────┼─────────────────────┐
        ▼                     ▼                     ▼
┌───────────────┐     ┌───────────────┐     ┌───────────────┐
│   PLANNER     │     │  RESEARCHER   │     │   (Parallel)  │
│  (1 agent)    │     │  (3 agents)   │     │               │
└───────┬───────┘     └───────┬───────┘     └───────────────┘
        │                     │
        ▼                     ▼
┌─────────────────────────────────────────────────────────────┐
│                    IMPLEMENTATION PHASE                      │
│  ┌─────────────────────────────────────────────────────┐    │
│  │  WORKERS (4 parallel)                                │    │
│  │  ├─ Subtask 1: Data Models                          │    │
│  │  ├─ Subtask 2: Business Logic                       │    │
│  │  ├─ Subtask 3: API Endpoints                        │    │
│  │  └─ Subtask 4: Tests                                │    │
│  └────────────────────┬────────────────────────────────┘    │
│                       │                                      │
│  ┌────────────────────┴────────────────────────────────┐    │
│  │  CRITICS (3 parallel)                                │    │
│  │  ├─ Review Subtask 1                                │    │
│  │  ├─ Review Subtask 2                                │    │
│  │  └─ Review Subtask 3                                │    │
│  └────────────────────┬────────────────────────────────┘    │
│                       │                                      │
│  ◄─── Iterative Refinement Loop (max 2 iterations) ──────► │
└───────────────────────┬──────────────────────────────────────┘
                        │
                        ▼
┌─────────────────────────────────────────────────────────────┐
│                    OPTIMIZATION PHASE                        │
│  ┌─────────────────────────────────────────────────────┐    │
│  │  OPTIMIZERS (2 parallel)                            │    │
│  │  ├─ Performance tuning                              │    │
│  │  └─ Code quality improvements                       │    │
│  └────────────────────┬────────────────────────────────┘    │
└───────────────────────┬──────────────────────────────────────┘
                        │
                        ▼
┌─────────────────────────────────────────────────────────────┐
│                    AGGREGATION PHASE                         │
│  ┌─────────────────────────────────────────────────────┐    │
│  │  AGGREGATOR (1 agent)                               │    │
│  │  ├─ Integrate all components                        │    │
│  │  ├─ Generate tests & docs                           │    │
│  │  └─ Produce final deliverable                       │    │
│  └─────────────────────────────────────────────────────┘    │
└─────────────────────────────────────────────────────────────┘
```

## 🤖 Agent Roles & Models

| Role | Model | Workers | Temperature | Purpose |
|------|-------|---------|-------------|---------|
| **Planner** | Nemotron 3 Ultra 550B | 1 | 0.3 | Task decomposition & architecture planning |
| **Researcher** | Step 5 Preview | 3 | 0.4 | Best practices, library research, patterns |
| **Worker** | Nemotron 3.5 Bolt E4B | 4 | 0.5 | Parallel code implementation |
| **Critic** | Mistral Large 4 | 3 | 0.2 | Code review, scoring, feedback |
| **Optimizer** | Nemotron 3.5 Super VL 120B | 2 | 0.3 | Performance optimization, refactoring |
| **Aggregator** | DeepSeek V4.1 Flash Free (OpenCode) | 1 | 0.2 | Final integration & deliverable creation |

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

## ⚙️ Configuration

Edit `.opencode/skill/multi_agent_codegen/skill.yaml` to customize:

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
Modify the `subagents` section in `skill.yaml`:
```yaml
subagents:
  - name: "worker"
    model: "nvidia/mistralai/mistral-large-4-1t-a52b"  # Change model here
    temperature: 0.5
    ...
```

## 📁 Output Structure

Results are saved to `.opencode/multi_agent_output/{task_id}_result.json`:

```json
{
  "task_id": "abc12345",
  "request": "Create a REST API...",
  "plan": { "subtasks": [...] },
  "research": { "models": {...}, "services": {...} },
  "implementation": { "models_iter0": {...}, "services_iter0": {...} },
  "optimized": { "models": {...}, "services": {...} },
  "final": {
    "project_structure": {
      "src/": ["models.py", "services.py", "api.py", "main.py"],
      "tests/": ["test_models.py", "test_services.py", ...],
      "docs/": ["README.md", "API.md", "ARCHITECTURE.md"],
      "config/": ["settings.py", "database.py", "cache.py"]
    }
  }
}
```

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