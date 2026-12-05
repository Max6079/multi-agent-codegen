---
description: Generate code with the multi-agent pipeline (plan, research, implement, review, optimize, aggregate)
agent: multi-agent-orchestrator
---

Load the `multi_agent_codegen` skill and run its pipeline for this request:

$ARGUMENTS

Launch every specialist with the `subagent` tool, one wave at a time, in the
foreground, and continue straight from one wave to the next until the whole
pipeline is done. Do not stop or end the turn between waves.

Before each wave run `scripts/guard.py wave-start`, save each child's report to
`reports/<phase>/<child_id>.json`, then run `scripts/guard.py wave-check`.
Never advance on `wait`; re-run only the missing child ids. Finish with the
`acceptor`, `scripts/guard.py accept` and `scripts/guard.py finish`, and only
report success when `finish` prints `OK`.
