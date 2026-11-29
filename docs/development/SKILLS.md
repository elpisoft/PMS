# Project skills

Claude Code skills that belong to this project. Each one lives in `.claude/skills/<name>/SKILL.md`, and Claude Code loads it for any session opened in this repository. To run one, type `/<name>`, or ask for the task it covers and Claude picks it.

Add a row whenever a skill is added, changed or removed, and record the change in [CHANGELOG.md](CHANGELOG.md).

| Skill | File | Use it for | Output | Added |
|---|---|---|---|---|
| `research` | [.claude/skills/research/SKILL.md](../../.claude/skills/research/SKILL.md) | Researching apps, competitors, clinical instruments, standards or vendors, and comparing them with Malasakit | A dated, sourced note in `docs/research/<topic>/`, plus a CHANGELOG entry (Proposed) | 2026-11-28 |

## Rules for project skills
- A skill follows `CLAUDE.md`: the documentation rule, the 12-hour time rule, and no secrets or patient data.
- Keep each skill to one job. The file says when to use it and what it produces.
- Research skills only record findings. Building anything still needs the user's approval.
