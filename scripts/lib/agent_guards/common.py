"""Shared envelope helpers and deny payload shape for agent guards."""
import re
import shlex


SHELL_SOURCE_WORD = re.compile(
    r"""#[^\n]*|(?:\$'(?:[^'\\]|\\.)*'|'[^']*'|\$?"(?:[^"\\]|\\.)*"|\\.|[^ \t\n;&|()<>'"\\])+""",
    re.DOTALL)
_QUOTE_PART = re.compile(
    r"""\$'((?:[^'\\]|\\.)*)'|\$("(?:[^"\\]|\\.)*")|'[^']*'|"(?:[^"\\]|\\.)*"|\\.""", re.DOTALL)
_ANSI_ESCAPE = re.compile(r"\\(x[\da-fA-F]{1,2}|u[\da-fA-F]{1,4}|U[\da-fA-F]{1,8}|[0-7]{1,3}|c.|.)", re.DOTALL)


def _ansi_escape(found):
    value = found.group(1)
    if value[0] in "xuU" and len(value) > 1:
        return chr(int(value[1:], 16))
    if value[0] in "01234567":
        return chr(int(value, 8) & 255)
    if value[0] == "c" and len(value) > 1:
        return chr(127 if value[1] == "?" else ord(value[1].upper()) & 31)
    return {"a": "\a", "b": "\b", "e": "\x1b", "E": "\x1b", "f": "\f", "n": "\n",
            "r": "\r", "t": "\t", "v": "\v", "\\": "\\", "'": "'", '"': '"', "?": "?"}.get(value, "\\" + value)


def normalize_shell_quotes(command):
    """Decode Bash dollar quotes and remove word-start comments with quotes inert."""
    def word(found):
        value = found.group(0)
        if value.startswith("#"):
            return ""

        def fragment(match):
            ansi, locale = match.groups()
            if ansi is not None:
                return shlex.quote(_ANSI_ESCAPE.sub(_ansi_escape, ansi).split("\0", 1)[0])
            literal = locale if locale is not None else match.group(0)
            return literal if literal.startswith("'") else literal.replace("\\\n", "")

        return _QUOTE_PART.sub(fragment, value)

    try:
        return SHELL_SOURCE_WORD.sub(word, command)
    except (ValueError, OverflowError):
        return None


class GuardDeny(object):
    """A deny decision with the exact reason string surfaces should print."""

    def __init__(self, reason, rule=None):
        self.reason = reason
        self.rule = rule

    def __bool__(self):
        return True


def envelope_tool(data):
    """Read Claude/Codex snake_case or Grok camelCase tool fields.

    A missing name becomes "" so command-only fixture envelopes still scan.
    A missing or non-dict input comes back as None so the parsers (env and
    git) fail closed on it.
    """
    name = data.get("tool_name")
    if not isinstance(name, str) or not name.strip():
        alt = data.get("toolName")
        name = alt if isinstance(alt, str) else ""
    inp = data.get("tool_input")
    if not isinstance(inp, dict):
        alt = data.get("toolInput")
        if isinstance(alt, dict):
            inp = alt
        else:
            inp = None
    return name, inp


def pretooluse_deny_payload(reason):
    """JSON-serializable PreToolUse deny object accepted by Claude/Codex/Grok."""
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }
    }


# Shell word splitting. shlex.shlex(text, posix=True, punctuation_chars=P)
# with whitespace_split on and no comment characters steps through the text one
# Python call per character; on a large command read once per variable variant
# that is most of a hook's time. shell_words gives the same tokens a word at a
# time, and scripts/test-git-guard holds it to shlex on every fixture and on
# generated text.
SHELL_BLANKS = " \t\r\n"
_WORD_PATTERNS = {}
_DOUBLE_QUOTED_ESCAPE = re.compile(r"\\(.)", re.DOTALL)


def _word_patterns(punctuation):
    patterns = _WORD_PATTERNS.get(punctuation)
    if patterns is None:
        chars = re.escape(punctuation)
        part = re.compile(
            r"([^ \t\r\n%s'\"\\]+)|'([^']*)'|\"((?:[^\"\\]|\\.)*)\"|\\(.)" % chars,
            re.DOTALL)
        patterns = (part, re.compile("[%s]+" % chars), frozenset(SHELL_BLANKS + punctuation))
        _WORD_PATTERNS[punctuation] = patterns
    return patterns


def _unescape_double_quoted(found):
    """Inside double quotes a backslash escapes only another backslash or a
    double quote; before any other character it stays, as shlex keeps it."""
    char = found.group(1)
    return char if char in "\\\"" else "\\" + char


class ShellWord(str):
    """A shell word retaining the fragments where substitutions can execute."""

    def __new__(cls, value, expanding, syntax=False):
        word = str.__new__(cls, value)
        word.expanding = expanding
        word.syntax = syntax
        return word


