# Agent Instructions

## Read first, every session

1. PROJECT_STATUS.md
2. AI_SESSION_HANDOFF.md
3. DEVELOPMENT_RULES.md
4. The docs/ files related to the task

## Rules of work

- Work only on the current phase in PROJECT_STATUS.md.
- Propose a short plan and wait for approval before changing code.
- Ask when a business rule is missing. Do not invent tax, discount or credit rules.
- Check DECISION_LOG.md. Items marked Proposed need approval before use.
- Do not add features listed as later in docs/ROADMAP.md.
- Do not start the next phase until its exit test passes and the owner approves.

## Git workflow (mandatory)

- Before editing code or project documentation, fetch the latest GitHub state and create or switch to a new working branch based on the latest `main`. Never make changes or commits directly on `main`.
- After each successful, coherent code or documentation change, commit it and push the working branch to GitHub. Include the required Co-authored-by trailer in commit messages.
- After pushing, fetch the branch and verify the local branch is synchronized with its GitHub remote before continuing.
- If a push is rejected or synchronization would require overwriting remote work, stop and resolve the divergence safely; never force-push or discard others' changes.
- Keep secrets, local environments, and generated databases out of commits.

## End of every session

- Update PROJECT_STATUS.md.
- Add an entry to AI_SESSION_HANDOFF.md.
- Record new decisions in docs/DECISION_LOG.md.
