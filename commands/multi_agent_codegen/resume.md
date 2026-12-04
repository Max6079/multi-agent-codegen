---
description: Resume an interrupted multi-agent run from its last checkpoint
agent: multi-agent-orchestrator
---

Resume the multi-agent pipeline for task `$ARGUMENTS`.

1. If `$ARGUMENTS` is empty, list available runs with
   `python <skill>/scripts/state.py list` and ask which one to resume.
2. Read `.opencode/multi_agent_output/$ARGUMENTS/state.json` (or run
   `python <skill>/scripts/state.py show --task-id $ARGUMENTS`). Keep the
   checkpoint's `mode` for the rest of the run: it decides whether `optimize`
   runs, may be a no-op, or is skipped.
3. Continue from `next_phase`. Do not re-run a phase whose status is `done`
   from the interrupted run. A phase re-opened by the acceptance loop or a
   failed verify is a new wave of that phase, not a repeat of the old one.
4. Use the artifacts and wave manifests recorded on completed phases. If a
   phase is `failed`, retry it before moving on.
5. After each phase, checkpoint it:

   ```bash
   python <skill>/scripts/state.py checkpoint --task-id $ARGUMENTS --phase <phase> --status done
   ```

6. Finish with the normal pipeline summary, but only after
   `python <skill>/scripts/guard.py finish --task-id $ARGUMENTS` prints `OK`.

`<skill>` is the base directory reported when the `multi_agent_codegen` skill is
loaded. If `state.py` is unavailable, read and write the state JSON directly.
