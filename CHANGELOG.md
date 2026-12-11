# Changelog

All notable changes to this template are recorded here. The format follows Keep a Changelog
(https://keepachangelog.com/en/1.1.0/); versions follow Semantic Versioning. The version of record
is the `version` field in `package.json`; `README.md` restates it and this file explains it.

## [Unreleased]

## [2.6.0] - 2026-12-11

The fast-reads release. In Claude Code a required read now costs one turn instead of one turn per
page: `CLAUDE.md` imports `knowledge/memory.md`, so both load whole at session start, and every
other required file is read whole with the Read tool, all of a task's files in one message. Other
hosts keep `scripts/read-context`, whose pages now fill their size. Measured on one Windows PC on
2026-12-11: each reader page was a model turn of its own, 3.4 to 4.2 seconds, while the reader
itself ran in 0.12 seconds; three long files (276 KB) took 14 turns and 45 seconds through pages,
against 7 to 8 seconds as whole Reads in one message. Before the fill fix, every full
28,000-byte page carried only 21,000 bytes of text.

### Migration

What an existing operator must act on when taking this release. The procedure is in `SETUP.md`,
section 7, Upgrades.

- Claude Code now loads `knowledge/memory.md` at session start through the import line
  `@knowledge/memory.md` at the end of `CLAUDE.md`. If you renamed or moved your memory file, edit
  that line to its path.
- If `CLAUDE.md` conflicts in the merge, keep the new "Preloaded in Claude Code" section with its
  import line and the new "Complete required reads" and "Keep a context checklist" bullets, then
  put your own wording back around them.
- Claude Code reads a bare `@` followed by text in `CLAUDE.md` or `knowledge/memory.md`, an X
  handle for example, as an import of that path. Put such tokens in backticks; imports skip code
  spans.
- No hook file changed: `.claude/settings.json`, `.codex/hooks.json` and `.grok/hooks/guards.json`
  are as they were, so no host trust needs re-arming.

### Changed

- `CLAUDE.md`: in Claude Code, `CLAUDE.md` and the `knowledge/memory.md` it imports load whole at
  session start and count as read; the import changes how memory arrives, not its precedence.
  Every other required file is read whole with the Read tool, all of a task's files in one message,
  with `allow_large: true` over the default 25,000-token limit where the tool offers it (Claude
  Code 2.1.296 or later). A Read that reports a partial view, and any file over 256 KB, falls back
  to `scripts/read-context` pages at 28,000 bytes. Other hosts keep their 6,000-byte pages. The
  context checklist records "whole, one Read" for a file that arrived whole.
- `scripts/read-context` fills every page but the last to within a few bytes of `--page-bytes`,
  finding the page's end by binary search. Before, an oversized page shrank by quarters, so a full
  page carried at most 4,500 bytes of text at the default 6,000 and 21,000 at 28,000. At the
  default size the template's `CLAUDE.md` now takes 8 pages instead of 10, and `SETUP.md` 12
  instead of 14.
- `scripts/test-read-context` fails when a page other than the last comes up more than 16 bytes
  short of its size.
- The generated `AGENTS.md`, `GEMINI.md` and `.github/copilot-instructions.md` give every paging
  host the default 6,000-byte page and point Claude Code at the contract's whole-file reads. Their
  text comes from `scripts/sync-agent-adapters`.
- `SETUP.md`, section 7: the session-start rhythm says how Claude Code reads, and the upgrade
  commands name v2.6.0.

## [2.5.0] - 2026-12-09

The tool-call guard release. The guard is now a union: the earlier text checks decide first with
their texts unchanged, a command parser runs second and refuses the same destructive git command
or key-file read written another way, one 7-second deadline covers both, and anything the guard
cannot decide is refused. On Windows it also reads Git Bash, 8.3, `~` and junction spellings of a
path. In Claude Code the git check now covers the Monitor and PowerShell tools as well. How it
decides and what it still misses: [`docs/guard.md`](docs/guard.md).

### Migration

What an existing operator must act on when taking this release. The procedure is in `SETUP.md`,
section 7, Upgrades.

- Codex and Grok Build: `.codex/hooks.json` and `.grok/hooks/guards.json` are unchanged, so hook
  trust needs no re-arm.
- Claude Code: the git guard's matcher in `.claude/settings.json` is now `Bash|Monitor|PowerShell`.
  If you edited that block, resolve the conflict and keep all three names.
- The guard refuses more than before. A command your agent ran freely can now be refused, with a
  reason that names the rule or says the guard could not decide. Reword the command, put the work
  in a script file, or run it yourself in a real terminal. `docs/guard.md`, Limits, lists the
  refusals it should not make and the spellings it still does not read.
- Scripts that call `scripts/agent-guard` keep their surfaces and exit codes. `--cwd` is new, and
  `--root` is now honored before the surface name as well as after it.
- The full `scripts/test-git-guard` now takes minutes (35 to 50 on Windows). Run
  `scripts/test-git-guard --quick` while you work and the full suite before a pull request that
  touches the guard. CI runs the full suite in the new workflow `guard-suite.yml`; if you changed
  `ci.yml`, its guard step now runs the quick tier.

### Security

- The tool-call guard is now a union. The earlier text checks run first, word for word, and keep
  their refusal texts; a command parser runs second and refuses the same destructive git command
  or key-file read written another way (substitutions, variables, quoting, redirects, pathspecs
  read from files, unusual git options). One 7-second deadline covers both, inside the hosts'
  10-second hook timeout. A command over 262,144 characters that the earlier checks allow is
  refused as too large before the parser runs; one they refuse keeps their text. A passed
  deadline, an internal error, a malformed envelope or hook input that is not valid UTF-8 JSON
  refuses, a rule of the earlier checks that crashes now refuses instead of passing, and a guard
  that cannot load refuses every guarded call.
  See [`docs/guard.md`](docs/guard.md).
- On Windows, the earlier checks are 2.4.0's, so its readings stay in force as the union's first
  half: Git Bash and Cygwin drive spellings, 8.3 short names, the backslash and `~` readings, and
  the refusal of a non-object envelope, each with its released text. Where there is no alarm
  signal the whole union runs in 2.4.0's worker: a fresh secret per call, only a well-formed answer
  that carries it accepted, and a timeout, a failed worker or any other answer refuses. The parent
  does not load the parser there, and the worker loads the guard package by its path and reads no
  bytecode, so neither a module planted beside the library nor bytecode planted in its
  `__pycache__` runs inside it. 2.4.0's stated Windows limits still hold:
  PowerShell and cmd syntax is not parsed.
- On Windows the parser adds its own readings: the git check reads Windows path words a second time
  as that system reads them and resolves rooted and drive pathspecs and `~` from `HOME`, and the
  env check follows symbolic links by drive and with 8.3 short names expanded, so a read of a
  protected file through a link is refused there as on Linux.
- The git hook now also refuses an envelope with no tool input, an empty object `{}` included, as
  the env hook already did.
- The two hooks, `scripts/agent-guard`, `scripts/agent-mutate` and `scripts/agent-apply-inbox`
  load the guard by its path, ignore modules planted beside them, and keep bytecode only in
  `~/.cache/operator-os/pycache`, made 0700. On Windows they keep none and read none: the cache
  folder is the null device by its absolute name, so bytecode in a folder named `nul` beside the
  caller, or in the package's `__pycache__`, is not read.
- In `.claude/settings.json` the git guard also covers the Monitor tool.
- In `.claude/settings.json` the git guard also covers the PowerShell tool. Its command is judged
  by the same shell reading as any command; PowerShell syntax is still not parsed.
- The guard package's `__init__.py`, which every entry point and the worker load by its path,
  loads each of the package's modules from that module's own `.py` file and from nothing else. A
  folder named like a guard module, a compiled-only file or a file with an extension-module
  suffix, planted in the package folder, is no longer loaded in its place; a module whose source
  file is missing fails to load, and every entry point refuses. A party who can edit tracked
  source, or who controls the hook process's environment or Python path, can still defeat the
  guard.
- On Windows the git check judges more readings of a command, each after the command as written,
  and of each script it hands to a shell: every word whose value, as the shell reads it, starts
  with a Git Bash drive read as a drive, however the word or its prefix is quoted or escaped
  (`/\c/x`, `'/'c/x`, `/"c"/x`); `~` read from `HOME` where that is not the user profile; and all
  readings together. An absolute pathspec that names the working folder by its 8.3 name, with a
  trailing dot or space or with the `\\.\` prefix is a sweep, and so is a bare drive where the
  folder is not known; a pathspec on a network share is not looked up for that. A file
  the command writes and then reads or runs (a working diff applied in reverse, a pathspec file, a
  script) is the same file under another spelling: 8.3 names expanded where the folder exists,
  letter case folded, a Git
  Bash drive read as a drive, in the env check's script reading too.
- On Windows the env check follows a junction to the drive path the system resolves it to, a
  junction onto a volume GUID path (as a volume mounted on a folder has) included, and walks one
  it cannot resolve to a drive as the folder it is, so a glob or a link through a junction that
  reaches a protected file is refused.

### Changed

- `scripts/agent-guard` gains `--cwd` (default: the caller's folder), the folder the command
  parser judges relative paths from, and honors `--root` before or after the surface name; the
  earlier env check still judges relative paths from the root. Surfaces and exit codes are
  unchanged. `scripts/agent-git` passes the bots' working folder.
- `scripts/test-git-guard` gains a `--quick` tier, which both CI jobs, `checks` on Linux and
  `windows` on Windows, run on every push to `main` and every pull request to `main`, beside
  `scripts/test-windows-guards`. A new workflow, `guard-suite.yml`, has two jobs,
  `full-guard-suite` on Linux and `full-guard-suite-windows` on Windows, each running the full
  suite and then `scripts/test-windows-guards` when a change touches the guard library, the hooks,
  the entry points, the wiring files or either suite. A family or case that needs a capability the
  system lacks (an alarm signal, named pipes, a git that opens `/dev/stdin`, the right to create
  symbolic links) is skipped, and the suite prints how many it skipped and why. A skip on a system
  that lacks none of these fails the run, and both Windows jobs fail on a skipped link family. The
  suite prints the number of assertions it ran, and the docs no longer restate it.
- `scripts/test-windows-guards` expects the git hook to refuse an empty object `{}`, where 2.4.0
  allowed it.
- `.codex/hooks.json` and `.grok/hooks/guards.json` are unchanged, so Codex hook trust needs no
  re-arm.

### Fixed

- A command the git check cannot split into words, for example one that ends in an unquoted
  backslash, is refused with the reason "command could not be parsed" instead of "internal error".
  The verdict was a refusal before and stays one.
- `scripts/agent-guard` started from a working folder that no longer exists prints one line saying
  the call is refused and why, and exits 1, instead of a traceback.
- `docs/guard.md` states what `agent-guard --root` answers for a checkout and for a folder without
  Git metadata, and the measured run times of the guard suites.

## [2.4.0] - 2026-12-08

Two things in one release. The operator path (both guards, the git hooks, the doctor, the adapter
generator, `scripts/read-context` and the proposal generator) now works on native Windows under Git
for Windows. The new `windows` CI job exercises the guards, doctor, deadline clock, adapters,
reader, Chrome discovery and line budget. The `run-coding-session` skill now plans and builds with
an interview, a spec and tickets, using seven vendored plan-and-build skills. Existing Codex clones
must re-arm hook trust because `.codex/hooks.json` changed.

It also carries what was merged since 2.3.0: a local outreach report, a detailed weekly brief,
more proposal table options and an optional add-on for a self-hosted Rakazo server.

### Migration

What an existing operator must act on when taking this release. The procedure is in `SETUP.md`,
section 7, Upgrades.

- On Windows, run `git ls-files --eol .githooks/` after either a merge or a patch upgrade. If a hook
  shows `w/crlf`, run both commands in `SETUP.md` section 7 to check out the hooks with LF endings.
- Windows, Python. The git hooks fall back to `python`; the agent guards are started with `python3`
  by the host hook commands and do not fall back. Make sure `python3` is a real Python 3.9 or newer,
  not the Microsoft Store alias, or the guards do not start. `scripts/repo-doctor` prints a soft
  `guard-python3` line when it cannot confirm, within 5 seconds, that `python3` is one.
- Re-arm the changed project hooks in `.codex/hooks.json` through Codex's `/hooks`.
- `run-coding-session` works differently. Its interview has no question cap, a build commits once
  per accepted ticket, and one fresh evaluator judges the finished build. The coding row of the task
  table in `CLAUDE.md` and the skill's summary bullet there both changed; if you edited either,
  resolve the conflict there.
- Seven new skills arrive under `skills/`, with their registry rows and generated adapters. Five of
  them (`grill-me`, `to-spec`, `to-tickets`, `implement`, `setup-matt-pocock-skills`) are marked to
  run only when you ask for them by name or when `run-coding-session` reaches their step; `grilling`
  and `tdd` can be started by the model.
- If your instance has no line budget record, a Claude Code or Codex session asks for a number
  (300 by default) or a decline. Grok Build has no budget prompt at session start. To record either
  answer, run `python3 skills/run-coding-session/scripts/install_loc_budget.py --approve N --by NAME`
  or use `--decline --by NAME`, then commit `knowledge/ops/loc-budget.json`. With approval, the
  installer recognizes an existing hook for this checker. On Windows it updates an old bare script
  command in place to start with `python3`. In Codex, use `/hooks` to trust the user-level
  SessionStart and Stop entries as well as the project hooks.
- A later decline silences installed budget hooks. For permanent removal, keep the decline
  recorded. Delete just the `loc_budget.py` hook entries from Claude Code's `settings.json` and
  Codex's `hooks.json`, and the budget rule pointers from their user-level `CLAUDE.md` and
  `AGENTS.md`, respectively.
- A first push of this template's full history to an empty remote exceeds the 50-commit cap.
  After splitting the range, the scan can refuse older registries with `agent-adapter-check-broken`.
  `SETUP.md` section 5, The escape hatch, item 3, gives the split and the dated exception.
- Existing operators can say “update my operating preferences” to change individual
  settings. Keep your personal files and identity edits when merging. The demo
  tracker stays fictional. See [local outreach setup](SETUP.md#local-outreach-setup).

### Security

- On Windows the env guard allowed two shapes it denies on Linux, and now denies them. A glob scoped
  from `~` slipped through because Python's Windows home lookup ignores `HOME` while bash expands
  `~` from it; on Windows both readings are now scanned. An unquoted backslash path slipped through
  because the POSIX reading drops every unquoted backslash and a drive-anchored glob was never
  treated as absolute, so an 8.3 short spelling was never resolved to the protected long name; on
  Windows a command holding a backslash is now also read with the backslash as a literal separator,
  and drive-anchored globs are resolved like POSIX absolute ones. Both changes only add hits.
  The same 412 assertions in `scripts/test-git-guard` cover Windows and Linux.
- On Windows the env guard checks Git Bash drive-letter paths (`/c/...`, any drive letter in either
  case), Cygwin drive spellings and a protected file's 8.3 short name. Wherever it resolves a
  path, a glob or a `cd` target, the guard also judges the Git Bash reading of it: the path is first
  resolved as a POSIX path from the Git Bash root, so parent segments and the root itself count
  (`/c/../c/...`, `/usr/bin/../../c/...`, `cd /; cat c/...`), and then read as a drive path. A
  short-looking name is found anywhere inside a shell word, not only as a whole word
  (`cat <ENV~1.LOC`, `cat ENV~1.LOC>out.txt`, `echo "$(cat ENV~1.LOC)"`, the backtick form,
  `done<ENV~1.LOC`, `cmd //c "type ENV~1.LOC"`), and one that exists on disk is judged by its real
  long name. A command holding more than 64 distinct short-looking names fails closed instead of
  resolving them all. These readings only add hits, and a file whose name merely looks short is
  judged by its own name.
- Where the platform has no alarm signal (Windows), each guard evaluates in an isolated worker
  process killed at a 7 second budget, below the hosts' 10 second hook timeout. A timeout, a worker
  failure or a malformed answer denies, and the worker only evaluates the call; it never runs the
  user command. The worker is started from the interpreter path, which environment variables such
  as `__PYVENV_LAUNCHER__` can point at another program, so the parent hands the worker a fresh
  random secret on stdin with each call and accepts only a well-formed answer that carries it back;
  any other output, a bare `null` included, denies. Where the alarm signal exists the guards run in
  process as before, with no time budget.
- A party that controls the hook process's environment or Python path can defeat the guards, at this
  release and before it (a module placed on `PYTHONPATH` already could). The guards are a floor
  under command envelopes, not a fence.
- Windows PowerShell 5.1 can prefix hook input with a UTF-8 byte-order mark. Both guards strip one
  leading mark before parsing. They refuse invalid UTF-8, input that Python cannot parse as JSON,
  and a parsed value that is not an object. Python's JSON parser accepts `NaN` and `Infinity`.
- Not verified: Codex and Grok Build actually running the guard hooks on Windows (whether Codex
  honours `commandWindows`, and `.grok/hooks/guards.json` keeps its POSIX-only form); the first
  hosted run of the new `windows` CI job; Python older than 3.13 on Windows.
- The env guard inspects command text. PowerShell and cmd path forms, including extended-length
  paths and administrative shares, can pass. Names assembled at run time can pass on any platform.
  Git Bash mount points other than drive letters and wildcard matches against 8.3 names are also
  outside its coverage. On every platform a wildcard attached to a redirection or inside a quoted
  command string can stay part of one word. For example, the guard can miss the filename the shell
  selects for `cat`'s redirected input. See the filesystem access controls in `SETUP.md` section 5.
- On Windows the guard judges relative names from the repository root, even when the tool's working
  folder is elsewhere. It refuses a protected file's short alias inside a quoted string just as it
  would its literal name. More than 64 distinct short-looking names also trigger a refusal.
  A `cd` to another drive followed by a pattern with `..` can be refused with the reason
  `[internal error, failing closed]`.

### Changed

- `run-coding-session` plans and builds. Section 3 is a `grill-me` interview that asks the whole
  open frontier each round, with no question cap. `to-spec` writes `spec.md` from it, the task
  contract points at the spec, and `to-tickets` cuts tickets whose every criterion names a row of
  the contract's acceptance table. Spec and tickets are files in the task folder (`spec.md`,
  `issues/<NN>-<slug>.md`) unless the operator names an issue tracker. The operator approves the
  ticket breakdown before any build. The session then orchestrates and writes no code: one fresh
  builder subagent per ticket, in blocking order, with a commit per accepted ticket (when the target
  is this operating repository, the session commits, never the builder). One fresh evaluator judges
  the finished build. A short stage table names who plans, builds and evaluates, and at what effort,
  without naming any vendor's model. Nothing the skill had is removed: baseline before questions,
  the frozen contract, protected surfaces, executable gates, fresh-context evaluation, the
  `SELF-VERIFIED` cap and the checkpoint rules. When the operator approved the line budget, N
  covers the whole build.
