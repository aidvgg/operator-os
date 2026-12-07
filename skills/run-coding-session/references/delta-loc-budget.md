# ΔLOC budget

First setup asks the operator for a number or a decline. Approval makes N the limit for a coding
task, including a build spread across several sessions. Claude Code and Codex can enforce it at
session start and during work in a target repository. N counts net non-blank source lines.

    ΔLOC = LOC(added) - LOC(removed) <= N

- **N defaults to the number the operator approved** in `loc-budget.json` under this repository's
  `knowledge/ops/`, and to 300 only when no approved record exists. Only the user sets
  or raises N. When a task contract exists, record N in it.
- **Counted files.** Code files and extensionless shebang scripts count, including untracked source
  and configuration written in a counted language such as JavaScript. Tests are reported
  separately. The checker excludes HTML, CSS, documentation, data formats and its listed
  dependency, build, vendor and temporary directories.
- **Finish the work.** Implement end to end. The check fails on a net increase in placeholder
  markers across counted non-test source files.
- **Growth is not free.** Before adding a helper, abstraction, adapter, compatibility layer or
  special-case branch, look for the smaller design.
- **Pay for growth with deletion.** When the change cannot fit, remove what it made obsolete: old
  paths, duplicated logic, superseded abstractions, compatibility code, dead branches. Replace the old
  behavior instead of wrapping it in a new condition.
- **No gaming.** Never fit the budget by cutting tests, error handling or required behavior, or by
  squeezing code onto fewer lines.
- **Measure before ending a turn:** run
  `python3 skills/run-coding-session/scripts/loc_budget.py check --repo <target>`, the script path
  relative to the operator repository root and `<target>` the absolute path of the repo under work.
  A plain check uses the latest live session baseline for that repo, or HEAD without a live session.
  For a build spanning builder sessions, run
  `python3 skills/run-coding-session/scripts/loc_budget.py check --base <commit> --repo <target>`
  with the build's original base commit. This measures the working tree, including committed tickets
  and untracked source, against that commit. Exit 1 means the line or marker limit was exceeded.
- **If it truly cannot fit,** stop and give the user the measured ΔLOC and the N you need. Run
  `loc_budget.py set N` only after the user names N. Run `loc_budget.py reset` only after a task is
  accepted and committed, to start the next task's budget.

Claude Code and Codex run `scripts/loc-budget-ensure` at session start. If `loc-budget.json` is
absent under `knowledge/ops/`, it asks the agent to get a decision. Record the answer with
`install_loc_budget.py --approve N --by NAME` or `--decline --by NAME`. A decline silences
previously installed budget hooks. With approval, the installer wires the host directories it
finds. Use `--check` to inspect the wiring.

- Claude Code uses `~/.claude/CLAUDE.md` for the rule pointer and `~/.claude/settings.json` for
  SessionStart, PreToolUse on edit tools and Stop.
- Codex uses `AGENTS.md` for the pointer and `hooks.json` for SessionStart and Stop under
  `CODEX_HOME`, or `~/.codex` by default. Trust the user-level entries in `/hooks`.

The installer preserves existing Markdown bytes when adding a pointer, including a leading
byte-order mark and the file's line endings. It reserializes changed JSON hook settings, so
indentation and escape spellings can change. The first backup of an existing file is named
`<file>.bak-loc-budget`. Each replacement is prepared beside the target before being moved into
place. See the installer limits in the 2.4.0 changelog. The Stop hook blocks up to twice per
overrun before handing the decision to the user. Claude Code checks repositories where the
session used an edit tool.
