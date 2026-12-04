---
description: Generate code with the multi-agent pipeline (plan, research, implement, review, optimize, aggregate)
agent: multi-agent-orchestrator
---

Request: `$ARGUMENTS`

An optional first argument selects the task mode:

- `--mode new` - build a new project or standalone component.
- `--mode feature` - extend an existing repository.
- `--mode bugfix` - fix a defect with a minimal, scoped change.
- `--mode auto` - decide from the request and the repository (default).

```text
/multi_agent_codegen:generate "Create a REST API for task management"
/multi_agent_codegen:generate --mode feature "Add pagination to GET /tasks"
/multi_agent_codegen:generate --mode bugfix "Fix the 500 on POST /tasks"
```

Load the `multi_agent_codegen` skill and run its pipeline for the request.
Resolve `auto` before creating the checkpoint, then record the concrete mode
with `scripts/state.py init --mode <mode>`.

Launch every specialist with the `subagent` tool, one wave at a time, in the
foreground, and continue straight from one wave to the next until the whole
pipeline is done. Do not stop or end the turn between waves.

Before each wave run `scripts/guard.py wave-start`, save each child's report to
`reports/<phase>/<child_id>.json`, then run `scripts/guard.py wave-check`.
Never advance on `wait`; re-run only the missing child ids. Finish with the
`acceptor`, `scripts/guard.py accept` and `scripts/guard.py finish`, and only
report success when `finish` prints `OK`.