def shell_words(text, punctuation, expansions=False):
    """The tokens shlex.shlex(text, posix=True, punctuation_chars=punctuation)
    yields with whitespace_split=True and commenters="": words with their
    quotes and escapes taken off, and runs of punctuation characters. A quoted
    empty word is kept as "". Raises ValueError on an unclosed quote or a
    trailing escape, as shlex does."""
    part, punct_run, stops = _word_patterns(punctuation)
    tokens = []
    position, end = 0, len(text)
    while position < end:
        char = text[position]
        if char in SHELL_BLANKS:
            position += 1
            continue
        if char in punctuation:
            found = punct_run.match(text, position)
            tokens.append(found.group(0))
            position = found.end()
            continue
        pieces, expanding, start = [], [], position
        while position < end and text[position] not in stops:
            found = part.match(text, position)
            if found is None:
                raise ValueError("No closing quotation or escaped character")
            plain, single, double, escaped = found.groups()
            if plain is not None:
                pieces.append(plain)
                if expansions:
                    expanding.append(plain)
            elif single is not None:
                pieces.append(single)
            elif double is not None:
                pieces.append(_DOUBLE_QUOTED_ESCAPE.sub(_unescape_double_quoted, double))
                if expansions:
                    expanding.append(_DOUBLE_QUOTED_ESCAPE.sub(
                        lambda found: " " if found.group(1) in "\\$`" else found.group(0), double))
            else:
                pieces.append(escaped)
            position = found.end()
        value = "".join(pieces)
        tokens.append(ShellWord(value, "".join(expanding), text[start:position] in
                                ("{", "}", "`")) if expansions else value)
    return tokens


# Folders resolved on disk for file keys (git.same_file), emptied as each check starts:
# a path can change between calls.
RESOLVED = {}


_NON_EXECUTING_CONSUMERS = frozenset((
    "echo", "printf", "cat", "head", "tail", "grep", "egrep", "fgrep", "rg", "wc",
    "sort", "uniq", "cut", "tr", "tee", "less", "more", "column", "nl", "fold", "fmt",
    "paste", "rev", "tac", "jq", "base64", "xxd", "od", "hexdump", "strings", "diff",
    "cmp", "comm", "md5", "shasum", "pbcopy", "git"))


