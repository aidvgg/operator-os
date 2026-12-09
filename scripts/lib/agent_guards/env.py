"""Env / provider-key command parser, the new half of the union (union.py): it
runs only when the old checks (legacy_env.py) allow, and only adds denials.

The wrappers load provider keys inside their own process. Agent tools may write
prose or code that discusses the control, but no tool may target the protected
paths directly, select them through a glob, or use the bounded direct shell
reconstruction forms normalized below.

Claude Code runs this hook for every tool. Known prose and code fields on its
built-ins are exempt, while unknown tools are scanned conservatively. Codex
projects shell calls to `Bash` plus a string `command`, and native edits
to `apply_patch` plus the raw patch string. Grok Build sends camelCase
`toolName` / `toolInput`, with shell as `run_terminal_command` and edits as
`search_replace` / `write`. Patch bodies are content, so only recognized target
headers are scanned. Unknown header grammar fails closed.

This command-string layer remains a floor, not a complete filesystem fence.
Nested interpreters can synthesize a path without ever placing its spelling or
a resolving glob in the hook envelope. Codex has a per-path filesystem profile,
but this repo has not adopted it. See .codex/README.md.

Fixtures: scripts/test-git-guard.
"""
import fnmatch
import os
import re
import stat
import time
from urllib.parse import unquote

# GuardDeny / envelope_tool imported below after constants


DENY_REASON = (
    ".env files hold live API keys and are off-limits to all AI tool access. "
    "Call wrapper scripts such as scripts/x-fetch or scripts/li-fetch instead; "
    "they load the keys in their own process."
)

# A detail-bearing deny is a fail-closed, NOT a detected protected-path match.
# It must never lead with the key-file claim, or a parse failure reads as an
# .env touch and sends the operator chasing the wrong fix (heredoc-apostrophe
# false-deny, found in use).
FAIL_CLOSED_REASON = (
    "Blocked by the .env access guard, which failed closed: it could not "
    "confirm the tool call is safe, so it denied WITHOUT matching a protected "
    "path. This is not a detected .env access."
)


class FailClosed(Exception):
    """A command could not be parsed or analyzed; deny, but not as a match."""


# Past this many seconds an evaluation stops and fails closed: the hosts stop a
# guard hook at 10 seconds, and a hook stopped there has denied nothing.
# scripts/test-git-guard holds it strictly under the smallest guard timeout the
# host files set.
TIME_BUDGET_SECONDS = 5.0
TOO_LARGE = "too large to check in time; split the command"


from .common import GuardDeny, envelope_tool, ShellWord, normalize_shell_quotes, SHELL_SOURCE_WORD, code_sink_texts, RESOLVED
from .git import argument_roles, shell_tokens, shell_commands, command_substitutions, TooLarge, is_absolute, git_bash_drives


def make_deny(detail=None):
    """Build a GuardDeny with match or fail-closed reason strings (unchanged)."""
    reason = DENY_REASON if detail is None else FAIL_CLOSED_REASON + " [" + detail + "]"
    return GuardDeny(reason, rule=None if detail is None else "fail-closed")


# Default project root for import-time discovery when used as a library without
# an explicit root (hooks always pass project_root to evaluate_*).
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))


def read_metadata_line(path, prefix=None):
    """Read one bounded Git metadata pointer, rejecting ambiguous shapes."""
    with open(path, encoding="utf-8") as handle:
        value = handle.read(16385)
    if len(value) > 16384 or "\x00" in value:
        raise ValueError("malformed Git metadata")
    lines = [line.strip() for line in value.splitlines() if line.strip()]
    if len(lines) != 1:
        raise ValueError("malformed Git metadata")
    value = lines[0]
    if prefix is not None:
        marker = prefix + ":"
        if not value.lower().startswith(marker.lower()):
            raise ValueError("malformed Git metadata")
        value = value[len(marker):].strip()
    if not value:
        raise ValueError("malformed Git metadata")
    return value


def resolve_metadata_path(value, relative_to):
    path = value if is_absolute(value) else os.path.join(relative_to, value)
    return os.path.realpath(os.path.normpath(path))


def discover_protected_roots(project_root):
    """Resolve the current, primary, and registered linked worktree roots."""
    marker = os.path.join(project_root, ".git")
    if os.path.isdir(marker):
        common_dir = os.path.realpath(marker)
    elif os.path.isfile(marker):
        git_dir = resolve_metadata_path(
            read_metadata_line(marker, "gitdir"), project_root)
        if not os.path.isdir(git_dir):
            raise ValueError("malformed Git metadata")
        common_dir = resolve_metadata_path(
            read_metadata_line(os.path.join(git_dir, "commondir")), git_dir)
    else:
        raise ValueError("malformed Git metadata")

    if not os.path.isdir(common_dir) or os.path.basename(common_dir) != ".git":
        raise ValueError("malformed Git metadata")

    roots = [os.path.realpath(project_root), os.path.dirname(common_dir)]
    worktrees_dir = os.path.join(common_dir, "worktrees")
    if os.path.exists(worktrees_dir) and not os.path.isdir(worktrees_dir):
        raise ValueError("malformed Git metadata")
    if os.path.isdir(worktrees_dir):
        for name in sorted(os.listdir(worktrees_dir)):
            admin_dir = os.path.join(worktrees_dir, name)
            if not os.path.isdir(admin_dir):
                continue
            git_marker = resolve_metadata_path(
                read_metadata_line(os.path.join(admin_dir, "gitdir")), admin_dir)
            if os.path.basename(git_marker) != ".git":
                raise ValueError("malformed Git metadata")
            roots.append(os.path.dirname(git_marker))
    return tuple(dict.fromkeys(os.path.realpath(root) for root in roots))