- The net line budget is installed only on the operator's recorded approval, asked at first setup
  and wired at session start, where it used to be an install the operator ran by hand and agents
  never ran. `install_loc_budget.py` with no argument now runs the ensure step instead of
  installing unconditionally. The default session limit is the approved number, or 300 without an
  approval. A positive `LOC_BUDGET` of up to nine ASCII digits overrides that default. An invalid
  value prints one warning, none from the installer under a declined record, and the checker uses
  the default. The printed approval command and hook
  commands work in Git Bash and Windows PowerShell with an apostrophe in the checkout path.
  Repeating ensure keeps one hook per event on a fresh installation. A Claude rule path containing
  a space gets a sentence in place of the old `@` pointer. With neither host folder present,
  an approved ensure and `--check` print `Line budget: no host folder found.` Ensure exits 0
  and the check exits 1. Edits to Markdown rule files preserve the byte-order mark and line
  endings. Changes to JSON hook settings reserialize the file.
- Installer limits. A replaced Windows file inherits its folder's access rules and can lose explicit
  file permissions. Concurrent installations can lose the first backup. A folder that forbids
  deletion can retain a temporary file and backup. A 4,301-digit integer in JSON can stop the run,
  and Python can write bytecode caches beside the scripts.
- The `run-coding-session` registry trigger, the coding row of the `CLAUDE.md` task table, its skill
  summary bullet, `skills/README.md` and `SETUP.md` say the same thing as the skill.
