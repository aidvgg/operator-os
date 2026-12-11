# SETUP - make this your business OS

> **This is the reference, the long version.** If you are setting up for the first time, start
> with [`GUIDE.md`](GUIDE.md) instead. Open the folder in your AI coding agent and say
> "Set up Operator OS for me." The agent runs sections 2 to 4 of this file for you (the `onboard`
> skill, `skills/onboard/SKILL.md`), asks you the questions only you can answer, and tells you
> what it changed. Come back here when you want the why behind a step, or want to do one by hand.

This repo is a solo-operator "business OS": a git repo that IS your business. It ships with a
fictional worked example (Sam Rivera / Northwind Labs) so you can see every part working end to end.
This guide turns the demo into your real operation.

Read it top to bottom once. Then keep it open while you rebrand, the commands are copy-paste.

---

## 1. What this is, and the philosophy

The core idea: **your business lives in version control.** Clients, decisions, pricing, invoices,
daily logs, brand voice, research, all plain markdown and JSON in one repo. Nothing lives only in
your head or in a SaaS you cannot grep.

An AI coding agent is the operator that runs on top of it. `CLAUDE.md` at the repo root is its
**operating contract**, the rules it reads first, every session. It defines:

- a **precedence order** so conflicting facts resolve deterministically
  (`CLAUDE.md` -> `knowledge/memory.md` -> topic files -> everything else),
- a **task -> context -> output** routing table (where to read, where to write, which skill to run),
- **guardrails** (no secrets in committed files, verification steps baked into money-touching skills),
- **conventions that fight rot** (status banners, expiry dates, deadline tokens, tombstoned values,
  one owner per fact).

Three directories carry the load:

- `knowledge/` - curated, authoritative truth. `knowledge/memory.md` is the canonical state snapshot;
  everything else is depth on a topic.
- `outputs/` - everything generated. Disposable relative to `knowledge/`.
- `ai/` - the three ledgers. `DECISIONS.md` holds settled rulings that are not re-argued.
  `ERRORS.md` holds every mistake that reached you or a client, with the control that now prevents
  it. `TOMBSTONES.md` holds dead values that must never reappear un-bannered.

Everything else is machinery: `skills/` (reusable generators), `scripts/` (guardrails, clock, cash
rollup, backup, agent hands), `.githooks/`, `templates/`.

**The point of this template is the machinery and the conventions.** The Northwind Labs content is a
demo you delete.

---

## 2. First-run setup

The whole of sections 2 to 4 can be handed to your agent, and that is the supported path: open
the clone in Claude Code (or Codex) and say "Set up Operator OS for me." The `onboard` skill
(`skills/onboard/SKILL.md`, reachable as `/onboard` in Claude Code and `$onboard` in Codex) runs
these sections plus the rebrand in section 3, asks you for the values only you know (identity,
prices, channels, voice), and never asks for bank or wire details: it tells you to fill
`knowledge/business/invoices/PAYMENT-DETAILS.md` yourself in a text editor, because wire details
never go into the chat. It was run end to end on a scratch clone before release, and its step F
lists the exact lines the five verification commands must print. `GUIDE.md` is the plain-words
walkthrough of that path. The manual path below is the same work done by hand, and it is what
the skill follows. Whichever path you take, read the diff before the first commit.

**Requirements before you start:** git, Python 3.9 or newer, and node (both PDF generators are
JavaScript run by node; `npm install` is only for the legacy `.docx` path). Google Chrome or a
`CHROME_BIN` override for PDFs, poppler for `scripts/pdf-check`. macOS is the reference platform
and the only one this path has been run on end to end. On Linux, every step below that names
launchd, the Keychain, `osascript` or `qlmanage` needs a substitute, and each such step says so
where it appears. On native Windows only the operator path is supported, as the next paragraph
says; for everything else use WSL.

**Native Windows.** Git for Windows runs the repository's pre-commit and pre-push hooks locally.
On pushes and pull requests to `main`, Windows CI runs both guard suites (the quick tier of
`scripts/test-git-guard`, and the full suite when a change touches the guard; `docs/guard.md`, The
suites), the doctor, the adapter check and fixtures, the line budget tests, and a reader smoke
check in both slash spellings. It
also runs `scripts/test-horizon` and `scripts/test-doctor-windows`. The latter checks how the two
PDF generators select Chrome. Git hook execution is a local check.

- Install Git for Windows. Its bundled shell, Git Bash, is the shell git runs the hooks in, and
  the one to type this file's commands into. The git hooks take `python3` or `python`, whichever
  is 3.9 or newer. The agent guards do not fall back: the host hook commands start them with
  `python3` only, so make sure `python3` runs a real Python 3.9 or newer, not the Microsoft Store
  alias. Without one the guards do not start. `scripts/repo-doctor` prints a soft
  `guard-python3` line when it cannot confirm, within 5 seconds, that `python3` is a real
  Python 3.9 or newer.
- The scripts have no file extension, so Windows cannot start them as programs. Call each one
  through Python: read every `scripts/<name>` command in this file as `python scripts/<name>`,
  for example `python scripts/repo-doctor`.
- The hooks are stored with LF line endings through `.gitattributes`, so a checkout with
  `core.autocrlf=true`, Git for Windows' default, still writes them LF. Leave that setting alone.
  An older release had no such rule; section 7, Upgrades, says what to check after taking this
  one.
- Not verified on Windows: Codex and Grok Build actually running the guard hooks there, and the
  developer suites the CI workflow lists as Linux-only. The rest of sections 3 to 6 (launchd, the
  Keychain, end-to-end PDF rendering and the media tools) is untested natively.

From the repo root.

```bash
# 1. Wire the guardrails (pre-commit + pre-push) - one time per clone
git config core.hooksPath .githooks

# 2. Create your real payment-details file from the committed scaffold (gitignored, stays local)
cp knowledge/business/invoices/PAYMENT-DETAILS.template.md \
   knowledge/business/invoices/PAYMENT-DETAILS.md

# 3. Provider keys for the agent-hands scripts, if you use them (gitignored)
cp .env.example .env.local
```

Then open `knowledge/business/invoices/PAYMENT-DETAILS.md` and fill in your real wire details.
This file is **gitignored on purpose**. Bank and wire numbers never enter a committed file. The
invoice skill copies the wire block from here and nowhere else, and it only ever reads this file.

Sanity check the guardrail is live:

```bash
git config core.hooksPath   # prints: .githooks
scripts/repo-doctor
```

Remote agent hosts need the same `core.hooksPath=.githooks` in their clone; `scripts/agent-mutate`
refuses to commit without it. See `knowledge/ops/remote-agent-hosts.md`.

On a fresh clone, the doctor should exit 0 with no `HARD` line. Until steps 1 and 2 are done,
`hooks-unwired` and `payment-details-missing` identify which setup work remains. The demo records
age. A `money-monthstale` warning identifies a cash rollup from an earlier month, and
`clock-chronic` reports overdue items. Read the soft lines for the files or settings involved.
A `codex-hooks-untrusted` warning tells you to review the project hooks in Codex.

`scripts/horizon --brief` shows the current deadline counts, event gates and backup status.
The demo decision with the review trigger `Gate: 30 real conversations logged` counts as an event
gate. The backup reminder clears after your first verified backup.

