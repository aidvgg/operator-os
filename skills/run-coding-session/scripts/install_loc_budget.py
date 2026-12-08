#!/usr/bin/env python3
"""Wire the ΔLOC budget into every Claude Code and Codex session on this machine, only on the
operator's recorded decision (see loc_budget.RECORD). Idempotent.

  install_loc_budget.py [--ensure]             no decision: say to ask the operator; declined: nothing;
                                               approved: wire what is missing, each changed file first
                                               copied to <file>.bak-loc-budget
  install_loc_budget.py --approve N [--by NAME]  record an approved budget of N, then wire
  install_loc_budget.py --decline [--by NAME]    record a no; wire nothing
  install_loc_budget.py --check                change nothing; exit 1 if any wiring is missing
"""

from __future__ import annotations

import errno
import json
import os
import shlex
import shutil
import sys
from datetime import date
from functools import partial
from pathlib import Path

from loc_budget import RECORD, budget_number, decision, warn_invalid_budget


def python_command(script: Path) -> str:
    path = str(script)
    if "'" in path:
        # Start the argument unquoted so PowerShell joins the quoted pieces just as Bash does.
        path = script.as_posix()
        return "python3 " + path[0] + shlex.quote(path[1:])
    return "python3 " + shlex.quote(path)


HERE = Path(__file__).resolve().parent
CHECKER = HERE / "loc_budget.py"
COMMAND = python_command(Path(__file__).resolve())
ASK = (
    f"Line budget: no decision recorded in {RECORD}. Do not pick a number: ask the operator for a line "
    f"budget (300 is the default) or a no, then record the answer with `{COMMAND} --approve N --by NAME` "
    f"or `{COMMAND} --decline --by NAME`."
)
# Naming the interpreter lets the same command start under Git Bash (Claude Code) and PowerShell (Codex).
HOOK = f"{python_command(CHECKER)} hook"
RULE = HERE.parent / "references" / "delta-loc-budget.md"
HOME = Path.home()
CODEX_DIR = Path(os.environ.get("CODEX_HOME") or HOME / ".codex")
HOOKS = {
    HOME / ".claude" / "settings.json": (
        "claude",
        [("SessionStart", None), ("PreToolUse", "Edit|Write|MultiEdit|NotebookEdit"), ("Stop", None)],
    ),
    CODEX_DIR / "hooks.json": ("codex", [("SessionStart", "startup|resume|clear|compact"), ("Stop", None)]),
}
SENTENCE = f"Before any coding task, read {RULE} and follow it."
INSTRUCTIONS = {
    # An @ import stops at whitespace, so a rule path holding a space gets the plain sentence.
    HOME / ".claude" / "CLAUDE.md": SENTENCE if any(c.isspace() for c in str(RULE)) else f"@{RULE}",
    CODEX_DIR / "AGENTS.md": SENTENCE,
}


class Layout(Exception):
    """A hook file whose hooks are not in the shape this installer reads and writes."""


WHY = (  # first match wins; anything else is a fault in this script and shows its traceback
    (UnicodeDecodeError, "it is not UTF-8 text"),
    (UnicodeEncodeError, "it holds an escaped lone surrogate, which cannot be written back as UTF-8"),
    (IsADirectoryError, "it is a folder, not a file"),
    (OSError, "it cannot be read or written safely ({0.strerror})"),
    (RecursionError, "it is nested too deeply to read"),
    (json.JSONDecodeError, "it is not valid JSON"),
    (Layout, "its hooks are not in the expected layout"),
)


def write(path: Path, text: str) -> None:
    """Replace the file whole, or leave it and everything beside it as it was."""
    data = text.encode("utf-8")  # fails here, before anything is touched
    path = path.resolve()  # a linked file is replaced where it lives, and the link is kept
    backup = path.with_name(path.name + ".bak-loc-budget")
    if backup.exists() and not backup.is_file():
        raise FileExistsError(errno.EEXIST, f"{backup.name} is not a regular file, so no backup can be kept")
    if path.exists() and not os.access(path, os.W_OK):
        raise PermissionError(errno.EACCES, "the file is read-only")
    new_backup = path.exists() and not backup.exists()  # the copy from before the first change is the rollback
    temporary = path.with_name(f"{path.name}.{os.getpid()}.tmp-loc-budget")
    handle = open(temporary, "xb")  # exclusive, so the cleanup below only ever removes this run's file
    try:
        with handle:
            handle.write(data)
        if path.exists():
            shutil.copymode(path, temporary)
        if new_backup:
            shutil.copy2(path, backup)
        os.replace(temporary, path)
    except BaseException:
        temporary.unlink(missing_ok=True)
        if new_backup:
            backup.unlink(missing_ok=True)
        raise


MODES = ("--ensure", "--check", "--approve", "--decline")
NAME_LIMIT = 80


def parse(argv: list[str]) -> tuple[str, int, str] | None:
    """(mode, budget, by) when the arguments are exactly the documented ones, else None."""
    modes, values, args = [], {}, iter(argv)
    for arg in args:
        if arg not in MODES + ("--by",) or arg in values:
            return None
        if arg in ("--approve", "--by"):
            values[arg] = next(args, "")  # --by given bare names nobody
        modes += [arg] if arg in MODES else []
    mode, by = (modes or ["--ensure"])[0], values.get("--by", "operator")
    by_fits = mode in ("--approve", "--decline") or "--by" not in values  # a name only goes with a record
    name_ok = by.strip() and not by.startswith("-") and by.isprintable() and len(by) <= NAME_LIMIT
    if len(modes) > 1 or not by_fits or not name_ok:
        return None
    budget = budget_number(values["--approve"]) if mode == "--approve" else 0
    return None if budget is None else (mode, budget, by)


