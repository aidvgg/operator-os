# The tool-call guard

This file is the one owner of how the guard decides: where it lives, what it refuses, the order its
two halves run in, when it refuses because it cannot decide, how its entry points start, how to run
its suite and what it still gets wrong. Other docs point here in a line or two; change the facts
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
| Library | `scripts/lib/agent_guards/` | Every rule and every refusal text. `legacy_git` and `legacy_env` are the earlier checks, `git`, `env` and `common` the command parser, `union` runs the two together and is what the package exports. `mutate_pipeline.py` is the bookkeeping write pipeline for remote hosts. |
| Hooks | `.claude/hooks/deny-destructive-git.py`, `.claude/hooks/deny-env-access.py` | Thin standard-input adapters over the library, wired as PreToolUse hooks on every local host. |
| Command line | `scripts/agent-guard` | The same checks for scripts and for hosts without hooks. `scripts/agent-mutate`, `scripts/agent-apply-inbox` and `scripts/agent-git` go through it. |
| Suite | `scripts/test-git-guard` | Drives the hooks as subprocesses and the library in-process, and holds both to the same verdicts and texts. |

There is one library and one set of refusal texts. The hooks and the command line never carry rules
of their own, so a new rule goes into the library once and every surface gets it.

## How it decides

Each guarded call goes through these steps, in order.

1. **Read the envelope.** Claude Code and Codex send snake_case (`tool_name`, `tool_input`) with
   shell calls as `Bash`; Grok Build sends camelCase (`toolName`, `toolInput`) with shell calls as
   `run_terminal_command`. Every rule is judged alike on all three once the envelope is normalized.
   Hook input must be valid JSON in UTF-8 (a leading byte-order mark is allowed). An envelope that
   is not an object, has no tool input, or carries a command that is not a string is malformed.
2. **Check the size.** A command over 262,144 characters is refused as too large to check in time,
   with a reason that says to split it.
3. **The earlier checks run first.** These are the template's original text-matching rules, kept
   word for word. When they refuse, their refusal is the answer and its text is unchanged, so notes
   and bot handling written against those texts stay true.
4. **The command parser runs second**, and only when the earlier checks allow. It reads the
   command as a shell would: pipes, groups, command substitutions, variables, heredocs, redirects,
   quoting, git's global options and each subcommand's own options, and pathspecs read from files.
   It closes the misses of text matching, the same destructive command written another way. It can
   only add refusals; it never turns a refusal of the earlier checks into an allow.
5. **One deadline covers both halves.** Seven seconds from the start of the check, inside the
   10-second hook timeout every host is wired with. The parser gets only the time the earlier
   checks left. A caller's own timer is restored afterwards.

Where there is no alarm signal (native Windows), the parser runs in an isolated child process that
is killed at the deadline. A child that fails or answers in a malformed way refuses.

### When it cannot decide, it refuses

The guard never turns doubt into an allow. Each of these refuses with the surface's fail-closed
text and a reason a person can act on:

- a command over 262,144 characters;
- the deadline passed;
- an internal error in either half, including a rule of the earlier checks that crashes (it used to
  let the command pass);
- a malformed tool envelope;
- hook input that is not valid JSON in UTF-8;
- a guard that cannot load: the hook refuses every guarded call, and a command-line entry point
  says so in one line and refuses.

The fail-closed texts say that no denied command or protected path was matched, so a refusal of
this kind is never mistaken for a detection.

The hooks always print their decision as JSON on standard output and exit 0. A hook that exits
without JSON fails open on Claude Code and Grok Build, which is why every failure path above prints
a deny instead of crashing. Do not change them to exit 2 for one host: exit 2 is Claude's deny, and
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
- keeps bytecode only in a private cache, `~/.cache/operator-os/pycache` (under `$XDG_CACHE_HOME`
  when that is set and absolute), created with mode 0700, so no bytecode is written beside the
  code. A link at that path turns caching off rather than following it.

## The command line

`scripts/agent-guard env --command <text>`, `scripts/agent-guard env --path <path>` and
`scripts/agent-guard git --command <text>` give the guard's verdict without a host. Exit 0 allows,
1 refuses with the reason on standard error, 2 is wrong usage.

- `--cwd <folder>` sets the folder relative paths are judged against. It defaults to the caller's
  own folder.
- `--root <folder>` is honored before or after the surface name.

`scripts/agent-git`, the bots' git wrapper in the Rakazo add-on, passes the folder the bot is
working in, so a relative path is judged where the command runs. See [`rakazo.md`](rakazo.md).

## Wiring

| Host | File | Git hook covers | Env hook covers | Timeout |
|---|---|---|---|---|
| Claude Code | `.claude/settings.json` | `Bash` and `Monitor` | every tool | 10 s |
| Codex | `.codex/hooks.json` | `Bash` | every tool | 10 s |
| Grok Build | `.grok/hooks/guards.json` | `run_terminal_command` | every tool | 10 s |

The Monitor tool runs a shell command in the background, so the git check covers it like any shell
call. Codex arms its hooks only after interactive hook trust, per content hash of
`.codex/hooks.json` (see `.codex/README.md`); Grok Build only after folder trust (see
`.grok/README.md`).

## The suite

```bash
./scripts/test-git-guard --quick
./scripts/test-git-guard
```

- `--quick` touches every surface and every family of cases at least once and takes about a
  minute. Run it while you work.
- With no option it runs the full suite, about 15 minutes: the earlier checks, the parser's own
  refusals case by case, behavioral cases against a real git binary, the add-only property (no
  input the earlier checks refuse is allowed), the fail-closed, size, deadline and timing cases,
  the startup hardening, and the three wiring files. Run it before you open a pull request that
  touches the guard.

Its last line gives the number of assertions it ran. That printed number is the count; no doc
restates it.

CI runs the quick tier on every push and pull request. A separate workflow runs the full suite
whenever a change touches the guard library, the hooks, the entry points, the wiring files or the
suite itself.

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

**It does not resolve everything.** Aliases defined outside the command, paths held in variables,
and an apply whose inputs it cannot trace are not resolved. A bot's git
configuration set through environment variables is not seen by the check.

**It is a floor, not a fence.** It reads a tool-call envelope. A nested interpreter or external
state can build a path or a command without placing a detectable spelling in that envelope. Use filesystem-level permissions where your host
offers them (Codex has a per-path filesystem profile, Claude Code has `permissions.deny`), keep a
branch rule on your remote, and read what your agent is about to run. Anything that truly needs a
denied command is operator work in a real terminal, not through the agent's `!` prefix, which goes
through the guard too.

**Native Windows is untested.** The deadline's fallback keeps the guard from hanging or refusing
everything where there is no alarm signal, and that is all this template claims there. Use WSL.

## Changing the guard

Follow `CONTRIBUTING.md`: a change to the library, a hook or a wiring file runs
`scripts/test-git-guard` and adds a case for the shape it changed. A new refusal goes into the
library; an expected verdict in the suite never moves from deny to allow.