- On Windows, `scripts/sync-agent-adapters` and `scripts/repo-doctor` take "executable" and "100644"
  from the mode recorded in the git index, because the filesystem has no Unix modes (a path git does
  not track reads as a plain file). Elsewhere the filesystem mode is still the evidence. Both tools
  now build repository-relative paths with forward slashes on every platform.
- On the shipped tree, the staged adapter check uses three `git ls-files` calls to list index
  modes, canonical skills and tracked paths, and one `git cat-file --batch` to read staged content.
- The doctor's result cache is off on Windows, because uid and mode bits cannot prove the cache
  private there; every run scans in full.
- Both git hooks pick `python3`, fall back to `python`, require 3.9 or newer and block with a plain
  message when neither qualifies. They run the doctor with `-X utf8`.
- On Windows the push scan makes its throwaway checkout of each commit with `core.symlinks=false`,
  passed to that one command only, so a tracked symlink no longer needs a privilege most accounts
  lack. The scan still uses the 50-commit cap and now reports when it cannot find Python 3.9 or
  newer on `PATH`.
- `.codex/hooks.json`: each hook gains a `commandWindows` form beside its unchanged POSIX `command`.
  The three session-start hooks end in `; exit 0` there, because PowerShell 5.1 cannot parse `|| true`.
