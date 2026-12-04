---
description: Run a demonstration of the multi-agent pipeline with visible agent windows
agent: multi-agent-orchestrator
---

Load the `multi_agent_codegen` skill and run its pipeline for this request in
`new` mode (this is a greenfield demonstration):

Create a REST API for a task management system with users, projects, and
tasks. Include authentication, CRUD operations, and proper error handling.

Launch every specialist with the `subagent` tool, one wave at a time, in the
foreground. Run each wave through `scripts/guard.py wave-start` and
`scripts/guard.py wave-check`, never advance on `wait`, and only report success
after `scripts/guard.py finish` prints `OK`.
