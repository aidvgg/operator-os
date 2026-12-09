# The tool-call guard

This file is the one owner of how the guard decides: where it lives, what it refuses, the order its
two halves run in, where they run on each system, when it refuses because it cannot decide, how
its entry points start, how to run its suites and what it still gets wrong. Other docs point here in a line or two; change the facts
here, not there.

The guard screens an agent's tool call before the host runs it. It has two jobs:

- **Destructive git.** It refuses no-verify commits and pushes, sweep staging (`add -A`, `--all`,
  bare-dot adds, `commit -a`), hard resets, forced cleans, worktree-discarding checkout, restore
  and switch forms, branch force-deletes, and forced, mirror or deleting pushes. Plain `git push`
  stays open, because the commit protocol in `CLAUDE.md` needs it and the pre-push doctor scans
  what it sends. The trace is the explicit-path staging rule and the "Agents and the live tree"
  bullet in `CLAUDE.md`: those are the prose containment, and this check is their mechanical floor.
- **Secret files.** It refuses a tool call that targets the gitignored key files at the repo root,
  in the primary checkout and in every linked worktree, whether named directly, selected through a
  glob, or reached through the bounded shell forms it recognizes (redirects, substitutions, globs,
  symlinks, changed folders). The wrapper scripts load keys inside their own process, so
  an agent calls the scripts and never needs the files. Agents may still write prose or code that
  discusses the control.

## Where it lives

| Piece | Path | What it is |
|---|---|---|
| Library | `scripts/lib/agent_guards/` | Every rule and every refusal text. `bounded` is the one entry: the check and envelope functions the package exports are its own. `union` runs the two halves. `legacy_git` and `legacy_env` are the earlier checks, `git` and `env` the command parser, `common` the envelope helpers both halves share. `mutate_pipeline.py` is the bookkeeping write pipeline for remote hosts. |
| Hooks | `.claude/hooks/deny-destructive-git.py`, `.claude/hooks/deny-env-access.py` | Thin standard-input adapters over the library, wired as PreToolUse hooks on every local host. |
| Command line | `scripts/agent-guard` | The same checks for scripts and for hosts without hooks. `scripts/agent-mutate`, `scripts/agent-apply-inbox` and `scripts/agent-git` go through it. |
| Suites | `scripts/test-git-guard`, `scripts/test-windows-guards` | The first drives the hooks as subprocesses and the library in-process, and holds both to the same verdicts and texts. The second proves the worker and the Windows readings. |

There is one library and one set of refusal texts. The hooks and the command line never carry rules
of their own, so a new rule goes into the library once and every surface gets it.

## How it decides

Each guarded call goes through these steps, in order.

1. **Read the envelope.** Claude Code and Codex send snake_case (`tool_name`, `tool_input`) with
   shell calls as `Bash` (in Claude Code also `Monitor` and `PowerShell`); Grok Build sends camelCase (`toolName`, `toolInput`) with shell calls as
   `run_terminal_command`. Every rule is judged alike on all three once the envelope is normalized.
   Hook input must be strict UTF-8 JSON; one leading byte-order mark is dropped, because a Windows
   PowerShell pipe can add one. An envelope that is not an object, or that has no tool input, is
   refused by both hooks. So is a git command that is neither a string nor a list of strings.
2. **The earlier checks run first.** These are the released text-matching checks, kept word for
   word, with their Windows readings. On Windows the env check also reads Git Bash drive paths
   (`/c/...`, any drive letter in either case) and Cygwin drive spellings, first as POSIX paths from
   the Git Bash root and then as drive paths. It resolves a protected file's 8.3 short name to its
   long name, wherever the short-looking name sits inside a shell word, and fails closed on more
   than 64 distinct short-looking names. It also reads a command that holds a backslash with the
   backslash as a literal separator, scans both readings of `~` (the `HOME` variable and Python's
   home lookup), and resolves drive-anchored globs like absolute ones. These readings only add
   refusals. When the earlier checks refuse, their refusal is the answer and its text is unchanged,
   so notes and bot handling written against those texts stay true. They judge a relative name in
   a shell command from the repository root, and one in a path field from the envelope's folder.