def bind_project_root(project_root):
    """Set module PROJECT_ROOT / PROTECTED_ROOTS for a checkout (thread-unsafe)."""
    global PROJECT_ROOT, PROTECTED_ROOTS, PROTECTED_ROOTS_ERROR
    PROJECT_ROOT = os.path.abspath(project_root)
    try:
        PROTECTED_ROOTS = discover_protected_roots(PROJECT_ROOT)
        PROTECTED_ROOTS_ERROR = False
    except Exception:
        PROTECTED_ROOTS = ()
        PROTECTED_ROOTS_ERROR = True


try:
    PROTECTED_ROOTS = discover_protected_roots(PROJECT_ROOT)
    PROTECTED_ROOTS_ERROR = False
except Exception:
    PROTECTED_ROOTS = ()
    PROTECTED_ROOTS_ERROR = True
PROTECTED_BASENAMES = (
    ".env",
    ".env.local",
    ".env.production",
    ".env.development",
    ".env.staging",
    ".env.test",
)
PATH_TOKEN = re.compile(
    r"(?<![\w.-])\.env(?:\.[\w.-]+)?\b", re.IGNORECASE)
# The two passes of normalize_shell_variables: a braced form that is more than
# a bare name (an operator such as ${X:-y}), then the plain forms $X and ${X},
# which name the same variable and so take the same value.
BRACED_OPERATOR_VARIABLE = re.compile(r"\$\{(?![A-Za-z_][A-Za-z0-9_]*\})([^{}]*)\}")
PLAIN_SHELL_VARIABLE = re.compile(
    r"\$(?:\{([A-Za-z_][A-Za-z0-9_]*)\}|([A-Za-z_][A-Za-z0-9_]*|[0-9]+))")
# NAME=value. A wholly quoted value loses its quotes; any other value keeps the
# quoted parts it holds, and a quote it never closes is not part of it, so the
# NAME=$NAME inside `echo "NAME=$NAME"` does not swallow the closing quote (if it
# did, every such echo would fail closed as unbalanced quoting).
SHELL_ASSIGNMENT = re.compile(
    r"(?<![A-Za-z0-9_])([A-Za-z_][A-Za-z0-9_]*)="
    r"(?:'([^']*)'(?=[\s;&|()]|$)|\"([^\"]*)\"(?=[\s;&|()]|$)"
    r"|((?:[^\s;&|()'\"]|'[^']*'|\"[^\"]*\")*))")
PARAMETER_ALTERNATIVE = re.compile(
    r"^([A-Za-z_][A-Za-z0-9_]*)(:?[-+=?])(.*)$", re.DOTALL)
BRACE_GROUP = re.compile(r"\{([^{}]*,[^{}]*)\}")
GLOB_META = ("*", "?", "[")
POSIX_GLOB_CLASS = re.compile(r"\[\[:([a-z]+):\]\]", re.IGNORECASE)
POSIX_GLOB_RANGES = {
    "alnum": "0-9A-Za-z",
    "alpha": "A-Za-z",
    "blank": " \t",
    "digit": "0-9",
    "lower": "a-z",
    "space": " \t\r\n",
    "upper": "A-Z",
    "word": "0-9A-Za-z_",
    "xdigit": "0-9A-Fa-f",
}

PATCH_HEADER = re.compile(
    r"^\*\*\*[ \t]+(?:Add File|Update File|Delete File|Move to):"
    r"[ \t]*(\S.*?)[ \t]*$",
    re.MULTILINE | re.IGNORECASE)
PATCH_HEADERISH = re.compile(
    r"^\*\*\*[ \t]+([^:\r\n]+):[ \t]*(\S.*?)[ \t]*$",
    re.MULTILINE)
PATCH_VERBS = {"add file", "update file", "delete file", "move to"}

# These fields are content on the named built-ins, not file selectors. Inner
# Agent and Workflow tool calls still pass through PreToolUse independently.
CONTENT_FIELDS = {
    "agent": {"description", "prompt"},
    "bash": {"description"},
    "edit": {"new_string", "old_string"},
    "grep": {"pattern"},
    "monitor": {"description"},
    "notebookedit": {"new_source"},
    "powershell": {"description"},
    "task": {"description", "prompt"},
    "workflow": {"description", "script"},
    "write": {"content"},
    "search_replace": {"old_string", "new_string"},
    "run_terminal_command": {"description"},
}
GLOB_FIELDS = {
    "file_glob", "file_globs", "files_glob", "glob", "globs",
    "include", "includes", "pattern", "patterns", "selector", "selectors",
}
SHELL_OPERATOR_CHARS = frozenset(";&|()")


def path_token_hits(value):
    """Return True when a target-shaped string directly names the file class."""
    return bool(PATH_TOKEN.search(unquote(value).replace("\\", "/")))


# Filled per evaluation (check_env_command / check_env_tool reset it): resolved
# paths, the resolved protected set, the candidates below
# each directory, and the deadline. Existence can change between calls.
_EVALUATION = {}
LINK_HOPS = 40
# A Windows junction is followed as a link is; os.lstat reports it by this tag (Python 3.8+).
JUNCTION = getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", None)