- The vendored library grows from 17 to 24 skills. `CLAUDE.md`, `skills/README.md` and `SETUP.md`
  name the seven new ones, `skills/README.md` and `SETUP.md` carry the count of 24, and `README.md`
  names the new licence file.
- `README.md` and `SETUP.md` section 2 state what runs on native Windows (a new note: Git for
  Windows supplies the shell, the hooks are stored LF, scripts are called as `python
  scripts/<name>`, and what is not verified there). `SETUP.md` section 7 tells a Windows operator to
  check the hooks' line endings after taking a release. `CONTRIBUTING.md` points guard changes at
  the new Windows guard suite.

### Added

- `.gitattributes`, which stores `.githooks/*` with LF line endings, so a checkout with
  `core.autocrlf=true` still writes the hooks LF. Git Bash tolerates a CRLF hook; a Linux shell,
  WSL's included, does not.
- `user_invoked`, one optional boolean on a `skill_adapters` row in `ai/AGENT_ROUTES.json`. True
  writes `disable-model-invocation: true` into the frontmatter of that skill's generated adapters;
  absent or false omits that frontmatter line. A non-boolean is a configuration error naming
  the row, and `--check` reports an adapter that disagrees with its row as stale. Whether a host
  obeys the flag at run time is the host's behaviour and is not tested here.
