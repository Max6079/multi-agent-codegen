---
description: Run the verification gate (build, tests, lint) on the current project
agent: multi-agent-orchestrator
---

Launch the `tester` agent on the current project and report its result. If the
tester reports `fail`, summarise the failures and the files that own them.
Do not run the rest of the pipeline.