def start_budget():
    _EVALUATION["deadline"] = time.monotonic() + TIME_BUDGET_SECONDS
    RESOLVED.clear()


def spend():
    """Fail closed once the evaluation has run past its time budget."""
    deadline = _EVALUATION.get("deadline")
    if deadline is not None and time.monotonic() > deadline:
        raise FailClosed(TOO_LARGE)


def under_proc(path):
    return path == "/proc" or path.startswith("/proc/")


def real_path(path):
    """os.path.realpath for an existing absolute path, walked by hand so it never
    enters /proc (there a path names this guard's process, not the caller's).

    None when the path is relative, a component is missing or unreadable, a link
    chain loops or runs past LINK_HOPS, or the walk would enter /proc. Errors are
    never matches: this only ever makes the guard deny more on a real hit.
    """
    memo = _EVALUATION.setdefault("real", {})
    if path in memo:
        return memo[path]
    result = None
    if isinstance(path, str) and is_absolute(path) and "\x00" not in path:
        root, pending = path_parts(path)
        resolved, hops, result = root, 0, root
        while pending and root:
            part = pending.pop(0)
            if part == ".":
                continue
            if part == "..":
                resolved = os.path.dirname(resolved)
                continue
            candidate = os.path.join(resolved, part)
            if under_proc(candidate):
                result = None
                break
            try:
                info = os.lstat(candidate)
                junction = os.name == "nt" and getattr(info, "st_reparse_tag", 0) == JUNCTION
                target = os.readlink(candidate) if stat.S_ISLNK(info.st_mode) else None
                if junction:  # to the drive path the system resolves it to, else the folder it is
                    target = os.path.realpath(candidate)  # a volume GUID target has no drive
                    target = target if re.match(r"[A-Za-z]:\\", target) else None
            except (OSError, ValueError):
                result = None
                break
            if target is None:
                resolved = candidate
                continue
            hops += 1
            if hops > LINK_HOPS:
                result = None
                break
            target_root, parts = path_parts(target)
            if target_root or target[:1] in ("/", os.sep):
                resolved = target_root or os.path.splitdrive(resolved)[0] + os.sep
            pending[:0] = parts
        else:
            result = resolved
    memo[path] = result
    return result


# How Windows can spell a link target: \\?\C:\x and \??\C:\x name C:\x.
WINDOWS_PATH_PREFIX = re.compile(r"^(?:\\\\\?\\|\\\?\?\\)")


def path_parts(path):
    """(root, components) of a path: root is "/" for an absolute POSIX path and
    None for a relative one. On Windows either slash separates, and the root is
    the drive's (C:\\) or the share's."""
    if os.name != "nt":
        return ("/" if path.startswith("/") else None), [part for part in path.split("/") if part]
    drive, rest = os.path.splitdrive(WINDOWS_PATH_PREFIX.sub("", path))
    return (drive + os.sep if drive else None), [part for part in re.split(r"[\\/]", rest) if part]


def link_keys(resolved):
    """Case-folded spellings a resolved path is compared by. On Windows also the
    one with 8.3 short names expanded: a link may name a file by either spelling."""
    keys = {resolved.casefold()}
    if os.name == "nt":
        keys.add(os.path.realpath(resolved).casefold())
    return keys


def looks_like_path(value):
    """Cheap filter before resolving: a word that could name a file on disk."""
    return (isinstance(value, str) and 0 < len(value) <= 4096
            and not value.startswith("-") and "\x00" not in value and "\n" not in value
            and "://" not in value and "$" not in value and "`" not in value
            and not any(meta in value for meta in GLOB_META)
            and not set(value) <= SHELL_OPERATOR_CHARS)


def linked_targets():
    """Case-folded resolved spellings of the protected files that exist."""
    key = "targets"
    if key not in _EVALUATION:
        found = set()
        for path in protected_paths():
            resolved = real_path(path)
            if resolved is not None:
                found.update(link_keys(resolved))
        _EVALUATION[key] = frozenset(found)
    return _EVALUATION[key]


def resolves_through_link(value, scopes):
    """True when an existing path lands through its symlinks on a protected file."""
    if not looks_like_path(value):
        return False
    targets = linked_targets()
    if not targets:
        return False
    for scope in scopes:
        expanded = expand_shell_tilde(value, scope)
        if expanded is None:
            continue
        if not is_absolute(expanded):
            base = real_path(scope) if is_absolute(scope) else None
            if base is None:
                continue
            expanded = os.path.join(base, expanded)
        resolved = real_path(expanded)
        if resolved is not None and link_keys(resolved) & targets:
            return True
    return False


def expand_braces(value):
    """Expand simple shell/ripgrep brace alternatives, with a hard size cap."""
    values = [value]
    for _ in range(8):
        changed = False
        expanded = []
        for item in values:
            match = BRACE_GROUP.search(item)
            if not match:
                expanded.append(item)
                continue
            changed = True
            for choice in match.group(1).split(","):
                expanded.append(item[:match.start()] + choice + item[match.end():])
        values = expanded
        if len(values) > 64:
            return None
        if not changed:
            return values
    return None


def protected_paths():
    """Every protected path as spelled, fixed for one evaluation."""
    cached = _EVALUATION.get("protected")
    if cached is None:
        cached = tuple(os.path.join(root, name)
                       for root in PROTECTED_ROOTS
                       for name in PROTECTED_BASENAMES)
        _EVALUATION["protected"] = cached
    return cached