def main(argv: list[str]) -> int:
    if decision().get("decision") != "declined":  # a declined record keeps every session start silent
        warn_invalid_budget()
    parsed = parse(argv)
    if not parsed:
        print(__doc__, file=sys.stderr)
        return 2
    mode, budget, by = parsed
    if mode == "--check":
        return wire(check=True)
    if mode != "--ensure":
        record = {
            "decision": "approved" if budget else "declined", "budget": budget,
            "date": date.today().isoformat(), "by": by,
        }
        try:
            RECORD.parent.mkdir(parents=True, exist_ok=True)
            write(RECORD, json.dumps(record, indent=2) + "\n")
        except OSError as error:
            print(f"could not record the line budget in {RECORD}: {error}", file=sys.stderr)
            return 1
        print(f"recorded: line budget {record['decision']}" + (f" at {budget}" if budget else "") + f" in {RECORD}")
    else:
        record = decision()
    if not record:
        print(ASK)
        return 0
    return wire(check=False) if record["decision"] == "approved" else 0


def budget_hooks(groups: object, host: str):
    """Yield the matching command entries and their interpreter prefix after validating the layout."""
    groups_ok = isinstance(groups, list) and all(isinstance(group, dict) for group in groups)
    if not groups_ok or not all(isinstance(group.get("hooks", []), list) for group in groups):
        raise Layout
    hooks = [hook for group in groups for hook in group.get("hooks", [])]
    if not all(isinstance(hook, dict) and isinstance(hook.get("command", ""), str) for hook in hooks):
        raise Layout
    for hook in hooks:
        try:
            args = shlex.split(hook.get("command", ""))
        except ValueError:  # an unrelated shell command need not be a list of quoted arguments
            continue
        if (len(args) >= 3 and args[-2:] == ["hook", host] and Path(args[-3]) == CHECKER
                and args[:-3] in ([], ["python"], ["python3"])):
            yield hook, args[:-3]


def hook_file(path: Path, host: str, events: list) -> tuple[list[str], str]:
    data = json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else {}
    hooks, added = data.setdefault("hooks", {}) if isinstance(data, dict) else None, []
    if not isinstance(hooks, dict):
        raise Layout
    current = f"{HOOK} {host}"
    previous = f"python3 {shlex.quote(str(CHECKER))} hook {host}"
    for event, matcher in events:
        groups = hooks.setdefault(event, [])
        matches = list(budget_hooks(groups, host))
        if matches:
            stale = [hook for hook, prefix in matches if not prefix or (previous != current and hook["command"] == previous)]
            if os.name != "nt" or not stale:
                continue
            for hook in stale:
                hook["command"] = current
        else:
            group = {"hooks": [{"type": "command", "command": current, "timeout": 60}]}
            groups.append({"matcher": matcher, **group} if matcher else group)
        added.append(f"{path}: {event} hook")
    return added, json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def pointer_file(path: Path, line: str) -> tuple[list[str], str]:
    text = path.read_bytes().decode("utf-8") if path.exists() else ""
    old = f"@{RULE}"
    updated = "".join(
        part.replace(old, line) if part.rstrip("\r\n").removeprefix("\ufeff") == old else part
        for part in text.splitlines(keepends=True)
    )
    if path.name == "CLAUDE.md" and updated != text:
        return [f"{path}: rule pointer"], updated
    if str(RULE) in text:
        return [], text
    ending = next((eol for eol in ("\r\n", "\n", "\r") if eol in text), "\n")
    separator = ending if text.removeprefix("\ufeff").strip() else ""
    block = f"# Coding tasks{ending}{ending}{line}{ending}"
    return [f"{path}: rule pointer"], text + separator + block


def wire(check: bool) -> int:
    missing, skipped = [], []
    jobs = [(path, partial(hook_file, path, *spec)) for path, spec in HOOKS.items()]
    jobs += [(path, partial(pointer_file, path, line)) for path, line in INSTRUCTIONS.items()]
    jobs = [(path, change) for path, change in jobs if path.parent.is_dir()]
    if not jobs:
        print("Line budget: no host folder found.")
        return int(check)
    for path, change in jobs:
        try:
            if path.is_dir():
                raise IsADirectoryError(errno.EISDIR, "a folder")
            added, text = change()
            if added and not check:
                write(path, text)
        except tuple(kind for kind, _ in WHY) as error:
            # One unusable file never stops the others or shows a traceback at session start.
            why = next(reason for kinds, reason in WHY if isinstance(error, kinds))
            skipped.append(f"skipped: {path}: {why.format(error)}; left unchanged, fix it by hand")
            continue
        missing += added
    verb = "missing" if check else "installed"
    if missing or skipped or check:
        print("\n".join(skipped + [f"{verb}: {item}" for item in missing]) or "ΔLOC budget already wired everywhere")
    if not check and any(item.startswith(f"{CODEX_DIR / 'hooks.json'}:") for item in missing):
        print("Codex runs new hooks only after you trust them: open `codex`, run /hooks, trust both entries.")
    return 1 if (missing or skipped) and check else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="backslashreplace")  # a non-UTF-8 console never crashes the install
    raise SystemExit(main(sys.argv[1:]))