- Seven vendored skills for planning and building code: `grill-me`, `grilling`, `to-spec`,
  `to-tickets`, `implement`, `tdd` and `setup-matt-pocock-skills`, verbatim from
  github.com/mattpocock/skills at commit `5863806dd4e15c63174bee4e7515a4256792ecfa`, MIT, with the
  upstream licence text at `skills/grilling/LICENSE`. All seven have registry rows on both hosts;
  the five above set `user_invoked`. Each adapter tells agents to read the canonical skill file
  in full. `CLAUDE.md` directs them to the seven local corrections in `skills/VENDORED.md`, which
  also records provenance and the one modification (the added licence file).
- `scripts/test-windows-guards`: worker verdict parity, deny on a stuck, failed or malformed worker
  or on an answer without the call's secret,
  the in-process path where the alarm exists, the byte-order-mark cases through the real hook files,
  and a check that every Codex hook has a Windows form; on Windows only, the native hook boot, a
  stuck worker through the real hook, the backslash and short-name spellings, the two interpreter
  variables that swap the worker for a program printing `null` (through both hooks and
  `scripts/agent-guard`), and a parse of each Windows form by Windows PowerShell itself.
- `scripts/test-agent-adapters` exercises the generator in disposable repositories. It covers
  `user_invoked` on both hosts, invalid flag values, stale adapters, historical vendored adapter text,
  staged checks and the number of Git processes a run starts. Windows cases cover index mode
  repair in a repository created from copied files and preservation of partially staged content.
- The `windows-latest` job runs both guard suites, the doctor, the adapter check and fixtures,
  the line budget tests, `scripts/test-horizon` and a `scripts/read-context` smoke check with
  both slash spellings. Both CI jobs run `scripts/test-doctor-windows` for non-ASCII checkout
  paths, UTF-8 content and closed decision reviews. Its Chrome discovery case runs on Windows.
  Linux also gains `scripts/test-windows-guards` and `scripts/test-agent-adapters`.
- A read-only local CSV or Excel outreach report with dated follow-ups and source gaps.
  Configured trackers also appear in the offline morning brief.
- A detailed weekly business brief with current and prior-week evidence, and optional
  onboarding for local standing orders and tracker settings.
- Custom proposal tables support additional columns and widths. Scope subsections can
  start on a new page, and discussion documents can omit signatures.