def protected_real_paths():
    """(resolved spelling, its case-folded form) for every protected path, worked
    out once per evaluation: resolving all of them again for every glob word and
    every directory was most of a large command's cost."""
    cached = _EVALUATION.get("protected_real")
    if cached is None:
        cached = tuple((real, real.casefold())
                       for real in (os.path.realpath(path) for path in protected_paths()))
        _EVALUATION["protected_real"] = cached
    return cached


def scoped_candidates(scope, cwd, allow_parent=False):
    """Return protected path spellings reachable below a selector scope."""
    memo = _EVALUATION.setdefault("scoped", {})
    key = (scope, cwd, allow_parent)
    if key in memo:
        return memo[key]
    base = os.path.expanduser(scope or cwd or PROJECT_ROOT)
    if not is_absolute(base):
        base = os.path.join(cwd or PROJECT_ROOT, base)
    base = os.path.realpath(os.path.normpath(base))
    base_cmp = base.casefold()
    candidates = []
    for protected, protected_cmp in protected_real_paths():
        try:
            common = os.path.commonpath((base_cmp, protected_cmp))
            inside = common == base_cmp
        except ValueError:
            inside = False
        if inside or allow_parent:
            relative = os.path.relpath(protected_cmp, base_cmp).replace(os.sep, "/")
            candidates.append(relative)
            if inside:
                candidates.extend(("./" + relative, os.path.basename(protected)))
    memo[key] = candidates
    return candidates


def normalize_glob_dot_segments(pattern):
    """Collapse literal dot segments; wildcard parents are indeterminate."""
    absolute = pattern.startswith("/")
    components = []
    for component in pattern.split("/"):
        if component in {"", "."}:
            continue
        if component != "..":
            components.append(component)
            continue
        if components and components[-1] != "..":
            if any(meta in components[-1] for meta in GLOB_META):
                return None
            components.pop()
        elif not absolute:
            components.append(component)
    normalized = "/".join(components)
    if absolute:
        return os.path.realpath("/" + normalized).replace(os.sep, "/")
    return normalized or "."


def glob_hits(pattern, scope=None, cwd=None, shell=False, dotglob=False):
    """Resolve a path selector against the protected names without listing files.

    shell marks a word the shell may expand. Unless dotglob says the command
    turns dot globbing on, a glob made only of wildcards does not match a name
    that starts with a dot there (dotless_matcher). A literal directory part
    that runs through a symlink is resolved too (through_linked_prefix)."""
    spend()
    pattern = unquote(pattern).strip().strip("'\"").replace("\\", "/")
    if not pattern or pattern.startswith("!"):
        return False
    pattern = normalize_posix_glob(pattern)
    if pattern is None:
        return True
    expansions = expand_braces(pattern)
    if expansions is None:
        return True
    allow_parent = ".." in pattern.split("/")
    candidates = ([(path.replace(os.sep, "/")) for path in protected_paths()]
                  if is_absolute(pattern)
                  else scoped_candidates(scope, cwd, allow_parent))
    dotless = shell and not dotglob
    for expanded in expansions:
        normalized = normalize_glob_dot_segments(expanded)
        if normalized is None:
            return True
        lowered = normalized.lower()
        if path_token_hits(normalized):
            return True
        if selects(lowered, candidates, dotless):
            return True
        if through_linked_prefix(normalized, scope, cwd, dotless):
            return True
    return False


WILDCARD_ONLY = re.compile(r"(?:\*+|\?|\[[!^]?\]?[^\]]*\])+")
WILDCARD_PIECE = re.compile(r"\*+|\?|\[[!^]?\]?[^\]]*\]")


def dotless_matcher(pattern):
    """A regex for a glob made only of wildcards (`*`, `?*`, `*/*`, `[a-z]*`):
    it matches as fnmatch does, a `*` crossing `/` included, except that the
    wildcard that starts a component never matches a leading dot. bash and zsh
    expand such a word without the dot names unless dotglob (zsh GLOB_DOTS) is
    on, and a bracket expression never matches that dot either (so `ls *` and
    `du -sh *` are not read as `.env*` reads). None for any
    other glob, which keeps fnmatch's conservative match."""
    components = [component for component in pattern.split("/") if component]
    if not components or not all(WILDCARD_ONLY.fullmatch(part) for part in components):
        return None
    translated = []
    for component in components:
        pieces = ["(?!\\.)"]
        for piece in WILDCARD_PIECE.findall(component):
            if piece.startswith("*"):
                pieces.append(".*")
            elif piece == "?":
                pieces.append(".")
            else:
                body = piece[1:-1]
                negated = body[:1] in ("!", "^")
                body = body[1:] if negated else body
                if not body:
                    return None
                pieces.append("[%s%s]" % ("^" if negated else "", "".join(
                    char if char == "-" else re.escape(char) for char in body)))
        translated.append("".join(pieces))
    try:
        return re.compile(("/" if pattern.startswith("/") else "") + "/".join(translated),
                          re.DOTALL)
    except re.error:
        return None


def selects(lowered, candidates, dotless):
    """True when a lowered glob matches a candidate spelling; with dotless, a glob
    made only of wildcards is matched the way a shell expands it (dotless_matcher)."""
    matcher = dotless_matcher(lowered) if dotless else None
    if matcher is not None:
        return any(matcher.fullmatch(candidate.lower()) for candidate in candidates)
    return any(fnmatch.fnmatchcase(candidate.lower(), lowered) for candidate in candidates)


