---
description: Run the pipeline and open a pull request with the verified result
agent: multi-agent-orchestrator
---

Run the full multi-agent pipeline for `$ARGUMENTS`, then ship the result as a
pull request.

1. Pick an 8-character task id and checkpoint the run as usual.
2. Run every phase through `acceptance`. Do not ship if `verify` reports `fail`
   and do not ship unless `scripts/guard.py finish` prints `OK`.
3. Create the branch, commit, push and open the PR with the skill helper:

   ```bash
   python <skill>/scripts/ship.py --task-id <id> --title "<short title>" \
     --verification "tests: <result>"
   ```

4. Return the PR URL.

Never push to the default branch. If the helper is unavailable, use `git
checkout -b multi-agent/<id>`, `git add -A`, `git commit`, `git push -u origin
<branch>` and `gh pr create` directly.