def code_sink_texts(text, cwd=None, depth=0, budget=None, written=None, as_argument=False):
    """Rescan only literals connected to an interpreter or argv-building sink.

    Reuse the shell graph and argument roles. Unknown filters retain upstream
    literals conservatively; no candidate is ever executed or read from disk.
    """
    from . import git as g
    budget = budget or g.spend
    if depth > g.MAX_DEPTH:
        raise g.TooLarge(g.TOO_LARGE)
    bodies = {}
    text, _body = g.lift_heredocs(text, bodies)
    commands, _here, shapes = g.shell_commands(g.shell_tokens(text))
    candidates, outputs, variables = [], {}, {}
    written = {} if written is None else written

    def from_file(value):  # what an earlier command wrote to the file value names
        return written.get(g.file_key(value, cwd, resolve=bool(written)), ())

    def stdout(ids):
        consumed = {i for j in ids for _kind, inner in shapes[j].subs.values() for i in inner}
        consumed.update(i for j in ids if shapes[j].up for i in shapes[j].up.ids)
        return [outputs[i] for i in ids if i not in consumed and outputs.get(i)]

    for ident, (original, shape) in enumerate(zip(commands, shapes)):
        budget()
        words = list(original)
        for at, word in enumerate(original):
            budget()
            if at in shape.subs:
                words[at] = " ".join(stdout(shape.subs[at][1]))
            expanding = getattr(word, "expanding", "")
            if at in shape.subs and word.count("$(") > 1:
                expanding = word.rsplit("$(", 1)[0] + shlex.quote(words[at]) + " ".join(original[at + 1:])
                words[at] = expanding
            if "$(" in expanding or "`" in expanding:
                nested, produced = code_sink_texts(expanding, cwd, depth + 1, budget, written,
                                                   as_argument=True)
                candidates.extend(nested)
                words[at] = re.sub(r"\$\(.*\)|`.*`", lambda _m: " ".join(produced),
                                   words[at], flags=re.DOTALL)
            for name in re.findall(r"\$\{?([A-Za-z_][A-Za-z0-9_]*)\}?", expanding):
                words[at] = re.sub(r"\$\{?" + name + r"\}?", lambda _m: variables.get(name, "$" + name),
                                   words[at])
            # Bound reconstructed words before another doubling or recursive parse.
            if words[at] != word and len(words[at]) > 32768:
                raise g.TooLarge(g.TOO_LARGE)
        roles = g.argument_roles(words)
        at = next((i for i, (role, _v) in enumerate(roles) if role == "command"), None)
        for word in words[:at] if at is not None else words:
            if g.ASSIGNMENT.match(word):
                name, value = word.split("=", 1)
                variables[name] = value
        if at is None:
            continue
        command, args = g.posixpath.basename(words[at]), words[at + 1:]
        data = [value for role, value in roles if role == "data"]
        incoming = [outputs.get(i, "") for i in shape.up.ids] if shape.up else []
        for kind, value in shape.ins:
            incoming.extend((bodies.get(value) or next(parts for parts in bodies.values() if parts)).pop(0)
                            if kind == "heredoc" else [value] if kind == "here" else
                            from_file(value) if kind == "file" else ())
        for value in args:
            incoming.extend(from_file(value))
        output = "\n".join(incoming)
        if command in ("echo", "printf"):
            data = data[1:] if data and data[0] in ("--", "-n", "-e", "-ne") else data
            if command == "printf" and data:
                fmt, values = data[0], iter(data[1:])
                slots = sum(spec != "%%" for spec in re.findall(r"%[sb%]", fmt))
                repeats = max(1, (len(data) - 2) // slots + 1) if slots else 1
                output = re.sub(r"%[sb%]", lambda m: "%" if m[0] == "%%" else next(values, ""),
                                fmt * repeats)
                output = _ANSI_ESCAPE.sub(_ansi_escape, output)
                if "%" in output:
                    output += " " + " ".join(data[1:])
            else:
                output = " ".join(data)
        elif command == "git":
            output = ""
            sub = g.subcommand_at(words, at + 1)
            if sub is not None:
                spec = ("O", "", ("format", "pretty", "open-files-in-pager"))
                for option, value in g.parse(words[sub + 1:], spec).data.values():
                    if option == "O" or "open-files-in-pager".startswith(option):
                        candidates.append(value)
                    elif words[sub] in ("log", "show", "branch", "for-each-ref"):
                        output += value + "\n"
                if any(i > at and words[i] != original[i] and roles[i][0] != "data"
                       for i in range(len(words))):
                    candidates.append(" ".join(words[at:]))
        if as_argument and at in shape.subs and not incoming:
            output = words[at]
        outputs[ident] = "" if shape.outs else output
        shells = ("sh", "bash", "dash", "zsh", "ksh", "eval", "source", ".")
        sink_at = next((i for i in range(at, len(words)) if roles[i][0] in ("command", "unknown")
                        and g.posixpath.basename(words[i]) in shells + ("xargs",)), at)
        command, args = g.posixpath.basename(words[sink_at]), words[sink_at + 1:]
        shell, xargs = command in shells, command == "xargs"
        supplied = [words[i] for i in shape.subs if shape.subs[i][0] != ">("]
        if shell or xargs:
            code_at = next((i for i, a in enumerate(args) if a.startswith("-")
                            and not a.startswith("--") and "c" in a), None)
            stdin_code = shell and command not in ("eval", "source", ".") and code_at is None and (
                "-s" in args or not any(a and not a.startswith("-") for a in args))
            files = [value for arg in args for value in from_file(arg)]
            if shell:
                candidates.extend((incoming if stdin_code else []) + supplied + files)
                if command == "eval":
                    candidates.append(" ".join(args))
                elif code_at is not None and code_at + 1 < len(args):
                    candidates.append("printf %s " + shlex.quote("\n".join(incoming))
                                      + " | { " + args[code_at + 1] + "; }")
            else:
                replacement, index = None, 0
                while index < len(args) and args[index].startswith("-"):
                    option = args[index]
                    if option == "-I" and index + 1 < len(args):
                        replacement = args[index + 1]
                    elif option.startswith("-I"):
                        replacement = option[2:]
                    index += 2 if option in ("-I", "-n", "-L", "-P", "-s", "-E", "-a") else 1
                target = args[index:] or ["echo"]
                for value in incoming:
                    argv = ([w.replace(replacement, value.strip()) for w in target]
                            if replacement else target + [value])
                    candidates.append(" ".join(shlex.quote(w) for w in argv))
        elif command not in _NON_EXECUTING_CONSUMERS and not (
                as_argument and at in shape.subs and not incoming):
            for arg in args:
                for value in (arg[2:] if arg.startswith("-") else "", arg.partition("=")[2]):
                    if value:
                        incoming.extend(from_file(value))
            # Input to an unknown consumer may be code, including expanded argv.
            candidates.extend(incoming + supplied + [
                word for i, word in enumerate(words) if i > sink_at and word != original[i]])
        if g.posixpath.basename(words[at]) == "tee":
            shape.outs.extend(a for a in words[at + 1:] if not a.startswith("-"))
        for target in shape.outs:
            written.setdefault(g.file_key(target, cwd), []).append(output)
    for value in list(candidates):
        nested, _produced = code_sink_texts(value, cwd, depth + 1, budget, written)
        candidates.extend(nested)
    return candidates, stdout(range(len(shapes)))