def through_linked_prefix(normalized, scope, cwd, dotless):
    """True when a glob's literal directory part lands, through its symlinks, on a
    directory where the rest of the glob selects a protected path.

    Resolving only whole path words, and never a glob word, would allow a glob
    through a linked directory."""
    components = normalized.split("/")
    literal = []
    for component in components:
        if any(meta in component for meta in GLOB_META):
            break
        literal.append(component)
    if not literal or len(literal) == len(components):
        return False
    rest = "/".join(components[len(literal):])
    if normalized.startswith("/"):
        start = "/".join(literal) or "/"
    else:
        base = os.path.expanduser(scope or cwd or PROJECT_ROOT)
        if not is_absolute(base):
            base = os.path.join(cwd or PROJECT_ROOT, base)
        start = os.path.join(base, *literal)
    if start.startswith("~"):
        start = os.path.expanduser(start)
    if not is_absolute(start):
        return False
    start = os.path.normpath(start)
    landed = real_path(start)
    if landed is None or landed == start:
        return False
    return selects(rest.lower(), scoped_candidates(landed, landed), dotless)


def normalize_posix_glob(pattern):
    """Translate standard named glob classes; unknown classes fail closed."""
    def replace(match):
        values = POSIX_GLOB_RANGES.get(match.group(1).lower())
        return "[" + values + "]" if values is not None else match.group(0)

    normalized = POSIX_GLOB_CLASS.sub(replace, pattern)
    return None if POSIX_GLOB_CLASS.search(normalized) else normalized


def shell_glob_forms(token):
    """Yield whole shell arguments and common option-attached selector values."""
    forms = [token]
    if "=" in token:
        forms.append(token.split("=", 1)[1])
    if token.startswith("-g") and len(token) > 2:
        forms.append(token[2:])
    return forms


def shell_assignments(command):
    """Collect literal assignments visible in the same shell envelope.

    HOME also carries the real home directory, so `$HOME/...` resolves to the
    secrets file under the home as well as to the empty-prefix spelling. A value that
    refers to its own variable is resolved against the variable's other values
    (resolve_self_references). Returns None past the variant cap.
    """
    values = {}
    home = os.path.expanduser("~")
    if is_absolute(home):
        values["HOME"] = [home]
    for match in SHELL_ASSIGNMENT.finditer(command):
        value = next((group for group in match.groups()[1:]
                      if group is not None), "")
        bucket = values.setdefault(match.group(1), [])
        if value not in bucket:
            bucket.append(value)
    for name in list(values):
        values[name] = resolve_self_references(name, values[name])
        if values[name] is None:
            return None
    return values


def resolve_self_references(name, values):
    """Give each self-referencing value (X=$X:/x, X=${X}y, X=${X:-y}) the values X can hold before it.

    The shell reads the previous value there, so it is not a loop, but substituted as
    written it grew on every pass until the guard failed closed (PATH=$PATH:/x cmd).
    Assignment order is not tracked: every value X is given without a self-reference,
    plus the unknown empty value, counts as a possible previous one, and a chain of
    self-references is followed for as many links as it has. So a key-file name built
    up across assignments is still found. Returns None past the 64-value cap.

    An operator form reads that previous value through its operator (read_prior), so
    X=${X:-/tmp} is /tmp or what X held, instead of re-inserting itself on every
    pass and failing closed as "too complex". An operator word that names X again
    (X=${X:-$X}) is not followed: that raises FailClosed as an unresolvable expansion,
    never as a key-file match.
    """
    escaped = re.escape(name)
    plain = re.compile(r"\$(?:\{%s\}|%s(?![A-Za-z0-9_]))" % (escaped, escaped))
    operator = re.compile(r"\$\{%s(:?[-+=?])([^{}]*)\}" % escaped)
    chained = [value for value in values if plain.search(value) or operator.search(value)]
    if not chained:
        return values
    for value in chained:
        for found in operator.finditer(value):
            if plain.search(found.group(2)):
                raise FailClosed("unresolvable expansion: %s is assigned from %s, whose "
                                 "word names %s again" % (name, found.group(0), name))
    fixed = [value for value in values if value not in chained]
    known = unique(fixed + [""])
    for _ in chained:
        grown = list(known)
        for value in chained:
            for prior in known:
                reads = read_prior(value, plain, operator, prior)
                if reads is None:
                    return None
                grown.extend(reads)
        grown = unique(grown)
        if len(grown) > 64:
            return None
        if grown == known:
            break
        known = grown
    return [value for value in known if value or "" in fixed]


def operator_reads(operator, word, prior):
    """What ${X<operator>word} reads when X held prior; "" stands for unset or empty.

    :- and := give prior, or word when it is empty; - and = give prior, or word or ""
    (unset and set-but-empty both read as ""); :+ gives word, or "" when it is empty;
    + gives word, or word or "" when it is empty; :? and ? give prior.
    """
    if operator in (":-", ":="):
        return [prior] if prior else [word]
    if operator in ("-", "="):
        return [prior] if prior else ["", word]
    if operator == ":+":
        return [word] if prior else [""]
    if operator == "+":
        return [word] if prior else ["", word]
    return [prior]