- An optional add-on for a self-hosted Rakazo server: `scripts/rakazo-host` for its settings,
  first account, checked backups, restore drill and Docker guard, and `scripts/agent-git`, which
  gives its bots this repo's destructive-git check. Steps and limits in [`docs/rakazo.md`](docs/rakazo.md).
- The line budget approval record, `knowledge/ops/loc-budget.json` (decision, number, date and who),
  one per instance; none ships with the template. `install_loc_budget.py` gains the modes
  `--ensure`, `--approve N --by NAME` and `--decline --by NAME` beside `--check`, and unknown
  arguments or two modes at once are refused. The optional `--by NAME` accepts one name of up
  to 80 printable characters and defaults to `operator`.
- `scripts/loc-budget-ensure`, the session-start entry that runs the ensure step, wired as a third
  `SessionStart` entry in `.claude/settings.json` and `.codex/hooks.json` (with its `commandWindows`
  form). `skills/onboard` gains step E5, which asks for the number or a no and records it.
- The installer tests keep their script copies, homes and approval records in temporary directories
  even when the path contains spaces. The checker tests measure disposable repositories with their
  own session state.

### Fixed

- Replacing a line budget decision keeps the first record in
  `knowledge/ops/loc-budget.json.bak-loc-budget`, which git ignores. If the record write fails, the installer keeps
  the old decision, prints `could not record the line budget in <path>: <error>` and exits 1.
- `loc_budget.py check --base <commit>` measures the working tree from the specified commit
  using the approved line budget. It prints the resolved commit's full hash. An invalid commit
  gives `check --base requires one valid commit` and exit 2.
- On Windows, `python scripts/sync-agent-adapters --write` sets the tracked generator to
  `100755` and tracked generated files to `100644` in the Git index. It lists changed paths
  after `agent-adapters: updated` and preserves the content already staged for each path.
- A push that includes earlier release commits passes the per-commit adapter check because
  `scripts/sync-agent-adapters --check` accepts both versions of the vendored adapter text.
- On Windows, the doctor and deadline clock read and print UTF-8 even with Python's UTF-8 mode
  off. The full scan works from a non-ASCII checkout path, and closed decision reviews drop out
  of both the clock and the doctor's overdue count.
- For a tracked path that leaves the checkout through a Windows directory junction, either slash
  spelling gives exit 1. The only output is `read-context: symlinks are outside this reader's scope`
  on stderr.
- Both PDF generators look for `Google/Chrome/Application/chrome.exe` under `ProgramFiles`,
  `ProgramFiles(x86)` and `LOCALAPPDATA`, in order. An existing `CHROME_BIN` path takes
  precedence. The proposal generator tries its `--chrome` argument first.
- With or without a leading UTF-8 byte-order mark, the git guard denies a non-object JSON value with
  `Blocked by the destructive-git guard. Expected a JSON object [malformed hook input, failing closed]`.
  It still allows an empty object (`{}`).
- The Windows env guard counts each distinct short-looking name once, including input redirection
  targets. A command with 64 such names stays within the cap. At 65 the refusal reason ends in
  `[too many short-looking names to resolve, failing closed]`.
- On a Windows checkout with `core.autocrlf=true` an operator could not regenerate the views or get
  a clean doctor, because both tools read file modes from the filesystem and built backslash paths
  that matched nothing. The fixes are under Changed.
- `.githooks/pre-push` called `python3` only, so on a machine with just `python` every pushed commit
  was blocked.
- `scripts/sync-agent-adapters` decoded staged files with the machine's code page unless Python ran
  in UTF-8 mode, so on a Windows machine whose code page cannot decode a shipped skill (an ordinary
  Western install among them) every commit was refused as `agent-adapter-check-broken`. It now
  reads and writes UTF-8 on every locale; a file that is not UTF-8 is still refused.
- The net line budget's `check` crashed printing its report on a console that cannot show the
  delta sign. It now prints a substitute character there, with the same exit codes.
- `scripts/read-context` refused a nested path in forward slashes on Windows. Either slash spelling
  is now accepted, and absolute, drive-anchored, root-relative, parent-escaping and non-canonical
  paths are still refused.
- The proposal generator handed Chrome `file://` plus a path, which is not a file address on Windows
  and breaks on a space or `#` in the path. It now uses `pathToFileURL`, as the invoice generator
  already did.
- Expired reference pages have their own section in the deadline clock. Use
  `scripts/horizon --pages` to list them.
- The net line budget counts end-to-end browser specs as tests, which are reported, not budgeted.
  Files under an `e2e/` directory and files named `*.e2e.ts` or `*.e2e.tsx` used to count as source,
  so one new spec could push a coding session over its budget.

## [2.3.0] - 2026-10-21

A sync of fixes and capabilities from the operating repo this template is drawn from: a third host,
a shared guard library, new evidence tools, four first-party skills and a research doctrine rebuild.
Existing Codex clones must re-arm hook trust because `.codex/hooks.json` changed; Grok Build needs
folder trust once (`grok --trust`).

### Migration

What an existing operator must act on when taking this release. The procedure is in `SETUP.md`,
section 7, Upgrades.

- Invoice schedules need exactly one row flagged `current: true`. The generator now rejects a
  schedule with none or with more than one, so set the flag on the live row before the next invoice.
