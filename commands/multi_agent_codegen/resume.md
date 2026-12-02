---
description: Resume an interrupted multi-agent run from its last checkpoint
agent: multi-agent-orchestrator
---

Resume the multi-agent pipeline for task `$ARGUMENTS`.

1. If `$ARGUMENTS` is empty, list available runs with
   `python <skill>/scripts/state.py list` and ask which one to resume.
2. Read `.opencode/multi_agent_output/$ARGUMENTS/state.json` (or run
   `python <skill>/scripts/state.py show --task-id $ARGUMENTS`).
3. Continue from `next_phase`. Do not re-run any phase whose status is `done`.
4. Use the artifacts recorded on each completed phase. If a phase is `failed`,
   retry it before moving on.
5. After each phase, checkpoint it:

   ```bash
   python <skill>/scripts/state.py checkpoint --task-id $ARGUMENTS --phase <phase> --status done
   ```

6. Finish with the normal pipeline summary.

`<skill>` is the base directory reported when the `multi_agent_codegen` skill is
loaded. If `state.py` is unavailable, read and write the state JSON directly.