def read_prior(value, plain, operator, prior):
    """Every text value can take when its variable held prior before the assignment."""
    texts = [value]
    for _ in range(16):
        expanded, changed = [], False
        for text in texts:
            found = operator.search(text)
            if found is None:
                expanded.append(text)
                continue
            changed = True
            for choice in operator_reads(found.group(1), found.group(2), prior):
                expanded.append(text[:found.start()] + choice + text[found.end():])
        texts = unique(expanded)
        if len(texts) > 64:
            return None
        if not changed:
            return unique(plain.sub(lambda _found: prior, text) for text in texts)
    return None


def unique(values):
    return list(dict.fromkeys(values))


def braced_replacements(inner, assignments):
    alternative = PARAMETER_ALTERNATIVE.match(inner)
    if not alternative:
        return unique(assignments.get(inner, []) + [""])
    name, operator, fallback = alternative.groups()
    assigned = assignments.get(name, [])
    present = [value for value in assigned
               if not operator.startswith(":") or value != ""]
    if operator.endswith("+"):
        return unique(([fallback] if present else []) + [""])
    return unique(present + [fallback])


def expand_variable_matches(values, pattern, replacements, key=None):
    """Expand one variable reference per pass with a strict variant cap.

    Every occurrence with the same key (by default the reference as written)
    takes the same value within a variant, so the variant count grows with the
    distinct references in a command, not with how often one is used. If each
    occurrence branched on its own, seven uses of one variable would make 2**7
    variants, and a harmless command would fail closed.
    """
    key = key or (lambda found: found.group(0))
    current = values
    for _ in range(16):
        spend()
        changed = False
        expanded = []
        for value in current:
            match = pattern.search(value)
            if not match:
                expanded.append(value)
                continue
            changed = True
            reference = key(match)
            for replacement in replacements(match):
                expanded.append(pattern.sub(
                    lambda found: (replacement if key(found) == reference
                                   else found.group(0)), value))
        current = unique(expanded)
        if len(current) > 64:
            return None
        if not changed:
            return current
    return None


def plain_variable_name(match):
    return match.group(1) or match.group(2)


def normalize_shell_variables(command):
    """Expand bounded assignment and parameter alternatives conservatively.

    Operator forms go first, each as written. Then $X and ${X} are one name and
    take one value per variant, so a command pays for each variable once.
    """
    assignments = shell_assignments(command)
    if assignments is None:
        return None
    variants = expand_variable_matches(
        [command], BRACED_OPERATOR_VARIABLE,
        lambda match: braced_replacements(match.group(1), assignments))
    if variants is None:
        return None
    return expand_variable_matches(
        variants, PLAIN_SHELL_VARIABLE,
        lambda match: unique(assignments.get(plain_variable_name(match), []) + [""]),
        key=plain_variable_name)


# A heredoc operator: optional fd digits, `<<`, optional `-`, optional space,
# then the delimiter word. A quoted or backslash-escaped delimiter ('EOF',
# "EOF", \EOF) makes the body LITERAL: the shell performs no expansion on it, so
# it can never run a command substitution and is safe to drop before tokenizing.
# A bare delimiter (EOF) leaves the body EXPANDED, so `$(...)` inside it executes
# and the body must stay in the scanned string. `<<<` (here-string) is excluded.
HEREDOC_OP = re.compile(
    r"<<(-?)[ \t]*"
    r"(?![<])"
    r"(?:'([A-Za-z_][\w-]*)'"
    r"|\"([A-Za-z_][\w-]*)\""
    r"|\\([A-Za-z_][\w-]*)"
    r"|([A-Za-z_][\w-]*))")


def strip_quoted_heredoc_bodies(command):
    """Drop literal (quoted-delimiter) heredoc bodies before tokenizing.

    Only quoted/escaped-delimiter bodies are removed: they are literal stdin the
    shell never expands, so an unbalanced quote in one (a commit message like
    "row's") must not break the lexer, and literal text naming a protected path
    is data, not access. Bare-delimiter bodies undergo expansion and are kept so
    an embedded command substitution is still scanned. Any shape this cannot
    confidently parse (an unterminated heredoc) is left untouched, which is safe:
    the original string is scanned exactly as before.
    """
    if "<<" not in command:
        return command
    lines = command.split("\n")
    out = []
    index = 0
    total = len(lines)
    while index < total:
        spend()
        line = lines[index]
        out.append(line)
        index += 1
        heredocs = []
        matches = list(HEREDOC_OP.finditer(line))
        if not matches:
            continue
        syntax = SHELL_SOURCE_WORD.sub(lambda found: re.sub(r"[^\n]", " ", found.group(0)),
                                       "\n".join(out + lines[index:])).split("\n")[len(out) - 1]
        for match in matches:
            if syntax[match.start()] != "<":
                continue
            dash = bool(match.group(1))
            quoted_delim = match.group(2) or match.group(3) or match.group(4)
            if quoted_delim is not None:
                heredocs.append((True, quoted_delim, dash))
            else:
                heredocs.append((False, match.group(5), dash))
        for quoted, delim, dash in heredocs:
            body = []
            terminated = False
            while index < total:
                body_line = lines[index]
                sentinel = body_line.lstrip("\t") if dash else body_line
                if sentinel == delim:
                    index += 1
                    terminated = True
                    break
                body.append(body_line)
                index += 1
            if not terminated:
                return command
            if not quoted:
                out.extend(body)
                out.append(delim)
    return "\n".join(out)


