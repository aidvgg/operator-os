# Changelog

All notable changes to this template are recorded here. The format follows Keep a Changelog
(https://keepachangelog.com/en/1.1.0/); versions follow Semantic Versioning. The version of record
is the `version` field in `package.json`; `README.md` restates it and this file explains it.

## [Unreleased]

## [2.4.0] - 2026-11-14

Two things in one release. The operator path (both guards, the git hooks, the doctor, the adapter
generator, `scripts/read-context` and the proposal generator) now works on native Windows under Git
for Windows, and a new `windows` CI job runs its checks. And `run-coding-session` now plans and
builds with an interview, a spec and tickets, using seven vendored plan-and-build skills. Existing
Codex clones must re-arm hook trust because `.codex/hooks.json` changed.

It also carries what was merged since 2.3.0: a local outreach report, a detailed weekly brief,
more proposal table options and an optional add-on for a self-hosted Rakazo server.

### Migration

What an existing operator must act on when taking this release. The procedure is in `SETUP.md`,
section 7, Upgrades.

- Windows, hook line endings. After merging the tag the hooks are already stored LF and no step is
  needed. After the patch path (a copy with no shared history), run `git ls-files --eol .githooks/`
  and, if any line does not show `w/lf`, run the two commands `SETUP.md` section 7 step 3 gives.
- Windows, Python. The git hooks fall back to `python`; the agent guards are started with `python3`
  by the host hook commands and do not fall back. Make sure `python3` is a real Python 3.9 or newer,
  not the Microsoft Store alias, or the guards do not start. `scripts/repo-doctor` prints a soft
  `guard-python3` line when it cannot confirm, within 5 seconds, that `python3` is one.
- Codex: `.codex/hooks.json` changed, so re-arm hook trust in `/hooks` (step 7 of the procedure).
- `run-coding-session` works differently. Its interview has no question cap, a build commits once
  per accepted ticket, and one fresh evaluator judges the finished build. The coding row of the task
  table in `CLAUDE.md` and the skill's summary bullet there both changed; if you edited either,
  resolve the conflict there.
- Seven new skills arrive under `skills/`, with their registry rows and generated adapters. Five of
  them (`grill-me`, `to-spec`, `to-tickets`, `implement`, `setup-matt-pocock-skills`) are marked to
  run only when you ask for them by name or when `run-coding-session` reaches their step; `grilling`
  and `tdd` can be started by the model.
- The net line budget now asks. Your instance has no approval record yet, so the next session's
  start prints one line telling the agent to ask you for a budget number (300 is the default) or a
  no. Answer it, or record it yourself with
  `python3 skills/run-coding-session/scripts/install_loc_budget.py --approve N --by NAME` or
  `--decline --by NAME`, and commit `knowledge/ops/loc-budget.json`. An approved record wires what is
  missing on each machine at its next session start; a hand install from an earlier release is
  recognised and not duplicated. A decline leaves an earlier hand install in place; remove its hooks
  and pointers by hand if you want it gone. The Codex session-start entry is part of the
  `.codex/hooks.json` change above, so the one re-arm of hook trust covers it. One budget covers
  the whole build, every ticket together.
- First publish. Pushing the template's whole history to an empty remote for the first time is
  refused by the push scan on older commits (`agent-adapter-check-broken`), on every platform.
  `SETUP.md` section 5, The escape hatch, item 3, has the sanctioned remedy.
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
  `scripts/test-git-guard` is unchanged and passes all 412 assertions on Windows and Linux.
- On Windows the env guard also allowed a key-file path spelled the way Git Bash and Cygwin spell a
  drive (`/c/...`, any drive letter in either case, `/cygdrive/c/...` and `/proc/cygdrive/c/...`) or
  by the file's 8.3 short name (such as `ENV~1.LOC`); it now denies them. Wherever it resolves a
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
- Both guard hooks read their input as strict UTF-8 and drop one leading byte-order mark. Windows
  PowerShell 5.1, which Codex runs hooks through on Windows, puts that mark before hook input, so
  both guards had denied every Codex call there. A marked envelope now gets the verdict of the same
  envelope without the mark; every other malformed input still denies, including invalid UTF-8, a
  mid-body mark, a UTF-16 body and an empty body. Input with two marks (PowerShell set to UTF-8
  output) still denies.
- Not verified: Codex and Grok Build actually running the guard hooks on Windows (whether Codex
  honours `commandWindows`, and `.grok/hooks/guards.json` keeps its POSIX-only form); the first
  hosted run of the new `windows` CI job; Python older than 3.13 on Windows.
- The env guard is a floor under command envelopes, not a fence. It reads a command the way a POSIX
  shell would, plus on Windows the literal-backslash, Git Bash and short-name readings above. These
  classes of spelling stay outside it, one example each: PowerShell and cmd syntax is not parsed, so
  their own path forms pass, the extended-length (`\\?\C:\...`) and administrative-share
  (`\\localhost\C$\...`) spellings among them; a name or path built at run time by a variable, a
  command or arithmetic substitution or a path-joining command is not resolved, on every platform
  (`cat "$(pwd)"/.e*`); Git Bash mount points other than the drive letters are not mapped (`/tmp/...`
  for a checkout under the Windows temp folder); and a wildcard written against a short name is not
  resolved (`cat ENV~1.*`). The floor-not-fence limit in `SETUP.md` section 5 applies.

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
  installing. The checker's default budget is the approved number, and 300 without an approved
  record; a `LOC_BUDGET` value that is not a whole number from 1 to 999999999 is ignored with one
  line. The installed hook command names `python3`, so it starts under Windows PowerShell as well as
  Git Bash, and the hook accepts input that begins with a byte-order mark. A rule path holding a
  space gets a plain-sentence pointer in `~/.claude/CLAUDE.md`, because an `@` import stops at
  whitespace. Each user-level file is handled on its own: the first backup is kept, and a file that
  cannot be read, parsed or written is skipped with one line that gives the true reason. A change is
  written in full beside the file and then moved into place, so a failed write leaves the file
  byte-identical, with no new backup or temporary file beside it. `SETUP.md`,
  `CLAUDE.md`, `skills/README.md` and the skill and its reference say the same.
- The `run-coding-session` registry trigger, the coding row of the `CLAUDE.md` task table, its skill
  summary bullet, `skills/README.md` and `SETUP.md` say the same thing as the skill.
- On Windows, `scripts/sync-agent-adapters` and `scripts/repo-doctor` take "executable" and "100644"
  from the mode recorded in the git index, because the filesystem has no Unix modes (a path git does
  not track reads as a plain file). Elsewhere the filesystem mode is still the evidence. Both tools
  now build repository-relative paths with forward slashes on every platform.
- `scripts/sync-agent-adapters` reads the git index once per run and every staged file through one
  `git cat-file` process, so a check starts a fixed handful of git processes instead of several per
  generated surface. A git process costs tens of milliseconds on Windows, and the per-surface reads
  had put the staged check past the doctor's 10 second budget, which blocked commits there.
- The doctor's result cache is off on Windows, because uid and mode bits cannot prove the cache
  private there; every run scans in full.
- Both git hooks pick `python3`, fall back to `python`, require 3.9 or newer and block with a plain
  message when neither qualifies. They run the doctor with `-X utf8`.
- On Windows the push scan makes its throwaway checkout of each commit with `core.symlinks=false`,
  passed to that one command only, so a tracked symlink no longer needs a privilege most accounts
  lack. The live tree's setting, the range, the 50-commit cap and every exit message are unchanged.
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
  absent or false renders the same bytes as before. A non-boolean is a configuration error naming
  the row, and `--check` reports an adapter that disagrees with its row as stale. Whether a host
  obeys the flag at run time is the host's behaviour and is not tested here.
- Seven vendored skills for planning and building code: `grill-me`, `grilling`, `to-spec`,
  `to-tickets`, `implement`, `tdd` and `setup-matt-pocock-skills`, verbatim from
  github.com/mattpocock/skills at commit `5863806dd4e15c63174bee4e7515a4256792ecfa`, MIT, with the
  upstream licence text at `skills/grilling/LICENSE`. All seven have registry rows on both hosts;
  the five above set `user_invoked`. `skills/VENDORED.md` holds their provenance, the one
  modification (the added licence file) and seven local corrections that say how this repository
  reads them.
- `scripts/test-windows-guards`: worker verdict parity, deny on a stuck, failed or malformed worker
  or on an answer without the call's secret,
  the in-process path where the alarm exists, the byte-order-mark cases through the real hook files,
  and a check that every Codex hook has a Windows form; on Windows only, the native hook boot, a
  stuck worker through the real hook, the backslash and short-name spellings, the two interpreter
  variables that swap the worker for a program printing `null` (through both hooks and
  `scripts/agent-guard`), and a parse of each Windows form by Windows PowerShell itself.
- `scripts/test-agent-adapters`: drives the generator's command line on a throwaway copy of the
  repository for the `user_invoked` flag (rendered on both hosts, malformed values rejected,
  disagreement caught, unflagged rows unchanged, flagged rows carrying it), the Windows mode
  rule, the verdicts of the staged check, and a cap on the git processes one run may start.
- A `windows` CI job on `windows-latest`: the guard suite, the Windows guard suite, the doctor, the
  adapter check, the adapter suite and a `scripts/read-context` smoke in both slash spellings. The
  developer suites that need symlink privilege, `os.getuid` or the Unix-only `termios` module, or
  that start an extensionless script or shell stub as a program, stay Linux-only, and the workflow
  names them. The Linux job keeps every step and gains the two new suites.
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
  arguments or two modes at once are refused. NAME is given once, in at most 80 printable
  characters.
- `scripts/loc-budget-ensure`, the session-start entry that runs the ensure step, wired as a third
  `SessionStart` entry in `.claude/settings.json` and `.codex/hooks.json` (with its `commandWindows`
  form). `skills/onboard` gains step E5, which asks for the number or a no and records it.
- `skills/run-coding-session/scripts/test_install_loc_budget.py`, and new cases in
  `test_loc_budget.py`, all run against a throwaway home folder and record.

### Fixed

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
