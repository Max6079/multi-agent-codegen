---
description: Generate code with the multi-agent pipeline (plan, research, implement, review, optimize, aggregate)
agent: multi-agent-orchestrator
---

Load the `multi_agent_codegen` skill and run its pipeline for this request:

$ARGUMENTS

Launch every specialist with the `subagent` tool, one wave at a time, in the
foreground, and continue straight from one wave to the next until the whole
pipeline is done. Do not stop or end the turn between waves.

Run every wave through `scripts/guard.py wave` and finish with the `acceptor`
plus `scripts/guard.py accept`. Retry a wave that returns no valid report or
changes no files, and never report success while acceptance is `loop` or
`escalate`.