def expand_shell_tilde(value, current):
    """Resolve literal home/current-directory tildes without shell execution."""
    if value == "~+" or value.startswith("~+/"):
        return current + value[2:]
    if value == "~-" or value.startswith("~-/"):
        return None
    if (value == "~" or value.startswith("~/")
            or re.match(r"^~[^/]+(?:/|$)", value)):
        expanded = os.path.expanduser(value)
        return None if expanded == value else expanded
    return value


def shell_scopes(tokens, cwd=None):
    """Track literal cd targets conservatively across one shell envelope.

    Relative words resolve against the envelope's cwd and against the project
    root, and against every literal cd target seen, whatever its position. A
    directory named twice (`cd pkg && ... && cd ..` in a loop) is one scope."""
    cwd = cwd or PROJECT_ROOT
    if not is_absolute(cwd):
        cwd = os.path.join(PROJECT_ROOT, cwd)
    current = settle(cwd)
    scopes = unique([current, PROJECT_ROOT])
    for index, token in enumerate(tokens[:-1]):
        if token not in {"cd", "pushd"}:
            continue
        target_index = index + 1
        while target_index < len(tokens):
            candidate = tokens[target_index]
            if candidate == "--":
                target_index += 1
                break
            if candidate.startswith("-"):
                target_index += 1
                continue
            break
        if target_index >= len(tokens):
            continue
        target = tokens[target_index]
        if target == "-" or target in {";", "&&", "||", "|", "&"}:
            continue
        target = expand_shell_tilde(target, current)
        if target is None:
            return None
        current = settle(
            target if is_absolute(target) else os.path.join(current, target))
        scopes.append(current)
    return unique(scopes)


def settle(path):
    """A directory's resolved spelling (real_path), or its normalized one when it
    does not exist or sits in /proc."""
    return real_path(path) or os.path.normpath(path)


# Turns dot globbing on, so a bare `*` may expand to `.env*`: bash's dotglob
# and GLOBIGNORE, zsh's GLOB_DOTS (checked with underscores taken out, since zsh
# ignores them and case in option names), and a zsh glob qualifier (`*(D)`).
DOT_GLOBBING = re.compile(r"dotglob|globdots|globignore|[*?\]]\(", re.IGNORECASE)


def dot_globbing(command):
    return bool(DOT_GLOBBING.search(command.replace("_", "")))


def shell_command_hits(command, cwd=None):
    """Scan direct paths and globs after bounded expansion normalization.

    Every word that exists on disk is checked again where its symlinks land.

    Each variable variant is split into words again, but a word is checked only
    once for each set of directories, however many variants repeat
    it (checking every repeat took 12 to 13 s for a 22 KB provisioning heredoc
    with 200 cd targets)."""
    spend()
    argv = isinstance(command, (list, tuple))
    sink_texts = [] if argv else code_sink_texts(command, cwd, budget=spend)[0]
    if os.name == "nt" and not argv and git_bash_drives(command) != command:
        # Script files written or run through a Git Bash drive, read as that drive too.
        sink_texts += code_sink_texts(git_bash_drives(command), cwd, budget=spend)[0]
    command = command if argv else strip_quoted_heredoc_bodies(command)
    quote_normalized = "" if argv else normalize_shell_quotes(command)
    if quote_normalized is None:
        raise FailClosed("malformed shell quoting")
    dotted = dot_globbing(quote_normalized)
    normalized_variants = [command] if argv else normalize_shell_variables(quote_normalized)
    if normalized_variants is None:
        raise FailClosed("command too complex to analyze")
    normalized_variants.extend(sink_texts)
    checked, scope_ids = set(), {}
    for normalized in normalized_variants:
        spend()
        try:
            tokens = [ShellWord(word, "") for word in normalized] if argv else shell_tokens(normalized)
            commands, _here, shapes = shell_commands(tokens)
        except ValueError:
            raise FailClosed("command could not be parsed (unbalanced quoting)")
        scopes = shell_scopes(tokens, cwd)
        if scopes is None:
            raise FailClosed("could not resolve a directory change")
        scope_id = scope_ids.setdefault(tuple(scopes), len(scope_ids))
        # Also as this variant spells it, and with quotes off (`shopt -s dot''glob`).
        dotglob = dotted or dot_globbing(" ".join(tokens))
        paths = []
        pending = [(words, shape, commands) for words, shape in zip(commands, shapes)]
        for words, shape, context in pending:
            spend()
            paths.extend(shape.outs)
            paths.extend(path for kind, path in shape.ins if kind == "file")
            roles = argument_roles(words)
            for at, (kind, ids) in shape.subs.items():
                if (roles[at][0] != "data" or kind == "redirect") and kind in (
                        "$(", "`", "redirect"):
                    paths.extend(word for ident in ids for word in context[ident]
                                 if context[ident] and os.path.basename(context[ident][0])
                                 in ("echo", "printf"))
            for token, (role, value) in zip(words, roles):
                if role == "data":
                    pending.extend(command_substitutions(token))
                else:
                    paths.append(value)
        for token in paths:
            key = (token, scope_id, dotglob)
            if key not in checked:
                checked.add(key)
                if shell_token_hits(token, scopes, dotglob):
                    return True
    return False