- `scripts/llm-draft` reads new key names, which the committed example key file now lists. Copy
  the ones you use into your local key file yourself; no agent opens either file.
- The net line budget for agent coding sessions is opt-in. Nothing changes until you run
  `python3 skills/run-coding-session/scripts/install_loc_budget.py` yourself.
- Two new places carry your name and need it after the merge: the `OPERATOR` constant in
  `scripts/artifact-receipt-check` is compared with the `actor` of every approval receipt (see
  `SETUP.md` section 3d-bis), and the `.grok/agents/` views name the operator in their prompts.
  Re-running the `skills/onboard` rebrand sweep covers both.

### Security

- Hardened `.claude/hooks/deny-env-access.py` across target fields, scoped glob selectors, maps,
  lists, bounded shell reconstruction and patch target headers. Malformed envelopes now fail closed,
  while known prose and code fields remain writable.
- Claude Code, Codex and Grok Build now route every tool name through the env guard.
- The env guard protects the key files in the primary checkout and in every linked worktree, and
  fails closed on malformed `.git` metadata. Dot-segment globs are normalized before matching.
  Quoted-delimiter heredoc bodies no longer false-deny, and a fail-closed deny carries a neutral
  reason that says no protected path was matched.
- Both hook adapters fail closed when the guard library cannot load, and the git guard now denies
  invalid hook JSON instead of crashing open.
- `.githooks/pre-push` sets `umask 022`, so the scan worktree's files are 0644 under any caller umask.

### Changed

- Guard logic moved to `scripts/lib/agent_guards`, with thin hook adapters under `.claude/hooks/`.
  `scripts/test-git-guard` expanded from 132 to 412 assertions, including all three host wiring
  files, malformed envelopes, near-miss false-positive controls and library-hook parity.
- `research-doctrine` rebuilt as a self-routing assurance protocol: no Mode or Phase declaration,
  atomic coverage, assurance classes L0-L3, and a Closure Ledger the producing context cannot raise
  past `INCOMPLETE`. `skills/research-doctrine/README.md` and `references/agentic-harness.md` removed.
- `scripts/repo-doctor`: a successful no-argument run is cached outside the repo, in
  `~/.cache/operator-os-repo-doctor/`, behind a fingerprint of the tree, git state, environment,
  interpreter and Codex user config. Any argument or change bypasses the cache; the new `--uncached`
  flag forces a full scan. The tombstone scan prefilters on an ASCII anchor before regex work.
- `CLAUDE.md`: required reads go through `scripts/read-context` with a context checklist; the
  decision ledger is read through `scripts/ledger-index`; new rules for grounding recommendations,
  ask before assert, verified absence and `eoc` closeout; the ratchet rule is replaced by fixing an
  error class through single-sourcing the fact; the pre-send checklist gains the approval receipt and
  the exact-bytes check.
- The generated `AGENTS.md` names Codex and Grok Build as owning `/plan`.

### Added

- Grok Build host layer (`.grok/`: config, hooks, three agent views). See `.grok/README.md`.
- `scripts/read-context`, a paged reader for tracked Markdown and text, and `scripts/ledger-index`,
  a pointer index over `ai/DECISIONS.md` and `ai/ERRORS.md`.
- `scripts/artifact-receipt-check`: approval and transition receipts that bind a send to the exact
  bytes approved.
- `scripts/agent-guard`, a CLI over the guard library.
- `scripts/extract-pdf-text`, `scripts/transcribe-media`, `scripts/scan-transcript-loops` and
  `scripts/llm-draft`.
- `scripts/x-fetch` `--article`, `--include-replies` and `--via timeline|search`; `scripts/li-fetch`
  batch requests, `--gate` and `--balance`.
- Invoice generator: exact minor-unit arithmetic and currency validation before any output, and
  `--check-data <data.json>` to validate without Chrome. Proposal data option `signatureLines: false`.
- Skills: `run-coding-session` (repo baseline, task contract, fresh-context evaluation, opt-in net
  line budget), `decision-gauntlet`, `call-debrief`, `deep-research`.
- Verified-absence record validator (`skills/research-doctrine/scripts/validate_absence_records.py`)
  and its fixture suite.
- Remote-host bookkeeping pipeline: `scripts/agent-mutate` applies a required patch to licensed
  skill paths only, from a clean listed-path start, and commits only with `core.hooksPath=.githooks`;
  judgment or owner-file proposals land in `outputs/inbox/`, and `scripts/agent-apply-inbox` applies
  them only from a TTY after an APPROVED file whose `bundle_sha256` matches. Owner:
  `knowledge/ops/remote-agent-hosts.md`.
- CI runs the new test suites.

### Fixed

- The invoice schedule now requires exactly one row flagged `current: true`.

## [2.2.0] - 2026-08-19

The first-hour pass for non-technical operators. No change to the operating contract's doctrine;
the machinery is the same, the way in is new.

### Added
- `GUIDE.md`: the front door for a solo operator who is not technical and runs the OS through an
  AI coding agent. Plain words, one action per step, the real output quoted after each step.
