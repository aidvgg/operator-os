# skills/

One folder per skill, each with a `SKILL.md` (the instructions) plus any `scripts/`, `assets/`, `references/` it needs. **Read the `SKILL.md` before running the skill**, every time. The folder is the unit: a new skill always gets its own `skills/<name>/`, never a loose file at this level.

`CLAUDE.md` ("Skills" section) is the authoritative inventory: invocation rules, write licences, verification gates, local-run notes. This file lists what exists and points there for policy, so the two cannot drift into a fight. Provider discovery wrappers (`AGENTS.md`, `GEMINI.md`, `.github/copilot-instructions.md`, the generated skill views) come from `ai/AGENT_ROUTES.json`; they point here and never own workflow policy.

## First-party (13)

Written for this operation. These are the ones that carry write licences and verification gates, all defined in `CLAUDE.md`.

- `proposal-creator` - client-facing proposals, quotes and SOWs, print HTML rendered to PDF. Carries two mandatory fresh-context verification gates.
- `invoice-creator` - branded invoices, print HTML to PDF. Takes the invoice number from the ledger, never from recall, and reads the wire block from the local-only payment-details file.
- `daily-log` - the daily operating logbook: plan, standup, end of day, weekly review. Accountability and stats, not a capture inbox.
- `business-profile-creator` - read-and-merge update of the business profile JSON. Never a blank-slate rebuild.
- `prospect-brief` - turns a prospect URL into a decision-ready brief: qualification ladder applied as written, pain-bank match, opener prep. No send authority.
- `research-doctrine` - self-routing epistemic assurance for research and decisions: atomic coverage, assurance classes, fresh-context closure. Its `OPERATOR-INTERNAL.md` binds the generic doctrine to this repo's paths; read it alongside `SKILL.md` when running it here.
- `deep-research` - scoped retrieval executor: 3+ search angles, up to 15 sources, 3-vote claim verification. Runs as a Phase B lane under `research-doctrine`.
- `hard-task` - the Tier-2 protocol for high-stakes work no skill covers; `/hard-task` in Claude Code, `$hard-task` in Codex, read directly on any other host.
- `harvest` - end-of-session content harvest: 1-3 receipt-backed seeds to `outputs/content/seeds/`. Never posts.
- `onboard` - takes a fresh clone from the shipped demo to one person's business: first-run steps, a plain-language interview one question at a time, the rebrand, the demo wipe, verification with the repo's own scripts, and the first commit. `/onboard` in Claude Code, `$onboard` in Codex, or just say "Set up Operator OS for me". Never reads the payment or key files, never pushes. Its replacement files for the registers and the core live in `skills/onboard/templates/`.
- `decision-gauntlet` - chat-only stress test of an idea, plan, price or build, one judgment question per turn. Writes nothing; ends with a non-authorizing `CHAT-ONLY` recommendation.
- `call-debrief` - a call, transcript or recollection into eight evidence-bounded sections, with durable facts and real commitments routed into existing owners. No transcript vault or call registry.
- `run-coding-session` - plans and builds substantial coding work here, in another repository or greenfield: baseline, `grill-me` interview, spec and tickets, frozen task contract, one fresh builder per ticket, executable gates, one fresh-context evaluation of the finished build. Not for a one- or two-file fix. Its net line budget is installed only on the operator's recorded approval, asked at first setup and wired at session start.

## Vendored reference library (24)

Third-party craft skills for copy, page types, CRO and SEO, design and build, plus seven for planning and building code: `grill-me`, `grilling`, `to-spec`, `to-tickets`, `implement`, `tdd`, `setup-matt-pocock-skills` (all but `grilling` and `tdd` are user-invoked). Provenance and licence, one row per vendored item, the plan-and-build local corrections, plus the deliberately-skipped list: `VENDORED.md`. Licence and attribution files in tree: `LICENSE-mengto-skills` and `NOTICE-mengto.md` (the four MengTo-origin skills) and `grilling/LICENSE` (the seven plan-and-build skills). Ten of the twenty-four carry no licence text in tree; `VENDORED.md` records their licence as evidenced rather than asserting one.

They are reference-tier. First-party doctrine wins every conflict (precedence, voice, pricing policy, send authority), none of them carries a `knowledge/` write licence, and none of them can authorize a send.

## Packaging

No packaged `.skill` bundles live in this repo. The extracted folders are what run locally and are always authoritative; a bundle is a build product that goes stale the moment the folder moves, so build one only when you need to import a skill into claude.ai, and rebuild it every time.

Generic command: `cd skills && rm -f <name>.skill && zip -r <name>.skill <name> -x "*.DS_Store"`

A skill folder may carry internal-only files that need extra exclusions. The authoritative per-skill command then lives inside that skill's folder: `research-doctrine` excludes `OPERATOR-INTERNAL.md`, which must never ship.