def shell_token_hits(token, scopes, dotglob):
    """True when one shell word names, selects or resolves to a protected path
    from any of the scopes."""
    spend()
    expansions = expand_braces(token)
    if expansions is None:
        raise FailClosed("command too complex to analyze")
    for expanded in expansions:
        if path_token_hits(expanded):
            return True
        for form in shell_glob_forms(expanded):
            if resolves_through_link(form, scopes):
                return True
            if any(meta in form for meta in GLOB_META):
                for scope in scopes:
                    tilde_form = expand_shell_tilde(form, scope)
                    if tilde_form is None or glob_hits(
                            tilde_form, scope, scope, shell=True, dotglob=dotglob):
                        return True
    return False


def patch_hits(command, cwd=None):
    """Scan target headers only, failing closed on unknown patch grammar."""
    targets = [target.strip() for target in PATCH_HEADER.findall(command)]
    headerish = PATCH_HEADERISH.findall(command)
    unknown = any(verb.strip().lower() not in PATCH_VERBS for verb, _ in headerish)
    if unknown or not targets:
        return path_token_hits(command) or shell_command_hits(command, cwd)
    scopes = [cwd or PROJECT_ROOT]
    return any(path_token_hits(target) or resolves_through_link(target, scopes)
               for target in targets)


def field_is_glob(tool_name, key):
    return (key in GLOB_FIELDS
            or key.endswith("_glob")
            or key.endswith("_globs")
            or ("glob" in tool_name and key == "pattern"))


def field_is_path(key):
    return (key in {"path", "file_path", "notebook_path", "target_file"}
            or key.endswith("_path"))


def scan(node, tool_name, scope, cwd, key=None, depth=0):
    """Scan target-shaped leaves and map keys, never known content fields.

    Every target leaf that exists on disk is checked again where its symlinks land."""
    if depth > 32:
        raise FailClosed("tool input nests deeper than 32 levels")
    selector_field = (key == "command" or field_is_glob(tool_name, key or "")
                      or field_is_path(key or ""))
    if selector_field and not isinstance(node, (str, list, tuple)):
        raise FailClosed("selector %s is not a string or list of strings" % key)
    scopes = [cwd or PROJECT_ROOT]
    if isinstance(node, dict):
        for child_key, child in node.items():
            child_key_text = str(child_key)
            if (path_token_hits(child_key_text)
                    or resolves_through_link(child_key_text, scopes)):
                return True
            if scan(child, tool_name, scope, cwd,
                    child_key_text.lower(), depth + 1):
                return True
        return False
    if isinstance(node, (list, tuple)):
        if key == "command":
            if not all(isinstance(item, str) for item in node):
                raise FailClosed("command argv contains a non-string member")
            return shell_command_hits(node, cwd)
        return any(scan(child, tool_name, scope, cwd, key, depth + 1)
                   for child in node)
    if not isinstance(node, str):
        return False
    if key in CONTENT_FIELDS.get(tool_name, set()):
        return False
    if key == "command":
        if tool_name == "apply_patch":
            return patch_hits(node, cwd)
        return shell_command_hits(node, cwd)
    if field_is_glob(tool_name, key or ""):
        return glob_hits(node, scope, cwd)
    if resolves_through_link(node, scopes):
        return True
    return path_token_hits(node)


def check_env_command(command, project_root=None, cwd=None):
    """Return GuardDeny if a shell command string is denied, else None.

    Relative words resolve against cwd (default: the project root)."""
    _EVALUATION.clear()
    if project_root is not None:
        bind_project_root(project_root)
    if PROTECTED_ROOTS_ERROR:
        return make_deny("malformed Git metadata, failing closed")
    start_budget()
    try:
        if shell_command_hits(command, cwd):
            return make_deny()
    except (FailClosed, TooLarge) as failure:
        return make_deny(str(failure) + ", failing closed")
    except Exception:
        return make_deny("internal error, failing closed")
    finally:
        _EVALUATION.pop("deadline", None)
    return None


def check_env_tool(tool_name, tool_input, project_root=None, cwd=None):
    """Return GuardDeny if a tool name+input envelope is denied, else None."""
    _EVALUATION.clear()
    if project_root is not None:
        bind_project_root(project_root)
    if PROTECTED_ROOTS_ERROR:
        return make_deny("malformed Git metadata, failing closed")
    if not isinstance(tool_name, str) or not isinstance(tool_input, dict):
        return make_deny("malformed hook input, failing closed")
    start_budget()
    if cwd is None:
        cwd = PROJECT_ROOT
    scope = tool_input.get("path") if isinstance(tool_input.get("path"), str) else cwd
    tool = tool_name.strip().lower()
    try:
        if scan(tool_input, tool, scope, cwd):
            return make_deny()
    except (FailClosed, TooLarge) as failure:
        return make_deny(str(failure) + ", failing closed")
    except Exception:
        return make_deny("internal error, failing closed")
    finally:
        _EVALUATION.pop("deadline", None)
    return None


def evaluate_env_envelope(data, project_root=None):
    """Evaluate a PreToolUse envelope; return GuardDeny or None."""
    if project_root is not None:
        bind_project_root(project_root)
    if PROTECTED_ROOTS_ERROR:
        return make_deny("malformed Git metadata, failing closed")
    if not isinstance(data, dict):
        return make_deny("malformed hook input, failing closed")
    tool_name, tool_input = envelope_tool(data)
    cwd = data.get("cwd") if isinstance(data.get("cwd"), str) else PROJECT_ROOT
    return check_env_tool(tool_name, tool_input if tool_input is not None else None,
                          cwd=cwd)