3. **Check the size.** A command over 262,144 characters that the earlier checks allow is refused
   as too large to check in time, with a reason that says to split it. One they refuse keeps their
   text.
4. **The command parser runs last**, and only when the earlier checks allow. It judges relative
   names from the envelope's folder. It reads the command as a shell would: pipes, groups,
   command substitutions, variables, heredocs, redirects,
   quoting, git's global options and each subcommand's own options, and pathspecs read from files.
   It closes the misses of text matching, the same destructive command written another way. It can
   only add refusals; it never turns a refusal of the earlier checks into an allow. On Windows the
   git check judges further readings of the command after the command as written: one with each
   Windows path word quoted as that system reads it (a drive path with backslashes, and Git Bash's
   `/c/...` spelling as a drive path); one with every word whose value, as the shell reads it,
   starts with a Git Bash drive read as that drive, however the word or its prefix is quoted or
   escaped (`"/c/x"`, `/\c/x`, `'/'c/x`, `/"c"/x`), and every Git Bash drive that starts a word
   inside quotes; one with `~` read from `HOME`, as Git Bash reads it, where that is not the user
   profile; and one with all of these together. A script the command hands to a shell is read
   the same ways. A reading that cannot be parsed is dropped and the others stand. It resolves
   rooted and drive pathspecs from the working folder, drive and all. When it checks an absolute
   pathspec on a drive, rooted or behind the `\\.\` or `\\?\` prefix for a sweep it also compares
   the pattern and the working folder after the system resolves both, where the path exists, so
   the folder's 8.3 name, a trailing dot or space and the `\\.\` prefix name the same folder; a
   pathspec on a network share is not looked up there; it reads `~` there both from `HOME` and
   from the user profile; and a bare drive (`C:`)
   means the current folder on that drive, a sweep whether that folder is known or not. A file the
   command writes and then reads or runs (a working diff applied in reverse, a pathspec file, a
   script) is the same file under another spelling: 8.3 names are expanded where the folder
   exists, letter case is folded, and a Git Bash drive is read as a drive. The env check matches a
   script file the same way, Git Bash drives with a quoted or escaped prefix included, and
   follows symbolic links by drive and with 8.3 short names expanded, and each junction to the
   drive path the system resolves it to (a junction onto a volume GUID path, as a volume mounted
   on a folder has, included; one the system cannot resolve to a drive is walked as the folder it
   is), so a read of a protected file named through a link or a junction, a glob through one
   included, is refused on Windows as on Linux. These readings only add refusals.
   What they do not read is listed under Limits.
5. **One deadline covers both halves.** Seven seconds, inside the 10-second hook timeout every host
   is wired with.

### Where it runs

Every guarded call enters through `bounded`, from the hooks, from `scripts/agent-guard` and from
any caller of the package's exported functions.

- **Where there is an alarm signal** (Linux, macOS), the union runs in the calling process under
  its 7-second deadline. The parser gets only the time the earlier checks left, and a caller's own
  timer is restored afterwards.
- **Where there is none** (native Windows), a stuck check cannot be interrupted in process, so the
  union runs in a worker: a fresh Python interpreter started in isolated mode, killed at 7 seconds.
  The worker loads the guard package by its path, as the entry points do, so a module planted
  beside the library does not run inside it, and the package loads each of its modules from that
  module's own source file, so nothing planted in the package folder under a module's name runs
  there either. It reads no bytecode, as the entry points read none
  there. The parent does not load the parser there. With each call the parent hands the worker a
  fresh random secret on standard input and accepts only a well-formed answer that carries it back. A
  timeout, a worker that fails, or any other answer, a bare `null` included, refuses. Inside the
  worker the earlier checks still decide first and the size check still holds. The worker only
  evaluates the call; it never runs the command.

### When it cannot decide, it refuses

The guard never turns doubt into an allow. Each of these refuses with a reason a person can act
on, and with the surface's fail-closed text apart from the two malformed envelopes named below:

- a command over 262,144 characters that the earlier checks allow;
- the deadline passed;
- an internal error in either half, including a rule of the earlier checks that crashes (it used to
  let the command pass);
- a command the git check cannot split into words, for example one that ends in an unquoted
  backslash, refused with the reason `[command could not be parsed]` (the env check refuses it with
  its own released parse text);
- a malformed tool envelope, an envelope without a tool input included;
- hook input that is not strict UTF-8 JSON;
- on Windows, a worker that times out, fails or answers without this call's secret, and a command
  with more than 64 distinct short-looking names;
- a guard that cannot load: the hook refuses every guarded call, and a command-line entry point
  says so in one line and refuses.

A fail-closed text says no denied command or protected path was matched, so the refusal is never
mistaken for a detection. The env surface has one such text. The git surface has two: the
parser's, which begins "destructive-git guard failed closed", for an envelope without a tool
input, a command that is not a string and the parser's own limits and errors; and the one that
begins "Blocked by the destructive-git guard, which failed closed" for the rest. Two refusals of a
malformed envelope keep the earlier checks' released texts instead. The git check refuses an
envelope that is not an object with "Expected a JSON object [malformed hook input, failing
closed]". The env check refuses a command or path field that is not a string, or a list that holds
one, with its detection text, as if a protected file were named.

A hook that refuses prints its decision as JSON on standard output; a hook that allows prints
nothing. Both exit 0. A hook that exits without printing a refusal is an allow on Claude Code and
Grok Build, which is why every failure path above prints a deny instead of crashing. Do not change them to exit 2 for one host: exit 2 is Claude's deny, and
Grok honors the JSON deny on any exit code.

### What each hook reads

- The git hook reads shell commands. Codex file edits arrive as `apply_patch`, with the whole patch,
  target paths and new content, as the command string. Those are exempt from the git check, because
  this repo's prose quotes denied commands constantly. The exemption is a named set of patch-shaped
  tool names, never an allowlist of shell names, so a missing or unknown tool name is still checked.
  A real destructive command has to reach a shell to run, and there it is checked.
- The env hook runs for every tool. Known prose and code fields of the built-in tools are exempt;
  unknown tools are scanned conservatively. Patch bodies are content, so only recognized target
  headers are scanned, and an unknown header grammar fails closed.

## How its entry points start

Five entry points load the guard: both hooks, `scripts/agent-guard`, `scripts/agent-mutate` and
`scripts/agent-apply-inbox`. Each one:

- loads the guard package by its path and drops its own folder from the import path, so a module
  planted beside it is ignored;
- loads each of the package's modules from that module's own `.py` file and from nothing else:
  the package's `__init__.py`, which every entry point and the worker load by its path, puts a
  finder first on the import path that answers only the package's direct submodules. A folder
  named like a guard module (with a compiled-only or a source `__init__`), a compiled-only module
  file, or a file with an extension-module suffix, planted in the package folder, is not loaded.
  A module whose source file is missing fails to load, and the entry point refuses;
- keeps bytecode only in a private cache, `~/.cache/operator-os/pycache` (under `$XDG_CACHE_HOME`
  when that is set and absolute), created with mode 0700, so no bytecode is written beside the
  code. A link at that path turns caching off rather than following it. On Windows the cache is
  off, because POSIX ownership bits cannot prove a folder private there: the cache folder is the
  null device by its absolute name (`\\.\nul`), which holds no file whatever folder the entry point
  starts in, so no bytecode is read or written, the package's own `__pycache__` included. The
  worker uses the same setting.

## The command line

`scripts/agent-guard env --command <text>`, `scripts/agent-guard env --path <path>` and
`scripts/agent-guard git --command <text>` give the guard's verdict without a host. Exit 0 allows,
1 refuses with the reason on standard error, 2 is wrong usage.

- `--cwd <folder>` is the folder the command parser judges relative paths from, on every surface.
  It defaults to the caller's own folder.
- `--root <folder>` is the checkout whose protected files the env surface guards. It defaults to
  the repository that holds the script, and is honored before or after the surface name. The git
  surface does not use it. Run from outside, `--root <checkout> env --path <protected name>` gives
  the protected-name reason, with `--root` before or after `env`. A `--root` folder without Git
  metadata gives the env surface's fail-closed text, ending `[malformed Git metadata, failing
  closed]`.
- Started from a working folder that no longer exists, with no absolute `--cwd`, it prints one
  line, `agent-guard: the working folder cannot be read, so the call is refused: ...`, and exits 1.
- The earlier env check judges a relative path from the root on `env --command` and `env --path`
  alike, whatever `--cwd` says, so the two refuse the same relative name from any folder. The
  earlier git check takes no folder.

`scripts/agent-git`, the bots' git wrapper in the Rakazo add-on, passes the folder the bot is
working in, so a relative path is judged where the command runs. See [`rakazo.md`](rakazo.md).

## Wiring

| Host | File | Git hook covers | Env hook covers | Timeout |
|---|---|---|---|---|
| Claude Code | `.claude/settings.json` | `Bash`, `Monitor` and `PowerShell` | every tool | 10 s |
| Codex | `.codex/hooks.json` | `Bash` | every tool | 10 s |
| Grok Build | `.grok/hooks/guards.json` | `run_terminal_command` | every tool | 10 s |

The Monitor tool runs a shell command in the background, so the git check covers it like any shell
call. The PowerShell tool sends the Bash tool's fields, with its command string in `command`, and
the git check judges that text with the same shell reading as any command: PowerShell syntax itself
is not parsed (see Limits). Codex arms its hooks only after interactive hook trust, per content hash of
`.codex/hooks.json` (see `.codex/README.md`); Grok Build only after folder trust (see
`.grok/README.md`).

## The suites

```bash
./scripts/test-git-guard --quick
./scripts/test-git-guard
./scripts/test-windows-guards
```

On Windows, start each through Python: `python scripts/test-git-guard --quick`,
`python scripts/test-git-guard` and `python scripts/test-windows-guards`.

- `scripts/test-git-guard --quick` touches every surface and every family of cases at least once.
  Run it while you work.
- `scripts/test-git-guard` with no option runs the full suite, which takes minutes: the earlier
  checks, the parser's own refusals case by case, behavioral cases against a real git binary, the
  add-only property (no input the earlier checks refuse is allowed), the fail-closed, size,
  deadline and timing cases, the startup hardening, and the three wiring files. Run it before you
  open a pull request that touches the guard.
- `scripts/test-windows-guards` proves the worker: the same verdict as an in-process call, a
  refusal for a stuck, failed or malformed worker or an answer without the call's secret, and no
  worker where the alarm signal exists. It also covers hook input behind a byte-order mark and the
  Windows form of every Codex hook. On Windows only, it boots both hooks natively and checks the
  backslash, drive-letter, Git Bash and short-name spellings of a protected path.

`scripts/test-git-guard` prints the number of assertions it ran on its last line. That printed
number is the count; no doc restates it. A family or case that needs a capability the system lacks
is skipped: no alarm signal, no named pipes, a git that cannot open `/dev/stdin` or the `/dev/fd`
path of `<(...)`, a user who may not create symbolic links, or a Python that cannot start from a
deleted working folder. At its end the suite prints `skipped on this system:` with the number
skipped, then one line per reason naming what it skipped. A skip can still fail the run: on a
system that has the alarm signal, named pipes and links, any skip but the deleted-folder one fails
it, and with `GUARD_SUITE_REQUIRE_LINKS=1`, which both Windows CI jobs set, a skipped link family
fails it. A Windows user who may create links, as on GitHub's hosted runner, runs the link families
too.

Run times vary with the machine. The quick tier took 61 to 74 seconds on hosted Linux runners
and 6 to 8 minutes on Windows. The full suite took 5 to 7 minutes on hosted Linux runners and 35
to 51 minutes on hosted Windows runners, where each guarded call starts a worker; on a slow
Windows runner it ran past an hour, so its CI job's limit is 90 minutes.

Native Windows is a tested platform for the guard. CI runs:

- on every push to `main` and every pull request to `main`, in both jobs of `ci.yml` (`checks` on
  Linux and `windows` on Windows): `scripts/test-git-guard --quick` and
  `scripts/test-windows-guards`;
- on a push to `main` or a pull request to `main` that changes the guard library, the hooks, the
  entry points, the wiring files or either suite, in both jobs of `guard-suite.yml`
  (`full-guard-suite` on Linux and `full-guard-suite-windows` on Windows): the full
  `scripts/test-git-guard`, then `scripts/test-windows-guards`.

The suite proves script behavior and file-level wiring, not that a host invokes the hooks. Only an
interactive Codex session with armed hook trust, or `grok inspect` in a trusted folder, confirms
that.

## Limits

**It refuses some things it should not.**

- From the earlier checks: they read words, not meaning, so a commit message, a search pattern or a
  path that merely names a destructive form is refused too. Reword the command and run it again, or
  take a commit message from a file with `-F`. A shell command too complex for the secret-file check
  to follow is refused as well; put the work in a script file and run that.
- From the parser: some cases such as aliases, dry runs, `--no-ignore-removal`, heredoc delimiters
  with spaces, and `printf` escapes.
- On Windows: a protected file's short alias inside a quoted string is refused like its literal
  name, more than 64 distinct short-looking names are refused, and a `cd` to another drive followed
  by a pattern with `..` can be refused with the reason `[internal error, failing closed]`.

**It does not resolve everything.** Aliases defined outside the command, paths held in variables,
and an apply whose inputs it cannot trace are not resolved. A bot's git
configuration set through environment variables is not seen by the check. Names assembled at run
time can pass on any platform, and on every platform a wildcard attached to a redirection or
inside a quoted command string can stay part of one word, so the guard can miss the file the shell
selects for a redirected input.

**It reads shell syntax only.** PowerShell and cmd syntax is not parsed. PowerShell and cmd path
forms, including extended-length paths and administrative shares, can pass. Git Bash mount points
other than drive letters, and wildcard matches against 8.3 names, are outside its coverage. On
Windows these also pass: a folder named after `-C` with a trailing space or trailing dots, a file
the command writes and then uses, named one of the times with a trailing dot, a Git Bash drive whose prefix is quoted or escaped after `=` (an option
value or an assignment) or inside a `$'...'` string, and `~` read from `HOME` in a script file the env check follows. The
earlier env check judges a relative name in a shell command from the repository root, even when
the tool's working folder is elsewhere; only the parser judges it from that folder. The command
of Claude Code's PowerShell tool is read as shell text like any other, so its PowerShell syntax is
not parsed either.

**It is a floor, not a fence.** It reads a tool-call envelope. A nested interpreter or external
state can build a path or a command without placing a detectable spelling in that envelope. Use filesystem-level permissions where your host
offers them (Codex has a per-path filesystem profile, Claude Code has `permissions.deny`), keep a
branch rule on your remote, and read what your agent is about to run. Anything that truly needs a
denied command is operator work in a real terminal, not through the agent's `!` prefix, which goes
through the guard too. A party who can edit the guard's tracked source, or who controls the hook
process's environment or Python path, can defeat the guard. Environment variables can put another program in the worker's place; the
per-call secret means that program's answer is refused unless it reads the secret from its input
and sends it back in a well-formed answer, and a program written to do that is not stopped.

**What is not verified on Windows.** That Codex and Grok Build actually run the guard hooks there,
and Python older than 3.13 there. On a Windows machine whose user may not create symbolic links,
the link families skip locally; CI's hosted runner runs them. The host hooks start the guards with `python3` alone, so
`python3` must be a real Python 3.9 or newer, not the Microsoft Store alias; `scripts/repo-doctor`
prints a soft `guard-python3` line when it cannot confirm that.

## Changing the guard

Follow `CONTRIBUTING.md`: a change to the library, a hook or a wiring file runs the full
`scripts/test-git-guard` and `scripts/test-windows-guards` and adds a case for the shape it changed. A new refusal goes into the
library; an expected verdict in the suite never moves from deny to allow.