**Grok Build.** Run `grok --trust` at the repo root once per machine, then `grok inspect` to
confirm hooks and agents load. Until the folder is trusted, Grok skips `.grok/hooks/` and
`.grok/agents/` silently. Details: `.grok/README.md`.

The Python floor is 3.9. Every script here parses and runs on macOS's system `python3` (3.9.6);
you do not need a newer one. The output above was measured on both 3.9.6 and a current 3.x.

**Background agents and the live tree.** `.claude/settings.json` ships
`"worktree": {"bgIsolation": "none"}`, so background agents in Claude Code run in the live working
tree rather than in a git worktree of their own. That is a deliberate default for a repo whose
sessions write into `knowledge/` and `outputs/` and expect to see each other's uncommitted work;
the containment is the "Agents and the live tree" rule in `CLAUDE.md` plus the destructive-git
guard, not isolation. If you would rather have background agents isolated, change the value to
`"worktree"` and expect their writes to land in a separate checkout you then merge.

### Optional, per capability

| You want | Install |
|---|---|
| PDF proposals and invoices | Node (any current LTS) and Google Chrome or Chromium. Set `CHROME_BIN` to the browser executable to select it. Proposals also accept `--chrome <path>` and try that first. The Windows defaults are `Google/Chrome/Application/chrome.exe` under `ProgramFiles`, then `ProgramFiles(x86)`, then `LOCALAPPDATA`. On Linux the generators search the default paths for `google-chrome`, `google-chrome-stable`, `chromium` and `chromium-browser`. |
| `scripts/pdf-check` validation | poppler: `brew install poppler` on macOS, your distribution's `poppler-utils` package on Linux |
| The legacy `.docx` generators | `npm install docx` at the repo root |
| Encrypted off-site backup | `rclone`, configured with a remote (`gdrive:Backups` by default, override with `OPERATOR_OS_BACKUP_REMOTE`), then `scripts/backup-sensitive --init` once to mint the Keychain passphrase. Every other mode reads that passphrase and fails loudly if it is missing. On Linux there is no Keychain: set `OPERATOR_OS_BACKUP_PASSPHRASE_FILE` to a 0600 file outside the repo (for example `~/.config/operator-os/backup-pass`), run `scripts/backup-sensitive --init` once with it set to mint the passphrase into that file, and use a cloud remote of your own; `--ask-pass` types the passphrase instead of reading any store. |
| The unattended weekly backup | follow the INSTALL block at the top of `scripts/weekly-backup`. Step 2, the Full Disk Access grant, is not optional; the job dies without it. macOS only as shipped (launchd, Full Disk Access, `osascript`); on Linux schedule `scripts/weekly-backup --quiet` from cron with `OPERATOR_OS_BACKUP_PASSPHRASE_FILE` exported (the exact crontab line is in the NOT ON macOS block of that script's docstring), or a systemd timer running the same command. |
| The agent-hands read tools | provider API keys in `.env.local`, see `.env.example`. These are paid third-party providers, and that plus your AI coding agent (a Claude Code subscription or API budget) and the cloud remote for backup is the whole running cost of this repo; nothing else phones home except `scripts/transcribe-media`, which fetches its pinned speech engine and model on first use. |
| Drafting through an outside model (`scripts/llm-draft`) | `KIMI_API_KEY` or `MOONSHOT_API_KEY` (kimi) or `DEEPSEEK_API_KEY` (deepseek) in `.env.local`, as the script's header documents. Agents never open `.env.example`, so read it yourself and add any of these names it does not list yet. Prompt text goes to the provider you pick. |
| Media transcripts (`scripts/transcribe-media`, `scripts/scan-transcript-loops`) | An Apple Silicon Mac, `uv` (for `uvx`, which runs the pinned `mlx-whisper` engine) and `ffmpeg` (for `ffprobe`). No key: transcription runs locally. |
| PDF text as evidence (`scripts/extract-pdf-text`) | poppler, the same install as `scripts/pdf-check`. |
| A net-growth line budget on agent coding sessions | First setup asks for a number (300 by default) or a decline. Record or change the answer with `python3 skills/run-coding-session/scripts/install_loc_budget.py --approve N --by NAME` or `--decline --by NAME`. Commit `knowledge/ops/loc-budget.json`. Use `--check` to inspect the wiring. |
| Always-on bots on a self-hosted Rakazo server, working in a clone of this repo (`scripts/rakazo-host`, `scripts/agent-git`) | A Linux host with Docker that stays on (WSL2 counts). Follow [the Rakazo how-to](docs/rakazo.md) step by step, in its order, and read its limits. |

Claude Code and Codex run `scripts/loc-budget-ensure` at session start. With no record, it prompts
the agent to ask for a decision. With approval, it wires the host directories present on the machine.
Claude Code uses `~/.claude/CLAUDE.md` and `~/.claude/settings.json`. Codex uses `AGENTS.md` and
`hooks.json` under `CODEX_HOME` when set, otherwise under `~/.codex`. Trust the new user-level
Codex hooks in `/hooks`. A recorded decline silences existing budget hooks. Grok Build has no
session-start budget prompt.

If neither host folder exists, an approved ensure prints `Line budget: no host folder found.` and
exits 0. The installer's `--check` prints the same line and exits 1. When you change a recorded
decision, the first copy is kept beside it as `loc-budget.json.bak-loc-budget`.

---

## 3. Rebrand checklist

Every spot that carries demo identity. Work down the list.

### 3a. The operating contract

`CLAUDE.md` is the highest-precedence file. Rewrite these sections to your operation:

- **Who / what** - you, your business, your money motions.
- **Voice + format rules** - the channel rules under X, LinkedIn and client messages are the demo's
  voice. Replace them. Keep the shape.
- **Pricing** - point the pricing-authority bullets at your own owner files.

Two craft rules ship as opinionated defaults, not as machinery. Keep them or drop them; the repo
does not care which, it only cares that you decide.

- **No em dashes, anywhere.** The `repo-doctor` check `emdash-paste` enforces it inside send-ready
  copy blocks: fenced blocks in `.md` files under `outputs/content/` and `outputs/outbound/`, HARD in
  both the staged and the full pass. Nothing else in the tree is scanned for dashes. If you write with
  em dashes, drop the rule from `CLAUDE.md` and `knowledge/voice/copy-rules.md` and either add a
  file-scoped allow entry for `emdash-paste` in `.repo-doctor-allow` or delete that check.
- **No call mentions before the CTA** in funnel assets. Prose only, owned by
  `knowledge/voice/copy-rules.md`; no check enforces it. Delete the line if it is not your rule.

Everything else in `CLAUDE.md` is machinery doctrine and transfers as-is.

### 3b. Logo and wordmark

Generated documents use a brand mark and a display font.

```bash
cp /path/to/your-logo.png skills/proposal-creator/assets/logo.png
cp /path/to/your-logo.png skills/invoice-creator/assets/logo.png
```

Both skills resolve `../assets/` relative to their generator script.

Three font families ship with the template, all three under the **SIL Open Font License 1.1**:
Space Grotesk (the display face, which is what the wordmark renders in), Inter Tight (body) and
JetBrains Mono (labels). The licence text is at `skills/FONT-LICENSES/OFL-1.1.txt` and the
copyright notices, versions and upstream projects are at `skills/FONT-LICENSES/NOTICE-fonts.md`.
Those files travel with the binaries because OFL condition 2 requires it. Keep them.

Swapping in a display font of your own is a four-part change, not a one-part change:

1. Drop the woff2 in **both** `skills/proposal-creator/assets/fonts/` and
   `skills/invoice-creator/assets/fonts/`. The two directories hold byte-identical copies today
   (six files, three families, two copies each), and each generator reads only its own.
2. Update the `@font-face` block in **both** generators. Each of
   `skills/proposal-creator/scripts/generate-proposal-html.js` and
   `skills/invoice-creator/scripts/generate-invoice-html.js` carries its own three blocks, and the
   font is inlined by explicit filename as a base64 data URI, so a file dropped in the directory
   with no matching edit changes nothing. Change one generator and not the other, and a proposal
   and an invoice drift apart in a way nobody notices until a client sees them side by side.
   Set each block's `font-weight` range to the weight axis your font actually has. The two
   generators do not agree with each other today, and neither exactly matches the binaries
   (measured `wght` axes: Space Grotesk 300 to 700, Inter Tight 100 to 900, JetBrains Mono 400 to
   800). Out-of-range values clamp rather than fail, so a wrong range is invisible until a weight
   you asked for renders as one you did not.
3. Update `skills/FONT-LICENSES/NOTICE-fonts.md` and the licence file next to it. A notice
   describing fonts the repo no longer ships reads as verified and is worse than no notice.
4. Check what the licence of your new font actually permits. OFL is not the only shape; some
   licences forbid embedding, and every one of these files is embedded in the PDF you send.

The shipped subsets are latin only: 229 to 231 codepoints each, covering ASCII, the common accented
latin range and a handful of punctuation and currency marks. `Á` is in. `Ł`, Cyrillic and CJK are
not. A client or project name carrying a character outside that set renders as a missing glyph in
the PDF you send. Open the rendered file before sending, which the pre-send checklist tells you to
do anyway.

### 3c. Brand strings in the document generators

Open each and change the brand name, email and entity constants:

- `skills/proposal-creator/scripts/generate-proposal-html.js`
- `skills/invoice-creator/scripts/generate-invoice-html.js`
- the legacy `generate-proposal.js` / `generate-invoice.js` if you use the docx path

Search case-insensitively and search for the brand and the entity separately. No single spelling
covers every file:

```bash
grep -rniE 'northwind|rivera|sam@northwindlabs' skills/proposal-creator skills/invoice-creator
```

The demo carries the identity in five shapes, and a case-sensitive search for one of them misses
the rest: `Northwind Labs`, the all-caps `NORTHWIND LABS` that the legacy docx generators render,
the proposal entity line `Northwind Labs (operating under Rivera Holdings LLC)`, the invoice footer
`Rivera Holdings LLC` plus `dba Northwind Labs`, and `sam@northwindlabs.example`, which does not
appear in every file.

That grep hits **nine** files, not the four generators. The other five are prose and reference
material that a rebrand has to reach too:

- `skills/proposal-creator/SKILL.md` and `skills/invoice-creator/SKILL.md` - the run instructions,
  which name the signing entity and the from-entity default.
- `skills/proposal-creator/references/data-schema.md` - the sidecar field reference.
- `skills/proposal-creator/references/design-standard-2026-08-02.dc.html` and
  `skills/invoice-creator/references/design-standard-2026-08-02.dc.html` - the design source of
  record for each document type.

The two design-standard files are specimens: real-shaped documents kept so the layout is judged as
a rendered page rather than as a spec. Their embedded numbers are deliberately dead and their
header banner says why. They are billed to `Kestrel Wholesale`, a client that appears nowhere else
in the tree, has no folder under `knowledge/clients/`, no roadmap and no ledger row. That is the
control, not an oversight: a specimen billed to a real client is a second price for an engagement
that already has an owner file. **Kestrel Wholesale is machinery, not demo content.** It stays when
you delete the demo clients in section 4. Re-rooting a specimen onto a live client removes the
control rather than editing the file.

### 3d. Invoice numbering

- `knowledge/business/invoices/INVOICE-LEDGER.md` - change the `NL-` prefix and reset
  `NEXT INVOICE NUMBER`.
- `scripts/money` - update **both** invoice-number patterns so the cash parser recognizes your
  numbers. There are two on purpose and they are not interchangeable. The register parser holds an
  inline `re.search(r"(NL-\d{4}-\w+)", inv_cell)` that reads the number out of a `SUMMARY.md` row.
  Further down, `INVOICE_NUM_RE` runs against per-invoice record filenames and is deliberately
  tighter, so a `_Project-Name` suffix on a filename is not swallowed into the number; the comment
  above it explains that split. Change one and leave the other and the two halves disagree about
  what an invoice number looks like.
- `scripts/repo-doctor` - a third copy of the shape lives in the `summary-openbalance` check
  (`re.search(r"NL-\d{4}-\w+", ln)`). This one fails silently rather than loudly: leave it on the
  demo prefix and the check stops seeing any Register row at all, so it can never warn you about a
  "nothing outstanding" claim sitting above an unpaid invoice. The comment above it says the same
  thing. Change all three in one pass and rerun `scripts/money` to prove the parser still reads
  your register.

### 3d-bis. The places your own name is functional, not prose

`scripts/repo-doctor` bakes the operator's first name into a validation regex. The `sidecar-trace`
check's `_ORIGIN_OK` accepts exactly four `scopeTrace` origin strings, two of which name the
operator: `asked by client YYYY-MM-DD`, `asked by client YYYY-MM-DD, extended by Sam`,
`Sam added YYYY-MM-DD`, and `already live, not billable`. Leave it on the demo name and every
proposal sidecar you write with your own name in the origin cell reports `sidecar-trace` as outside
the documented vocabulary. Change the two `Sam` tokens there, and change the same vocabulary where
it is documented in `skills/proposal-creator/references/data-schema.md`, in the same pass.

`scripts/artifact-receipt-check` holds the second one: its `OPERATOR` constant (`OPERATOR = "Sam"`)
is compared by equality with the `actor` of every approval receipt, so a receipt that names you is
rejected until you change it. Change the constant, the `"actor"` example in the script's docstring,
and the `"Sam"` fixtures in `scripts/test-artifact-receipt` in the same pass, then run
`scripts/test-artifact-receipt`.

Every other `Sam` in `scripts/` is prose or generated instruction text. This grep prints the two
regex tokens in `repo-doctor` plus three receipt lines (the checker's docstring example and two
fixtures) that match only because a quoted word such as `"actor"` ends in `r"`, and nothing else,
on your own tree:

```bash
grep -rn "Sam" scripts/ | grep -E "re\.(compile|search|match|sub|findall)|r\"|r'"
```

### 3e. Money config

Near the top of `scripts/money`:

- `FIXED_COSTS` - your real recurring costs and their citations. Each row cites the file that owns
  the number, so a cost change has one place to land. That owner is
  `knowledge/ops/tools-and-stack.md`, so rewrite it in the same pass. Leave it on the demo stack
  and every citation `money` prints points at a file describing somebody else's tools.
- `OWNER_ALIASES` - the alias map that collapses multiple bill-to spellings into one beneficial
  owner for concentration math. The demo collapses two spellings of the same client. Replace with
  yours.
- `TARGET_RECURRING` / `TARGET_BUFFER` - your recurring-revenue and cash-buffer targets.

### 3f. Backup and scheduled jobs

In `scripts/backup-sensitive`, rename before your first run or you will generate a passphrase under
the template's names:

```python
KEYCHAIN_ACCOUNT = "operator-os"
KEYCHAIN_SERVICE = "operator-os-backup"
```

The two launchd jobs ship as `scripts/com.northwindlabs.weekly-backup.plist` and
`scripts/com.northwindlabs.morning-brief.plist`. Rename the files and the `Label` inside each to
your own reverse-DNS identifier, then follow the INSTALL block at the top of the matching script.

Both jobs are macOS only as shipped: launchd, the Keychain, `osascript` notifications and the Full
Disk Access grant have no Linux equivalent here. On Linux skip the plist rename and use cron
instead: both `scripts/weekly-backup` and `scripts/morning-brief` carry a NOT ON macOS block in
their docstring with the crontab line, and `scripts/backup-sensitive` reads its passphrase from the
file named by `OPERATOR_OS_BACKUP_PASSPHRASE_FILE` (see its PASSPHRASE STORE paragraph); the
Keychain constants above then do not apply.

Rename the plist and the INSTALL block goes stale in the same move. Those blocks are prose inside
`scripts/weekly-backup` and `scripts/morning-brief`, and every `sed`, `launchctl bootstrap`,
`kickstart` and `bootout` line in them names the old `com.northwindlabs.*` label. Copy them out,
swap the label, and update the block in the script so the next person to install the job is not
copying a path that no longer exists.

### 3g. Cross-model adapter routing

`ai/AGENT_ROUTES.json` owns the workflow aliases and the mode-scoped action ids.
`scripts/sync-agent-adapters` owns their fixed instruction text. After any identity change that
touches them:

```bash
scripts/sync-agent-adapters --write
```

That regenerates every generated surface: the three agent entrypoints `AGENTS.md`, `GEMINI.md`
and `.github/copilot-instructions.md`, the two daily-log skill views, the three thin Claude
commands `.claude/commands/standup.md`, `eod.md` and `weekly.md`, and one thin adapter for every
other skill under both `.agents/skills/<name>/` and `.claude/skills/<name>/` (the `skill_adapters` rows in
`ai/AGENT_ROUTES.json`; 80 surfaces in total as shipped). **Never hand-edit any of them.**
`repo-doctor` blocks a commit when they drift from what the generator would produce.
`scripts/sync-agent-adapters --check` is the read-only version and prints
`agent-adapters: clean (N generated surfaces)` when nothing has drifted, where N is the count of
paths listed under `generated_surfaces` in the registry.

In a Windows checkout, `--write` also repairs the Git index modes of the tracked generator
(`100755`) and its tracked generated files (`100644`). It preserves their staged content.
If only the generator and `AGENTS.md` have the wrong modes, it prints
`agent-adapters: updated scripts/sync-agent-adapters, AGENTS.md`. A second run on the shipped
tree prints `agent-adapters: clean (80 generated surfaces)`. Stage any regenerated content by path.

There is deliberately no `.claude/commands/plan.md`. Claude Code owns `/plan` as its built-in plan
mode, so the generator skips that one file and planning routes through a natural-language alias
instead. The exception is recorded in `ai/AGENT_ROUTES.json`, and the absence is enforced: create
that file and `--check` fails with `reserved platform surface must remain absent`, which
`repo-doctor` raises as a HARD violation.

**The brand name in those views is not in the registry, and grepping `ai/AGENT_ROUTES.json` for it
finds nothing.** It is a Python string literal inside `render_agent_entrypoint` in
`scripts/sync-agent-adapters`, in the list that builds the file header (do not count lines; use the
grep below):

```python
    lines = [
        HEADER,
        "# Northwind Labs agent entrypoint",
```

That one literal renders as the **first heading** of all three agent entrypoints, `AGENTS.md`,
`GEMINI.md` and `.github/copilot-instructions.md`, so it is the first line every non-Claude agent
reads about who it is working for. Find it without counting lines:

```bash
grep -n 'agent entrypoint"' scripts/sync-agent-adapters
```

Change it in the generator, never in the views, then rerun `--write`. Only the three entrypoints
change; the skill views, the skill adapters and the three Claude commands do not carry the brand
name. Editing a view directly is what `repo-doctor` blocks.

### 3h. Rewrite the canonical knowledge

These are the identity core. Rewrite them, do not find-and-replace, actually describe your operation:

- `knowledge/memory.md` - the state snapshot: who you are, active clients, money motions, live
  decisions, tools, open questions. Keep the four anchor headings (`### Motions`, `### Clients`,
  `### Money`, `### Open questions`). `repo-doctor`'s `core-restatement` check is anchored on three
  of them: it reads `### Clients` to `### Money` and `### Money` to `### Open questions` as pointer
  regions, which may name an owner file but must never restate a figure. Rename or drop one of
  those headings and the check reports itself blind rather than passing quietly.
- `knowledge/business/brand_foundation.md` - positioning, ICP, offer.
- `knowledge/business/outbound-offer.md` - your productized offer and its price. This file is the
  pricing authority for that motion.
- `knowledge/voice/copy-rules.md` - the craft rules. These mostly survive a rebrand.
- `knowledge/business/operator-business-profile.json` - regenerate cleanly with the
  `business-profile-creator` skill rather than editing the demo JSON by hand.

---

## 4. Clear the demo data

Once your identity is in, wipe the demo transactions so the numbers are yours.

```bash
# Demo clients and invoice records
rm -rf knowledge/clients/acme-retail/ knowledge/clients/beacon-health/
rm -f  knowledge/business/invoices/NL-2026-*.md

# Demo logbook (inspect first if you have already logged real days)
rm -f  knowledge/ops/logbook/days/*.md knowledge/ops/logbook/reviews/*.md

# Demo research and generated outputs (keep the directories, their READMEs, and the gate)
rm -f  knowledge/research/smb-ops-tooling-scan-*.md
find outputs -type f ! -name README.md ! -name prospect-gate.md -delete
```

Two exclusions in that `find` matter, and both are load-bearing rather than tidy.

`outputs/outbound/prospect-gate.md` sits under `outputs/` but it is **machinery, not a generated
artifact**: it is the single owner of the qualification rules that `skills/prospect-brief` applies
on every run, and `CLAUDE.md`'s routing table reads from it. Drop the `! -name prospect-gate.md`
and you delete a qualification ladder the skill depends on, then discover it on the next brief.
Tune its ladder to your own market; do not delete it.

`! -name README.md` keeps every folder's README, including the nested
`outputs/outbound/briefs/README.md`. Those READMEs document each folder's contract. `-name` matches
basenames at any depth, which is what makes one clause cover all of them.

Run verbatim on a fresh clone, that block deletes exactly the three demo proposal artifacts from
`outputs/` (`acme-phase3-ops-dashboard-data.json` and the `.html` / `.pdf` pair) and leaves seven
files: the six READMEs and the gate.

Two pages the wipe keeps carry a `**Stale after:** 2027-09-01` line: `knowledge/business/linkedin-safety-rules.md`
and the recurring-costs table in `knowledge/ops/tools-and-stack.md`, and the gate itself,
`outputs/outbound/prospect-gate.md`, carries the same date. Those dates were set a year past the
template's release so a fresh clone stays quiet, not because anything was verified on that day. When
you rewrite those pages for your own numbers, set the date your sources actually rot on; when the
date passes, `repo-doctor` prints `stale-page` and the fix is to re-verify or supersede, never to bump
the date.

Then empty the registers, leaving table headers and structure intact:

- `knowledge/business/invoices/INVOICE-LEDGER.md` - remove the demo rows, reset the next number.
- `knowledge/business/invoices/SUMMARY.md` - clear the register rows, **and reset the two
  cash-status lines to `$0` in the same edit.** These are one change, not two. `scripts/money`
  cross-checks its computed totals against those human-written lines and refuses to write when they
  disagree, so rows-removed-but-totals-left gets you `collected mismatch: computed $0 but register
  states $10,000, refusing to write wrong numbers` and a non-zero exit. That is the check working.
  Fix the lines, do not work around it.
- `knowledge/ops/logbook/LOGBOOK.md` - clear the index, reset the `LAST LOGGED` cursor.
- `knowledge/ops/logbook/STATS.md` - zero the rollup.
- `knowledge/pain-points/pain-point-bank.md` and `.csv` - clear the demo entries, keep the schema.
- `ai/DECISIONS.md`, `ai/ERRORS.md`, `ai/TOMBSTONES.md` - clear the demo rows, keep the headers and
  the format documentation. In `DECISIONS.md` also drop the section headed "Template note, and
  this one is deliberate": it explains the demo's third row and asks to be deleted with it. Keep the Hazards section in `ERRORS.md` if the hazards apply to you,
  and read it before deleting any of it: **a hazard is a licence.** Roughly a dozen `repo-doctor`
  checks cite a specific hazard or incident row as their justification, because `CLAUDE.md` says a
  check must trace to one. Delete a hazard bullet and you silently orphan the checks that name it.
  Drop the hazard, or drop the checks it licenses, but not one without the other.
  One more catch: clearing every row of `ai/TOMBSTONES.md` leaves the table parsing to zero rows,
  and `repo-doctor` then prints `soft  tombstones-source: ... parsed to ZERO rows` on every run,
  so the finish line below is not `clean` until the table holds at least one real row. The
  onboard skill (`skills/onboard/SKILL.md`, step E2) keeps it clean by recording the demo ledger's
  retired next number as the first tombstone; do the same by hand, or accept that one soft line
  until your first real retired value.

`knowledge/business/MONEY.md` is not on that list and must not be hand-edited. It is generated, and
a hand-written figure in it is the exact failure the one-owner rule exists to stop. It is also the
one demo file that survives every delete above still holding demo cash, so **regenerating it is
part of finishing this step, not a later chore.** Run the three in this order:

```bash
scripts/money       # rewrites MONEY.md from the now-empty register
scripts/horizon     # 0 overdue, 0 upcoming
scripts/repo-doctor
```

`scripts/money` **succeeds on an empty register.** It exits 0 and writes a rollup that is zero
everywhere except fixed burn and the targets, headed by a `## Register is empty` block saying the
zero is structural. That distinction is the whole point: zero-because-nothing-was-billed and
zero-because-the-parser-broke are different facts, and the file says which one you are looking at.
An unreadable register never reaches the file at all. The moment a row exists but cannot be read,
`money` still exits 1, names the row, and writes nothing.

Order matters twice here. Run `money` **after** emptying the register, not between deleting the
`NL-2026-*.md` record files and clearing the rows: with the records gone and the open row still
there, `money` correctly refuses, because every open receivable must carry an armed `**Due:**` line
in its own record file and that file no longer exists. And run `money` **before** `repo-doctor`, or
you get a `soft money-drift` line telling you `MONEY.md` is older than `SUMMARY.md`. Running
`money` is what clears it.

### The rewrite queue

Deleting the demo client, research and invoice files leaves a `soft dead-pointer` line for every
file that still cites them. On a verbatim run of the block above that is **12 findings across
7 files**:

| File | Dead citations it still carries |
|---|---|
| `knowledge/memory.md` | the Acme roadmap, the Beacon README |
| `knowledge/business/brand_foundation.md` | the Acme roadmap, the Beacon README, the research scan |
| `knowledge/business/invoices/SUMMARY.md` | the Acme roadmap, the Beacon README |
| `knowledge/pain-points/pain-point-bank.md` | the Acme roadmap, the Beacon README |
| `knowledge/business/pricing-outcomes.md` | the Acme roadmap |
| `knowledge/clients/README.md` | the Acme roadmap |
| `ai/TOMBSTONES.md` | the Acme roadmap |

`repo-doctor` prints the first ten findings in that class and counts the rest, so the first run
shows ten lines and `dead-pointer: …and 2 more`. Rerun it as you clear them. That list is your
rewrite queue, and every entry is a real edit: these files describe the demo operation in prose,
so replacing the path alone leaves a sentence about somebody else's clients.

For a completed rebrand, aim for **`repo-doctor: clean`**. Finish the rewrite queue, keep one real
row in `ai/TOMBSTONES.md` as described above, and rerun `scripts/money` on your own registers.
Read any remaining warnings for the file or machine setting that needs attention.

`scripts/horizon` clears in the same pass. Immediately after the delete block it reports 0 overdue
and 0 upcoming, because every demo `**Due:**` line lived in a file you just removed. One line
survives longer, under `EVENT GATES`: the demo decision row whose review trigger is
`Gate: 30 real conversations logged`. That is a valid review shape, not a warning, and it goes when
you clear `ai/DECISIONS.md`.

---

## 5. How the guardrails work

Small scripts, each doing one job. They are the OS's reflexes.

| Guardrail | When it runs | What it does |
|---|---|---|
| `scripts/repo-doctor --staged` | pre-commit | Blocks the commit on secrets, wire and credential shapes, protected-path writes, fake office files, expired pages, resurrected tombstoned values, stale generated views. |
| `scripts/repo-doctor` (no arguments) | session start, on demand | The full check set, served from a fail-closed cache in `~/.cache/operator-os-repo-doctor/` when nothing it fingerprints has changed. `scripts/repo-doctor --uncached` - full scan that neither reads nor writes the startup cache. Any argument bypasses the cache. |
| `scripts/repo-doctor` (range) | pre-push | The backstop a bypassed commit cannot outlive. Resolves what the remote actually holds with `git ls-remote`, then scans every transferred commit in a throwaway worktree. Blocks and names the offending sha. |
| `scripts/horizon` | session start, the daily-log plan and `/weekly` modes | The deadline clock. Surfaces overdue items and anything due in the next 14 days from `**Due:**` tokens across the repo. |
| `scripts/money` | after any invoice change | Cash rollup. Parses the register into `MONEY.md`: collected, outstanding, run-rate, concentration by owner. Fails loud on an unparseable row, a total that disagrees, or an open receivable with no armed `**Due:**` line. An **empty** register is not a failure: it exits 0 and writes a zeroed rollup that says so, so a `$0` here never has to be read as a broken parser. |
| `scripts/funnel` | on demand, or in the morning brief after configuration | Send and reply counts, dated follow-ups, and gaps in local CSV or XLSX trackers. See [local outreach setup](#local-outreach-setup). |
| `scripts/backup-sensitive` | on demand, weekly via launchd (macOS) or cron (Linux) | Encrypted archive of the gitignored local-only files. Passphrase lives only in your Keychain, or on Linux in the 0600 file named by `OPERATOR_OS_BACKUP_PASSPHRASE_FILE`. |
| `scripts/pdf-check` / `scripts/docx-check` | inside the document skills | Proves a generated file is really that format, not renamed text, before you send it. |
| `scripts/sync-agent-adapters` | after routing or contract changes | Regenerates the cross-model adapter views from one owner. |
| `.claude/hooks/deny-env-access.py` | every tool call | Scans target fields, scoped selectors, lists, maps, bounded shell forms and patch target headers for a protected env-file target. Known prose and code fields stay writable; malformed envelopes fail closed. Keys are loaded by the wrapper scripts inside their own process. |
| `.claude/hooks/deny-destructive-git.py` | every shell tool call (in Claude Code, Bash, Monitor and PowerShell) | Denies no-verify commits and pushes, sweep staging (`add -A`, bare-dot adds, `commit -a`), hard resets, forced cleans, worktree-discarding checkout, restore and switch forms, branch force-deletes and forced or deleting pushes. Plain push stays open because the commit protocol requires it. `scripts/test-git-guard` proves both guards and all three host wiring files and prints the number of assertions it ran; run `--quick` while working, and the full suite and `scripts/test-windows-guards` after any edit to a guard, hook or wiring file. Both guards are wired for Codex in `.codex/hooks.json` and for Grok Build in `.grok/hooks/guards.json`; Codex hook trust must be armed interactively, and Grok needs folder trust (`grok --trust`), before they run there. Both hooks are thin adapters over `scripts/lib/agent_guards` and print a fail-closed deny if it cannot load. How the guard decides, its startup hardening (bytecode only in `~/.cache/operator-os/pycache`, and none on Windows) and its known false refusals: [`docs/guard.md`](docs/guard.md). |
| `scripts/artifact-receipt-check` | before an authorized client-facing send, and after it | Validates the approval receipt by itself, then the approval and transition receipts together: schema, exact bytes (SHA-256) and transition consistency. It cannot authenticate the quoted approval or a provider reference, and a clean result authorizes nothing. |

The env guard reads a tool-call envelope. That is a floor, not a fence: nested interpreters and
external state can synthesize a protected path without placing a detectable spelling or resolving
selector in the envelope, so use filesystem-level permissions where your host offers them and read
what the agent is about to run.

The design principle across all of them: **fail loud, never silently pass.** A guardrail that is not
sure stops you. A scan that could not complete is not a scan that came back clean.

### Local outreach setup

Try the fictional tracker with `python3 scripts/funnel --config knowledge/ops/funnel.json --as-of 2026-04-10`.
It shows six sends, one reply and three dated follow-ups. Run `python3 scripts/horizon --pages`
to see which reference pages need review. Try the signed and unsigned proposal examples with
`python3 scripts/test-proposal-layout` (add `--pdf` with Chrome and Poppler installed).

To use your tracker, say “set up my outreach tracker” or follow the [column mapping
and workbook instructions](docs/funnel.md). Keep existing personal settings on
upgrades. Say “update my operating preferences” to change individual standing orders
or tracker settings in a personalized copy. Skip any preference you want to leave alone.

Run `python3 scripts/morning-brief --stdout --no-network` to see your local outreach beside
the clock and logbook. Incomplete sources are named alongside confirmed follow-ups.

### The agent-hands failure contract

`scripts/x-fetch`, `scripts/li-fetch` and `scripts/reddit-scan` are the read tools an agent calls to
fetch outside data. They talk to providers over the network, so they fail more often than anything
else here, and an agent reading a failure as an empty result is how a live account gets written up
as a dead one. All three guarantee the same contract, and it is worth knowing because your agent
will be parsing their output:

- **Every failure is one line on stderr naming the provider, the operation and the cause. Never a
  traceback.** Exit is non-zero.
- **A missing key never touches the network.** `scripts/x-fetch` exits 1 naming both key variables;
  `scripts/li-fetch` exits 1 saying it refuses to run because an empty digest would read as a thin
  profile.
- Timeouts, dropped connections and provider 429/5xx are retried a bounded number of times with
  announced backoff. **4xx, non-JSON bodies and empty bodies are never retried**, because a decode
  fault repeats.
- An empty 200 body is reported as a provider fault, explicitly not as "nothing to report".
- A bad numeric flag is a one-line message, not a stack trace:
  `reddit-scan: --days needs a whole number, got 'abc'`, exit 1.

`scripts/reddit-scan` scans a grid, so its exit code answers "can I trust this file", not "was
everything perfect". **Exit 0 means the report stands**, with individual query failures listed under
its Query errors section. **Exit 1 means the artifact is incomplete** and says which kind at the top
of the file: `PARTIAL SCAN` (stopped early, keeps what it collected) or `FAILED SCAN` (nothing
answered, so the empty result is infrastructure, not market signal). It writes the report before it
records what it has seen, so a crash between the two can never mark candidates seen that no file
ever held.

### The escape hatch

`.repo-doctor-allow` holds narrow, dated exceptions:

```
<check-id> <path-glob>[::<token-glob>] reason=<text> expires=YYYY-MM-DD
```

`expires=` is mandatory and may not sit more than 90 days out, so an exception cannot quietly become
permanent. All three ways of getting it wrong are HARD violations that name the line number:
`allow-expired` when the date has passed, `allow-too-long` when it is more than 90 days out, and
`allow-syntax` on a malformed line. The syntax case skips only that line, so one typo cannot switch
the scanner off for everything under it.

Three details matter when using an exception.

1. The entry is read from the **pushing checkout**, not from the commit it excuses. So an entry added
   in a later commit does clear an older commit in the same push range. That is the remedy when a
   tightened check retroactively condemns something an unpushed commit carried legitimately.
2. `git commit --no-verify` skips the staged check for one commit only. The push-time range scan is
   what catches it. `git push --no-verify` excuses nothing and skips everything, so it is strictly
   the worse tool.
3. On a first push to an empty remote, this release's full history exceeds the hook's 50-commit cap.
   Split it at ancestor commits so each push introduces at most 50 commits. Count the first batch
   with `git rev-list --count <first-sha>` and each later one with
   `git rev-list --count <previous-sha>..<next-sha>`. Push each intermediate tip in order with
   `git push <remote> <sha>:refs/heads/main`, then push your branch.

   Once a batch fits, the scan can report `agent-adapter-check-broken` on older template commits
   whose registries the current generator rejects. For those historical registries, add this dated
   line to the pushing checkout's `.repo-doctor-allow` before retrying the batch.

   ```
   agent-adapter-check-broken scripts/sync-agent-adapters reason=first push of the template history expires=YYYY-MM-DD
   ```

   Use an expiry a few days out. The hook scans every commit in each batch. Remove the uncommitted
   line once the affected history has landed.

---

## 6. Daily use

Read each skill's `SKILL.md` before first use.

**daily-log** - the accountability, stats and journal layer. Four modes.

| Mode | What it does | How you invoke it |
|---|---|---|
| plan | Open the day, set tasks, sync with your calendar | **Say "plan my day"**, not `/plan` |
| standup | Mid-day check-in | `/standup`, or say "standup" |
| eod | Close the day, log what shipped, recompute stats | `/eod`, or say "log my day" |
| weekly | The week's rollup | `/weekly`, or say "weekly review" |

**There is no `/plan` command and typing it will not open your day.** Claude Code owns `/plan` as
its own built-in plan mode, so `.claude/commands/plan.md` deliberately does not exist and the
generator refuses to create it. Planning routes through a natural-language alias into the generated
daily-log skill instead. `ai/AGENT_ROUTES.json` owns the alias list, and these are the exact strings
it registers for the plan mode:

```
plan my day        plan the day        let's plan my day
let's plan the day daily plan          daily planning
```

The other three modes ship as thin command files as well as aliases, which is why they work either
way. Their alias sets, also from the registry: `standup` / `daily standup`; `eod` / `log my day` /
`end of day` / `close the day`; `weekly review` / `weekly retro`.

You speak, the agent writes the row. It never seeds its own tasks; the list is yours. Close the
previous open day before planning a new one.

**proposal-creator** - branded proposal, quote or SOW as PDF. Embeds a fresh-context fact-check and
a price-attack pass. Output -> `outputs/proposals/`. The shipped demo proposal PDF under
`outputs/proposals/` is regenerated with `TZ=UTC` in front of the generator command so its
`CreationDate` carries no local timezone offset; do the same before committing any PDF you intend to
publish (a client deliverable does not need it). Both generators require node and Google Chrome or
Chromium; see the Requirements line in section 2. For a PDF that will receive e-signature fields, set
`signatureLines: false` in the proposal data to keep the signature labels and drop the drawn lines.

**invoice-creator** - branded invoice as PDF. Always reads the next number from `INVOICE-LEDGER.md`,
never guesses. Wire block from `PAYMENT-DETAILS.md` only. Output -> `outputs/invoices/`. The
generator refuses data whose amounts or currency do not add up; check a data file without Chrome
with `node skills/invoice-creator/scripts/generate-invoice-html.js --check-data <data.json>`.

**business-profile-creator** - read-and-merge update of your business profile JSON. Never blank-slate
rebuilds.

**prospect-brief** - turns a prospect URL into a decision-ready brief against your qualification
ladder in `outputs/outbound/prospect-gate.md`. No send authority.

**research-doctrine** - self-routing research assurance protocol for decision-grade work (no mode or
phase to declare). Read `skills/research-doctrine/OPERATOR-INTERNAL.md` alongside `SKILL.md` when
running it in this repo.

**deep-research** - scoped retrieval executor (3+ search angles, up to 15 sources, 3-vote claim
verification); runs as a Phase B lane under research-doctrine.

**hard-task** - the Tier-2 protocol for high-stakes work no skill covers. `/hard-task` in Claude
Code, `$hard-task` in Codex; any other host reads `skills/hard-task/SKILL.md` and follows it.

**harvest** - end-of-session content harvest: 1-3 receipt-backed seeds to `outputs/content/seeds/`.
Never posts.

**onboard** - the first-run recipe behind "Set up Operator OS for me.": first-run steps, the
identity interview, rebrand, demo wipe, verification with `scripts/repo-doctor`, `scripts/money`
and `scripts/horizon`, first commit, plain-English summary. It never asks for bank or wire values
in the chat. `/onboard` in Claude Code, `$onboard` in Codex; any other host reads
`skills/onboard/SKILL.md`.

**decision-gauntlet** - chat-only stress test of an idea, plan, price or build, one question per
turn. Writes nothing; ends with a non-authorizing `CHAT-ONLY SURVIVES`, `DIES` or `PARKED`.

**call-debrief** - turns a call, transcript or recollection into eight evidence-bounded sections and
routes durable facts and real commitments into their existing owner files. No transcript vault.

**run-coding-session** - plans and builds substantial coding work, here, in another repository or
greenfield: baseline first, a `grill-me` interview, a spec and tickets in the task folder, a frozen
task contract, one fresh builder per ticket with a commit each, executable gates, and one
fresh-context evaluation of the finished build. Not for a one- or two-file fix. Its line budget is
installed only on your recorded approval, asked at first setup and wired at session start (see the
optional table in section 2).

**The vendored craft library** - 24 third-party reference skills for copy, page types, CRO, SEO,
design-engineering, and planning and building code (`grill-me`, `grilling`, `to-spec`,
`to-tickets`, `implement`, `tdd`, `setup-matt-pocock-skills`). Five are marked user-invoked.
You can request them by name. Within `run-coding-session`, the spec step invokes `to-spec` and the
breakdown step invokes `to-tickets`. The model can start `grilling` and `tdd` directly. Your doctrine,
voice and pricing rules take precedence. See `skills/VENDORED.md` for provenance and corrections.

---

## 7. The conventions that keep it from rotting

These are the habits that make a repo-as-business survive contact with time. They are enforced
mechanically where a check is possible.

- **Status banners.** A superseded file or number gets a bolded `SUPERSEDED - see <path>` line at
  the top, or the dead number gets struck through. A file that dies without a successor gets
  `**DEAD - <why>**`.
- **Expiry.** Anything true-today-not-forever carries `**Stale after:** YYYY-MM-DD` with a word on
  why. `repo-doctor` flags expired pages, so staleness announces itself.
- **Dated commitments.** Anything with a deadline carries `**Due:** YYYY-MM-DD - <what>` in the file
  that owns it. Resolve it by striking it through with the outcome, never by deleting it silently.
- **Tombstones.** Superseding a number means, in the same session: grep the dead value repo-wide,
  banner every hit, and add the string to `ai/TOMBSTONES.md`. `repo-doctor` then blocks it from
  coming back un-bannered.
- **One owner per state fact.** A price, deal stage or KPI lives in exactly one file. Satellites
  point at the owner. Every copy is a future stale line.
- **Error ledger.** Any mistake that reached you or a client gets one line in `ai/ERRORS.md` with
  the control that now prevents it. New rules must trace to a real entry there. No speculative
  process.
- **Fix error classes by single-sourcing.** Fix a recurring error class by single-sourcing the fact,
  not by adding a rule.

### Upgrades

There is no upgrade tool. Your identity edits live in the files section 3 names (`CLAUDE.md`, the
generators, `scripts/money`, `scripts/repo-doctor`, `scripts/backup-sensitive`, the plists,
`scripts/sync-agent-adapters`, and the canonical knowledge files), and several of those are the same
files a later template release changes. So each release is merged by hand, the same way every time.
Keeping your first rebrand as one clean commit makes that merge readable later. A config layer that
separates identity from machinery is the intended fix; it is not shipped.

1. **Read the release first.** Open its entry in `CHANGELOG.md` on the template, including its
   Migration block if it has one. Start from a clean working tree on `main`.
2. **Fetch the release.** Add the template as a remote once, then fetch its tags at each release:

   ```bash
   git remote add template https://github.com/aidvgg/operator-os.git
   git fetch template --tags
   ```

3. **Bring in the release.** For a clone with shared history, leave the merge pending so you can
   verify and record the entire upgrade in one commit, even if Git could fast-forward.

   ```bash
   git merge --no-ff --no-commit v2.6.0
   ```

   If your copy has no shared history (made with "Use this template", or copied as files), apply the
   delta between the release you last took and the new one as a patch instead. The fetch above put
   both tags' files in your repo, so `-3` can fall back to a three-way merge per file:

   ```bash
   git diff v2.5.0 v2.6.0 | git apply -3
   ```

4. **Resolve conflicts by file class**, using the section 3 list of identity files:
   - **Machinery** (`scripts/`, `.claude/hooks/`, `.codex/`, `.grok/`, `skills/`, `.githooks/`,
     `.github/`) takes the release side, unless you customised that file on purpose. Then re-apply
     your operator constants on top: the identity lines section 3 names inside `scripts/repo-doctor`,
     `scripts/money`, the generators and the other machinery files.
   - **Identity and state** (`knowledge/`, `ai/`, `outputs/`, and the operator constants) keeps
     your side, with one exception. Merge `ai/AGENT_ROUTES.json` row by row so it includes both
     your local skills and routes and those supplied by the release.

   Stage resolved files by name. On Windows, check the hooks after either upgrade path.

   ```bash
   git ls-files --eol .githooks/
   ```

   If a hook shows `w/crlf`, make sure the index holds the hook contents you intend to keep.
   Run both commands yourself, then repeat the check. Both hooks should show `w/lf`.

   ```bash
   rm .githooks/pre-commit .githooks/pre-push
   git checkout-index -u -- .githooks/pre-commit .githooks/pre-push
   ```

5. **Re-run the rebrand sweep.** Run the `skills/onboard` prose sweep (its step D9) again over the
   merged tree, because a release can add a new place where your name is functional, not prose.
   Check section 3d-bis and apply the Migration items that affect your checkout.
6. **Regenerate and verify.** On Windows, run `python scripts/sync-agent-adapters --write` after
   the patch or merge. It repairs the Git index modes for the files it checks, including the
   generator itself in a repository created from copied files. Run the sequence from the repo root
   using `python` on Windows or `python3` on macOS and Linux.

   ```bash
   python scripts/sync-agent-adapters --write
   python scripts/sync-agent-adapters --check
   python scripts/repo-doctor
   python scripts/test-git-guard
   ```

7. **Re-arm host trust.** If the release changed `.codex/hooks.json`, re-arm Codex hook trust in
   `/hooks`. If approving the line budget added user-level Codex hooks, trust those entries there
   too. If the release changed anything under `.grok/`, run `grok --trust` at the repo root again.
8. **Commit the verified upgrade.** Stage the rebrand, generated views and any migration edits by
   path, including the budget record if you made one. Review `git diff --cached --stat` before
   recording the upgrade.

   ```bash
   git commit -m "Upgrade Operator OS to v2.6.0"
   ```

#### Let your agent do it

Paste this into Claude Code or Codex from the repo root, with the version filled in.

```text
Upgrade this Operator OS repo to template release vX.Y.Z. Work only in this repo, from its root, and never open any key file (the dot-env files).

Keep my identity and state in CLAUDE.md's Who and How sections, knowledge/, ai/, outputs/ and the operator constants in SETUP.md section 3 (my name, business name, the OPERATOR constant in scripts/artifact-receipt-check, the plist labels, the money and backup constants). Merge ai/AGENT_ROUTES.json row by row. Machinery includes scripts/, .claude/hooks/, .codex/, .grok/, skills/, .githooks/, .github/, the generators and the generated views. Do not push, do not delete knowledge, and stop and ask me before any step that would lose a line I wrote. On Windows, start each Python script through its interpreter (python scripts/<name>).

Steps:
1. Preflight. Confirm the tree is clean (git status). Create a safety branch from the current commit named pre-upgrade-vX.Y.Z. Run scripts/repo-doctor and scripts/test-git-guard and record their last lines as the baseline.
2. Fetch the release. Add the remote if missing: git remote add template https://github.com/aidvgg/operator-os.git. Then git fetch template --tags. Confirm the tag vX.Y.Z exists and read the Migration block for that version in the template's CHANGELOG.md (git show vX.Y.Z:CHANGELOG.md).
3. If git merge-base HEAD vX.Y.Z succeeds, run git merge --no-ff --no-commit vX.Y.Z. Otherwise apply the patch with git diff <previous tag I am on> vX.Y.Z | git apply -3.
4. Resolve conflicts by file class. Machinery takes the release side unless I customised it. List any machinery file I changed and ask before overwriting it. Keep my identity and state. In ai/AGENT_ROUTES.json keep my rows and the release's rows. In mixed files (CLAUDE.md, scripts/money, scripts/repo-doctor, the generators), keep my constants and take the release logic hunk by hunk. Stage resolved files by name. On Windows run git ls-files --eol .githooks/ on either upgrade path. If a hook shows w/crlf, have me run the two repair commands in section 7 step 4 and check again.
5. Re-run the rebrand. Follow skills/onboard/SKILL.md's rebrand sweep so any new place where the operator's name is functional gets my values. Grep the tree for the template's example name and business name afterwards; both must be gone from files I own.
6. Apply the Migration items for my checkout. Ask for any value only I can supply, including my budget decision. Have me enter any secret locally.
7. Regenerate and verify. After a Windows patch or merge run python scripts/sync-agent-adapters --write to repair the generated views and their index modes. Use python3 on macOS or Linux. Run the adapter --check, the doctor, the guard suite and the release's CI suites for this platform. Compare with the baseline from step 1. Fix causes without adding allow entries.
8. Re-arm hosts. For a changed project .codex/hooks.json, have me open /hooks at the repo root. If approval added user-level Codex budget hooks, have me trust those too. If .grok/ changed or is new, tell me to run grok --trust. If .claude/settings.json changed, say so.
9. Stage the upgrade paths by name, review the staged changes and run git commit -m "Upgrade Operator OS to vX.Y.Z". Report the safety branch name.

Report: baseline and final gate lines, every conflicted file and how it was resolved, every machinery file I had customised, every migration item applied or handed to me, and anything you could not do.
```

### Rhythm

- **Session start:** the agent reads `CLAUDE.md`, then `knowledge/memory.md`, then the topic files
  for the task, then the decision ledger through `scripts/ledger-index` before anything
  decision-shaped. Claude Code loads the first two at session start and reads the topic files whole
  with its Read tool; other hosts page all three through `scripts/read-context`. `horizon` surfaces
  what is due.
- **When you learn something durable** (a client, a price, a decision): it goes into `knowledge/`.
  Refine the existing line, do not append a parallel one. Let stale things die.
- **A session that wrote `knowledge/`** ends with commit and push. Git is the backup and the audit
  trail for the repo that is your business. The hooks have the last word.

That is the loop. The repo remembers so you do not have to.