- `skills/onboard/`: agent-run setup. The operator says "Set up Operator OS for me."; the skill
  runs the first-run steps, interviews the operator one plain question at a time (name, business
  and billing entity, email, what you sell, who you sell to, how you charge, channels, voice,
  invoice prefix, currency, timezone, optional tools; "skip" is an allowed answer), does the rebrand and the demo
  wipe, verifies with the scripts, makes the first commit, and ends with a plain summary. Bank and
  wire details are never typed into the chat; the skill names the one local file to fill in by hand.
  Discoverable as `/onboard` in Claude Code and `$onboard` in Codex through the generated adapters.

### Changed
- `README.md` first screen rewritten for the reader: what it is in plain words, who it is for
  (now including non-technical operators, with the agent doing the technical work), `GUIDE.md`
  as the first pointer, `SETUP.md` as the long version, what you get in five bullets. The builder
  sections below keep their facts and open with a readable sentence.
- `SETUP.md` is now the reference: a banner at the top points first-time setup at `GUIDE.md`, and
  section 2 names the `onboard` skill as the supported hand-to-agent path.
- `package.json` version 2.2.0.
- After a scripted walk of `GUIDE.md` by a fictional non-technical operator: the onboard skill
  now names every demo invoice-number string in the invoice skill (the four copies of the demo
  ledger's next number and the two format strings), runs the tree-wide proof grep at E4 after the wipe and the generator pass
  instead of right after the sweep, deletes the self-describing "Template note" section in
  `ai/DECISIONS.md` with the demo rows, and tells the agent to regenerate the adapters and rerun
  `scripts/money` before the E4 doctor run. `GUIDE.md` day 1 says where the plan lands, day 3 says
  to add the client before the first proposal, and section 8 says to ignore the checker's
  "escape hatch" wording. The daily-log skill states the day-file shape, since a wiped repo
  ships no example.

## [2.1.0] - 2026-08-19

Public-release hardening pass. No change to the operating contract's doctrine; every item is a
guard, a host layer, a notice or a doc made true.

### Added
- `LICENSE` (MIT) for the first-party code and prose; `package.json` gains `version` and `license`.
- `.claude/hooks/deny-destructive-git.py`: PreToolUse guard denying no-verify commits and pushes,
  sweep staging, hard resets, forced cleans, worktree-discarding checkout, restore and switch forms,
  branch force-deletes and forced or deleting pushes.
- `scripts/test-git-guard`: the fixture suite that proves both PreToolUse guards still fire.
- `.codex/` host layer: config, hook wiring for the same guard scripts, agent mirrors, plus the
  `codex-parity` doctor check that keeps the two host layers wired identically.
- Skill adapters for every skill (`.agents/skills/`, `.claude/skills/`) generated from a
  `skill_adapters` registry in `ai/AGENT_ROUTES.json`; the generator refuses an adapter whose
  canonical `SKILL.md` lacks `name` and `description` frontmatter.
- `skills/hard-task/` and `skills/harvest/` as skills both hosts can run; the Claude command files
  are now thin pointers.
- `CHANGELOG.md`, `CONTRIBUTING.md`, `SECURITY.md`, `.github/ISSUE_TEMPLATE/`.
- A non-Keychain passphrase path for `scripts/backup-sensitive`, so the backup runs off macOS.

### Changed
- `.claude/hooks/deny-env-access.py` updated to the current regex set (redirects, brace expansion
  and dot-glob spellings are now denied).
- `skills/prospect-brief/SKILL.md` gains `name` and `description` frontmatter so skills hosts can
  discover it.
- `skills/NOTICE-mengto.md` rewritten to describe only the four MengTo-origin skills that ship.
- `skills/VENDORED.md` rewritten as a per-item provenance and licence table; the ten skills whose
  only licence evidence is an upstream README word are recorded as exactly that.
- `README.md`, `SETUP.md`, `CLAUDE.md`: node named as a requirement (both PDF generators are
  JavaScript); platform statement made honest (macOS reference, Linux substitutes noted, Windows
  via WSL); secrets-scanner scope and the floor-not-fence nature of command-string guards stated;
  hosts paragraph rewritten (Claude Code first-class, Codex via `.codex/` plus `$skill` adapters,
  Gemini and Copilot instruction views); default branch `main`; version, support, running-cost and
  who-this-is-for lines added.
- The PDF generators look for Chrome or Chromium on the default Linux paths as well as macOS, and
  honour `CHROME_BIN`.
- The pre-push hook no longer hardcodes a macOS temp directory.
- `scripts/reddit-scan --help` prints help instead of starting a live scan.

### Fixed
- First-run false alarms on a fresh clone: `money-drift` no longer fires from checkout mtime order,
  and the demo's `**Due:**` lines no longer trip `clock-chronic` on day one.
- Demo `Stale after` dates handled so the demo does not rot in an adopter's clone.

## [2.0.0] - 2026-08-04

The v2 template: the machinery of a solo-operator business OS (operating contract, precedence
order, routing table, guardrail scripts, git hooks, document generators, daily-log, prospect-brief,
research-doctrine, business-profile-creator, the vendored craft library, the font licences) plus a
fictional worked example (Sam Rivera / Northwind Labs) so every path runs end to end on a fresh
clone.
