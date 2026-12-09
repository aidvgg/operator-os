"""Destructive-git / sweep-staging command parser, the new half of the union
(union.py): it runs only when the old checks (legacy_git.py) allow, and only
adds denials.

Denied classes:
  worktree destruction, history/remote force, --no-verify, a core.hooksPath
  override or rewrite, config that loads another config file, makes a plain
  push force or mirror, or sets clean.requireForce to anything git does not
  read as true, config git reads from a file or variable the call does not
  show, dropped stashes, and sweep staging. Boolean config values are read by
  git's own rules, `git config` arguments the way git's option parser reads
  them, and pathspec magic the way git's pathspec parser reads it. Also the
  working diff applied in reverse, a sweep pathspec in rm (--cached included),
  and a fetch or pull that force-moves or prunes a local branch, in every
  spelling.

A reversed apply is judged by where its patch comes from. The
text's pipes, groups, substitutions and redirections are followed, so a patch
that git diff, diff-files or diff-index made in the same command (through a
pipe, a process substitution, a here-string or here-document, or a file the
command wrote with a redirection, tee or --output) is the working diff, and
applying it in reverse to the working tree reverts every uncommitted change
it holds. Documented limit: where the input cannot be established that way
(a file an earlier tool call wrote, a path held in a variable, a copied or
renamed file, xargs, an alias, or an applier that is not git, such as
patch -R), the apply stays allowed.

The command is read the way a shell reads it.
Quotes and backslashes come off words, so `'-n'` is `-n`; a shell operator
inside quotes does not end a command; a substitution, a here-document, a
here-string, and a quoted word that itself reads as a git command are read as
commands too. Each git invocation's arguments are parsed with its subcommand's
options: a short-flag cluster stops at an option that takes a value, and a long
option matches by any prefix, because git accepts a unique one. A prefix too
short to be unique is ambiguous, git refuses it, and denying it costs nothing.
Text that does not parse as shell (an unbalanced quote) is read bluntly as
words instead, never waved through.

The hosts stop a guard hook at 10 seconds (`timeout` in .claude/settings.json,
.codex/hooks.json, .grok/hooks/guards.json), and a hook stopped there
has denied nothing, so a check that runs past TIME_BUDGET_SECONDS stops and
denies, saying the command is too large to check in time.
scripts/test-git-guard reads those timeouts and fails unless the budget stays
strictly under the smallest.
"""
import os
import posixpath
import re
import shlex
import stat
import time

from .common import GuardDeny, envelope_tool, pretooluse_deny_payload, shell_words, normalize_shell_quotes, code_sink_texts, RESOLVED
from .common import SHELL_SOURCE_WORD, _word_patterns

TAIL = (" Denied mechanically by .claude/hooks/deny-destructive-git.py, trace "
        "ai/ERRORS.md. Targeting a throwaway clone? Re-clone it instead. "
        "Otherwise this is operator-at-the-keyboard work in a real terminal.")

# A fail-closed deny is NOT a detected destructive form. It must say so, or a
# parse failure reads as a git incident (same rule as the env guard's reason).
FAIL_CLOSED_REASON = (
    "destructive-git guard failed closed: it could not read this tool call, so "
    "it denied WITHOUT matching a destructive git form.")

WT = ("overwrites working-tree changes; parallel per-engagement sessions mean "
      "uncommitted cross-lane work is the EXPECTED state here.")

HOOKS_WHY = ("points core.hooksPath away from .githooks, which switches off the "
             "pre-commit doctor and the pre-push range scan for every later "
             "commit and push. The one sanctioned write is `git config "
             "core.hooksPath .githooks`; reading it (--get) stays available.")

INCLUDE_WHY = ("loads another config file, which can point core.hooksPath away "
               "from .githooks and so switch off the pre-commit doctor and the "
               "pre-push range scan. Pass the setting you need with its own -c; "
               "reading include.path (--get) stays available.")

PUSH_WHY = ("rewrites or deletes remote history; the remote is the backup and audit "
            "trail for the repo that IS the business. Plain push stays available.")

PUSH_CONFIG_WHY = ("makes a plain push delete (an empty-source refspec), force (a + refspec) or mirror (any mirror value "
                   "git may not read as false), which " + PUSH_WHY)

REQUIRE_FORCE_WHY = ("sets clean.requireForce to a value git may not read as true (git "
                     "reads false, no, off, an empty value and any number that parses as "
                     "zero, such as 0, 00, -0, 0x0 or 0k, as false), so a plain `git clean` "
                     "deletes untracked files; in this repo that includes gitignored "
                     "local-only business files (wire details, issued invoices). Only true, "
                     "yes, on or a nonzero number is let through; clean -n (dry run) stays "
                     "available.")

# A deny for this is not a detected destructive form either: the check stopped.
TOO_LARGE = "too large to check in time; split the command"
TIME_BUDGET_SECONDS = 5.0

CHECKOUT_PATH_WHY = (
    "names an existing file or directory here (%s), and nothing in this tool call "
    "shows a branch of that name, so git reads it as a path and overwrites its "
    "uncommitted changes. Switch branches with `git switch <branch>`; " + WT)

GIT_WORD = re.compile(r"\bgit\b")
QUOTING = re.compile(r"[\\'\"]")
# Config set through the environment instead of -c; named with the key it sets.
CONFIG_ENV = re.compile(r"GIT_CONFIG_(?:PARAMETERS|KEY_\d+)", re.IGNORECASE)

# Config git reads from a file or a variable this call does not show.
# GIT_CONFIG_GLOBAL and GIT_CONFIG_SYSTEM name the global
# and system files; HOME and XDG_CONFIG_HOME move the global ones
# ($HOME/.gitconfig, $XDG_CONFIG_HOME/git/config); GIT_DIR, GIT_COMMON_DIR and
# the global --git-dir make another repository's config (and index) the local
# ones. A global or system file cannot override this repo's local
# core.hooksPath, but clean.requireForce=false, a + push refspec or a mirror in
# any of them made a plain clean delete and a plain push force or mirror in a
# throwaway repo, so a clean or push under one is denied ("file"). An empty
# GIT_CONFIG_GLOBAL or GIT_CONFIG_SYSTEM, or /dev/null, removes the file
# instead and stays open. GIT_CONFIG_PARAMETERS carries -c settings in its own
# quoting, and a GIT_CONFIG_KEY_<n> built from a variable or substitution hides
# its key: that is command-scope config, which overrides the local
# core.hooksPath as well, so any git command under one is denied ("command").
# GIT_CONFIG stays open: git reads it only in `git config`, whose writes are
# judged by key and value whatever file they go to.
CONFIG_SOURCE_PREFIXES = ("GIT_CONFIG_", "HOME=", "XDG_CONFIG_HOME=", "GIT_DIR=",
                          "GIT_COMMON_DIR=")
CONFIG_FILE_NAMES = frozenset(("GIT_CONFIG_GLOBAL", "GIT_CONFIG_SYSTEM"))
CONFIG_DIR_NAMES = frozenset(("HOME", "XDG_CONFIG_HOME", "GIT_DIR", "GIT_COMMON_DIR"))
EMPTY_CONFIG_FILES = frozenset(("", "/dev/null"))
CONFIG_KEY_NAME = re.compile(r"GIT_CONFIG_KEY_[0-9]+")
# A line of a here-document that may set one of them, read before parsing it.
CONFIG_SOURCE_LINE = re.compile(r"GIT_CONFIG_|HOME=|GIT_DIR=|GIT_COMMON_DIR=")
ASSIGNMENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=")
# Builtins whose assignment words set a variable for the commands after them,
# and the words that can come before one in a simple command (`then export`).
DECLARERS = frozenset(("export", "declare", "typeset", "local", "readonly"))
LEADING_KEYWORDS = frozenset(("!", "if", "then", "else", "elif", "do", "while", "until",
                              "time", "builtin", "command"))
CONFIG_ENV_INCLUDE = re.compile(r"include(?:if)?\.", re.IGNORECASE)
CONFIG_ENV_PUSH = re.compile(r"remote\.\S*\.(?:push|mirror)", re.IGNORECASE)
CONFIG_ENV_FETCH = re.compile(r"remote\.\S*\.fetch", re.IGNORECASE)
PUSH_KEY = re.compile(r"remote\..+\.push")
MIRROR_KEY = re.compile(r"remote\..+\.mirror")
FETCH_KEY = re.compile(r"remote\..+\.fetch")

# How git reads a boolean config value (git_config_bool): true, yes, on and false, no, off in any ASCII letter case, and ""
# as false; anything else as an integer the way git_parse_int reads it, through
# strtoimax with base 0 (leading C blanks, a sign, 0x hex, a leading 0 for
# octal), times a k, m or g unit, within an int. Nonzero is true. git dies on
# every other value, so nothing it guards runs. A C23 0b binary, which newer C
# libraries read, is treated as a value git rejects, so both keys below deny it.
TRUE_WORDS = ("true", "yes", "on")
FALSE_WORDS = ("false", "no", "off")
CONFIG_INT = re.compile(r"[ \t\n\v\f\r]*([+-]?)"
                        r"(?:0[xX]([0-9a-fA-F]+)|(0[0-7]*)|([1-9][0-9]*))(.*)", re.DOTALL)
UNITS = {"": 1, "k": 1 << 10, "m": 1 << 20, "g": 1 << 30}
INT_MAX = (1 << 31) - 1

# Shell reading. Operators are runs of this punctuation, split longest first.
# It is the set shlex means by punctuation_chars=True.
SHELL_PUNCTUATION = "();<>|&"
PUNCT = frozenset(SHELL_PUNCTUATION)
OPS = ("&>>", ";;&", "<<<", "&>", ";;", ";&", "&&", "||", "|&", "<<-", "<<", "<>",
       "<&", ">>", ">&", ">|", "(", ")", ";", "|", "&", "<", ">")
REDIRECTS = frozenset(("&>>", "<<<", "&>", "<<-", "<<", "<>", "<&", ">>", ">&",
                       ">|", "<", ">"))
HEREDOC = re.compile(r"(?<!<)<<(-?)[ \t]*(['\"]?)\\?([A-Za-z0-9_.-]+)\2")
# A quoted word holding a git word and any of these is read as a command too.
NESTED = re.compile(r"[\s;&|()`<>]")
MAX_DEPTH = 8

# Git's own global options, which sit between `git` and the subcommand. -C
# moves where a path argument is looked up; -c and --config-env are judged as
# config; the rest are stepped over, so `git -C /abs switch main` (the form
# CLAUDE.md mandates) is never read as `switch -C`.
GLOBAL_VALUE_OPTIONS = {"--git-dir", "--work-tree", "--namespace", "--attr-source",
                        "--super-prefix", "--list-cmds"}

# Per subcommand: (short options whose value is the rest of the cluster or the
# next word, short options whose optional value is only the rest of the
# cluster, long options whose value may be the next word). Taken from git
# 2.43's own usage (`git <subcommand> -h`), so a value such as `-m --abort` is
# read as the value it is.
SPECS = {
    "add": ("", "", ("chmod", "pathspec-from-file")),
    "am": ("Cp", "S", ("quoted-cr", "whitespace", "directory", "exclude", "include",
                       "patch-format", "resolvemsg", "empty")),
    "branch": ("u", "", ("set-upstream-to", "sort", "format", "points-at")),
    "checkout": ("bB", "", ("orphan", "conflict", "pathspec-from-file")),
    "checkout-index": ("", "", ("prefix", "stage")),
    "cherry-pick": ("mX", "S", ("cleanup", "mainline", "strategy", "strategy-option")),
    "clean": ("e", "", ("exclude",)),
    "fetch": ("jo", "", ("upload-pack", "jobs", "depth", "shallow-since", "shallow-exclude",
                         "deepen", "refmap", "server-option", "negotiation-tip", "filter",
                         "submodule-prefix", "recurse-submodules-default")),
    "pull": ("sXo", "rSj", ("strategy", "strategy-option", "cleanup", "upload-pack", "depth",
                            "shallow-since", "shallow-exclude", "deepen", "refmap",
                            "server-option", "negotiation-tip")),
    "remote-add": ("tm", "", ("track", "master")),
    "commit": ("mFcCt", "uS", ("message", "file", "reuse-message", "reedit-message",
                               "template", "author", "date", "cleanup", "fixup",
                               "squash", "trailer", "pathspec-from-file")),
    "merge": ("sXmF", "S", ("cleanup", "strategy", "strategy-option", "message", "file",
                            "into-name")),
    "push": ("o", "", ("push-option", "repo", "receive-pack", "exec")),
    "read-tree": ("", "", ("index-output", "prefix", "exclude-per-directory",
                           "super-prefix")),
    "rebase": ("CxsX", "Sr", ("onto", "whitespace", "empty", "exec", "strategy",
                              "strategy-option")),
    "reflog": ("", "", ("expire", "expire-unreachable")),
    "reset": ("", "", ("pathspec-from-file",)),
    "restore": ("s", "", ("source", "conflict", "pathspec-from-file")),
    "revert": ("mX", "S", ("cleanup", "mainline", "strategy", "strategy-option")),
    "rm": ("", "", ("pathspec-from-file",)),
    "switch": ("cC", "", ("create", "force-create", "conflict", "orphan")),
    "update-ref": ("m", "", ()),
    "tag": ("mF", "", ("message", "file")),
    "notes": ("mF", "", ("message", "file")),
    "stash": ("m", "", ("message", "pathspec-from-file")),
    "worktree-remove": ("", "", ()),
}

GIT_DATA_OPTIONS = ("message", "format", "pretty", "grep", "grep-reflog", "author",
                    "committer", "date", "cleanup", "fixup", "squash", "trailer",
                    "reuse-message", "reedit-message", "word-diff-regex", "resolvemsg",
    "into-name", "comment", "separator", "reason", "subject-prefix", "signature")
GIT_DATA_SHORTS = {name: "m" for name in (
    "merge", "tag", "notes", "stash", "update-ref", "revert", "cherry-pick",
    "commit-tree", "symbolic-ref", "fmt-merge-msg")}
GIT_DATA_SHORTS.update({name: "SG" for name in (
    "diff", "diff-tree", "diff-files", "diff-index", "log", "show", "rev-list",
    "format-patch", "whatchanged")})
GIT_DATA_SHORTS.update({"commit": "mcC", "notes": "mcC"})
GIT_DATA_TAILS = {"stash": ("save",), "reflog": ("write",)}
WRAPPER_VALUES = {"env": ("-u", "--unset", "-C", "--chdir", "-S", "--split-string"),
                  "command": (), "builtin": (), "time": ("-f", "--format", "-o", "--output"),
                  "exec": ("-a",), "nice": ("-n", "--adjustment"), "nohup": (),
                  "sudo": ("-u", "--user", "-g", "--group", "-h", "--host", "-p",
                           "--prompt", "-C", "--close-from", "-R", "--chroot", "-D",
                           "--chdir", "-r", "--role", "-t", "--type", "-T", "--command-timeout")}

# git config's long options (2.43, and the subcommand options since 2.46). A
# typed long flag counts as every option it can be: its exact name, else each
# option it is a prefix of, since git takes a unique prefix and refuses an
# ambiguous one (`--unset-a core.hooksPath` and `--rem core` unset it).
CONFIG_OPTIONS = (
    "global", "system", "local", "worktree", "file", "blob", "get", "get-all", "get-regexp",
    "get-urlmatch", "replace-all", "add", "unset", "unset-all", "rename-section",
    "remove-section", "list", "fixed-value", "edit", "get-color", "get-colorbool", "type",
    "bool", "int", "bool-or-int", "bool-or-str", "path", "expiry-date", "null", "name-only",
    "includes", "show-origin", "show-scope", "default", "comment", "all", "regexp", "value",
    "url", "append")
CONFIG_VALUE_OPTIONS = frozenset(("file", "blob", "type", "default", "comment", "value", "url"))
CONFIG_READS = frozenset(("get", "get-all", "get-regexp", "get-urlmatch", "get-color",
                          "get-colorbool", "list"))
CONFIG_UNSETS = frozenset(("unset", "unset-all"))
CONFIG_ADDS = frozenset(("add", "replace-all"))
CONFIG_SECTIONS = frozenset(("rename-section", "remove-section"))
# Short options: -f and -t take a value (the rest of the cluster or the next
# word), -l lists and -e edits.
CONFIG_SHORT_ACTIONS = {"l": "list", "e": "edit"}
CONFIG_SHORT_VALUES = "ft"
CONFIG_SUBCOMMANDS = frozenset(("get", "list", "set", "unset", "rename-section",
                                "remove-section", "edit"))

# A pathspec part that is only wildcards: `*`, `**`, `.*`, `*.*`.
SWEEP_PART = re.compile(r"\*+|\.\*|\*\.\*")
GLOB_CHARS = ("*", "?", "[")
# Git's pathspec-magic character class (ctype.c GIT_PATHSPEC_MAGIC). In short
# magic after the leading colon, `/` is top and `!` or `^` exclude; any other
# character of this class is magic git does not implement, so it refuses the
# pathspec; the first character outside it starts the pattern, and a second
# colon ends the magic (pathspec.c parse_short_magic). So `:.` is `.`, `:*` and
# `::*` are `*`, `:/:*` is `*` from the top, and `:` alone is the whole tree.
SHORT_MAGIC = "!\"#%&',-/:;<=>@_`~"


def deny(name, why):
    return GuardDeny("destructive-git guard: %s denied. It %s%s" % (name, why, TAIL),
                     rule=name)


def fail_closed(detail):
    return GuardDeny(FAIL_CLOSED_REASON + " [" + detail + "]", rule="fail-closed")


RESET_HARD = ("reset --hard", "discards uncommitted work in the index and working "
              "tree irrecoverably. reset --soft / --mixed stay available.")
# Git's own equivalents of reset --hard and other
# worktree destruction, each shown to lose work in a throwaway repo.
RESET_MERGE = ("reset --merge", "rewrites working-tree files to the target commit: it "
               "discards a staged change whose working copy matches the index, and "
               "overwrites a gitignored local file the target tracks. reset --soft / "
               "--mixed stay available.")
RESET_KEEP = ("reset --keep", "moves the branch and rewrites working-tree files to the "
              "target commit, overwriting a gitignored local file the target tracks "
              "(wire details and issued invoices are gitignored here). reset --soft / "
              "--mixed stay available.")
READ_TREE_UPDATE = ("read-tree working-tree update", "rewrites working-tree files from a "
                    "tree: with --reset it discards uncommitted changes the way reset "
                    "--hard does, and with -m it discards a staged change the way reset "
                    "--merge does. read-tree without -u (index only) stays available.")
READ_TREE_OUTPUT = ("read-tree --index-output", "writes an index file over the path it "
                    "names, a working-tree file included. read-tree without it stays "
                    "available.")
FORCED_RM = ("forced rm", "removes files together with their uncommitted changes, which rm "
             "without -f refuses to do. rm <path> and rm --cached <path> stay available.")
FORCED_CLEAN = ("forced clean", "deletes untracked files; in this repo that includes "
                "gitignored local-only business files (wire details, issued "
                "invoices). clean -n (dry run) stays available.")
INTERACTIVE_CLEAN = ("interactive clean", "deletes untracked files once its prompt is "
                     "answered, and a pipe can answer it; interactive cleaning is exempt "
                     "from clean.requireForce. In this repo that includes gitignored "
                     "local-only business files (wire details, issued invoices). clean -n "
                     "(dry run) stays available.")
FORCED_CHECKOUT = ("pathspec/forced checkout", WT + " Branch switching (checkout "
                   "<branch>, checkout -b) stays available.")
WORKTREE_RESTORE = ("worktree restore", WT + " restore --staged (unstage only) "
                    "stays available.")
FORCED_SWITCH = ("forced switch", WT + " switch <branch> / switch -c stay available.")
BRANCH_FORCE_DELETE = ("branch force-delete", "force-deletes a branch regardless of "
                       "merge state. branch -d stays available.")
BRANCH_FORCED_MOVE = ("branch forced move/copy", "renames or copies a branch over an "
                      "existing one, which drops that branch's commits from its "
                      "name. branch -m / -c (unforced) stay available.")
BRANCH_FORCED_RESET = ("branch forced reset", "points an existing branch at another "
                       "commit, which drops that branch's commits from its name, as "
                       "checkout -B and switch -C do. branch <new-name> stays available.")
FORCED_PUSH = ("forced/deleting push", PUSH_WHY)
PUSH_NO_VERIFY = ("push --no-verify", "skips the pre-push range scan, the backstop a "
                  "bypassed commit cannot outlive (CLAUDE.md commit protocol).")
SWEEP = ("sweep staging", "sweep staging; a parallel session's uncommitted work gets "
         "swept into a foreign commit. Stage explicit paths.")
COMMIT_SWEEP = ("commit -a sweep", "implicit sweep staging of every tracked change. "
                "Stage explicit paths, then commit.")
COMMIT_NO_VERIFY = ("commit --no-verify", "skips the staged doctor scan. The "
                    "sanctioned unblock for a doctor block is a scoped allow entry, "
                    "not a bypass.")
PATHSPEC_FILE_WHY = ("reads its paths from a file or stdin, which this tool call does "
                     "not show; fed from `git diff --name-only` or `git ls-files` it "
                     "sweeps like add -u or commit -a. Name the paths on the command line.")
ADD_PATHSPEC_FILE = "sweep staging from a pathspec file"
COMMIT_PATHSPEC_FILE = ("commit from a pathspec file", PATHSPEC_FILE_WHY)
# Prompt-driven sweeps, each shown to lose work with real git in a throwaway
# repo.
INTERACTIVE_SWEEP = ("interactive sweep staging", "stages every tracked change when no path "
                     "is named and its prompts are answered, and a pipe or a scripted editor "
                     "answers them (`printf 'a\\n' | git add -p` staged every change in a "
                     "throwaway repo). Name the paths: add -p <path> stays available.")
COMMIT_INTERACTIVE = ("interactive commit sweep", "commits every tracked change when no path "
                      "is named and its prompts are answered, and a pipe answers them, as "
                      "commit -a would. Stage explicit paths, then commit.")
PATCH_CHECKOUT = ("interactive checkout", "discards each working-tree hunk whose prompt is "
                  "answered, and a pipe answers every one (`yes | git checkout -p` discarded "
                  "every change in a throwaway repo). Parallel per-engagement sessions mean "
                  "uncommitted cross-lane work is the EXPECTED state here. restore --staged "
                  "(unstage only) stays available.")
HIDDEN_FILE_WHY = ("runs under a git config file this call does not show (GIT_CONFIG_GLOBAL, "
                   "GIT_CONFIG_SYSTEM, HOME or XDG_CONFIG_HOME names one, and GIT_DIR, "
                   "GIT_COMMON_DIR or --git-dir makes another repository's config and index "
                   "the ones git reads), and ")
HIDDEN_FILE_CLEAN = ("forced clean", HIDDEN_FILE_WHY + "clean.requireForce=false there makes "
                     "a plain `git clean` delete untracked files; in this repo that includes "
                     "gitignored local-only business files (wire details, issued invoices). "
                     "GIT_CONFIG_GLOBAL=/dev/null stays available.")
HIDDEN_FILE_PUSH = ("forced/deleting push", HIDDEN_FILE_WHY + "a + push refspec or a mirror "
                    "there makes a plain push force or mirror, which " + PUSH_WHY)
HIDDEN_FILE_FETCH = ("forced fetch into a branch", HIDDEN_FILE_WHY + "a + fetch refspec into "
                     "refs/heads/ there makes a plain fetch or pull overwrite a local branch, "
                     "dropping its commits from its name (it did in a throwaway "
                     "repo). GIT_CONFIG_GLOBAL=/dev/null stays available.")
HIDDEN_COMMAND_CONFIG = ("config override from the environment", "sets git config through "
                         "GIT_CONFIG_PARAMETERS or a GIT_CONFIG_KEY_<n> built from a variable "
                         "or substitution, which this call does not show. Command-scope config "
                         "overrides the local core.hooksPath, so it can switch off the "
                         "pre-commit doctor and the pre-push range scan, and it can make a "
                         "plain push force or mirror or a plain clean delete. Pass each "
                         "setting with its own -c.")
CONFIG_EDIT = ("config edit", "opens a config file in an editor, and an editor set through "
               "GIT_EDITOR, core.editor or VISUAL writes whatever it is told, which this call "
               "does not show (a scripted one set clean.requireForce=false in a throwaway "
               "repo, and a plain `git clean` then deleted). Set each key with its own `git "
               "config <key> <value>`.")
RENAME_WHY = ("renames a config section into %s, and every key the old section held comes "
              "along (a key set first under another name, such as foo.%s, becomes %s), which ")
RENAME_CLEAN = ("forced clean", RENAME_WHY % ("clean", "requireForce", "clean.requireForce")
                + "can make a plain `git clean` delete untracked files; in this repo that "
                "includes gitignored local-only business files (wire details, issued "
                "invoices).")
RENAME_INCLUDE = ("config include", RENAME_WHY % ("include", "path", "include.path")
                  + INCLUDE_WHY)
RENAME_REMOTE = ("forced/deleting push", RENAME_WHY % ("remote.<name>", "mirror",
                                                       "remote.<name>.mirror")
                 + PUSH_CONFIG_WHY)
MERGE_ABORT = ("merge --abort", "runs reset --merge, which rewrites working-tree files to the "
               "pre-merge commit and discards the conflict resolution in progress. Finish and "
               "commit the merge, or merge --quit, which leaves the index and working tree as "
               "they are.")
SEQUENCER_ABORT = ("sequencer abort/skip", "rewrites working-tree files to a commit and "
                   "discards the conflict resolution in progress; rebase --abort and --skip "
                   "reset --hard, which also drops another session's edit to any tracked "
                   "file. --continue and --quit leave the index and working tree as they are.")
STASH_DROP = ("stash drop", "deletes stashed work (drop one entry, clear every entry), and the "
              "stash stack is shared by every worktree and session here. stash, stash list "
              "and stash pop stay available.")
REFLOG_DELETE = ("reflog delete/expire", "deletes reflog entries, and each stash is one: "
                 "reflog delete stash@{0} is stash drop, and expire --expire=now dropped every "
                 "stash in a throwaway repo, along with the record reset and rebase leave to "
                 "recover from. --dry-run stays available.")
FORCED_WORKTREE_REMOVE = ("forced worktree remove", "deletes a worktree together with its "
                          "modified, untracked and ignored files, which worktree remove "
                          "without -f refuses for a modified or untracked file. Plain "
                          "worktree remove stays available.")
REF_DELETE = ("ref delete", "deletes a ref outright: a branch with commits no other branch "
              "holds, which branch -d refuses, or refs/stash with every stash; with --stdin "
              "it takes updates this call does not show. branch -d stays available.")
# Reversed diffs, rm sweeps and forced fetches, each shown to lose work with
# real git in a throwaway repo.
REVERSED_WORKING_DIFF = ("reversed working diff", "applies the working diff in reverse: its "
                         "patch comes from git diff in this same command (a pipe, a process "
                         "substitution, a here-string or a file the command wrote), and "
                         "applying it in reverse to the working tree reverts every "
                         "uncommitted change it holds (it discarded every edit in a "
                         "throwaway repo). Parallel per-engagement sessions mean uncommitted "
                         "cross-lane work is the EXPECTED state here. apply --check, apply "
                         "--cached and apply -R of another patch file stay available.")
RM_SWEEP = ("rm sweep", "removes every tracked file its pathspec reaches from the index (and, "
            "without --cached, from the working tree), so the next commit deletes them all "
            "(rm -r --cached . then a commit deleted every tracked file in a throwaway repo). "
            "Name the paths: rm --cached <path> stays available.")
RM_PATHSPEC_FILE = "rm from a pathspec file"
FORCED_FETCH = ("forced fetch into a branch", "updates a local branch whatever it held (a + "
                "refspec, --force, or a forced --refmap whose destination is refs/heads/ or a "
                "bare name) or, with --prune, deletes one the remote lacks, which drops that "
                "branch's commits from its name, as branch -f does. git fetch <remote> "
                "[<branch>] and a remote-tracking destination (refs/remotes/...) stay "
                "available.")
FETCH_STDIN = ("fetch from stdin", "takes refspecs from stdin, which this call does not show, "
               "and a + refspec there force-moves a local branch (it did in a throwaway repo). "
               "Name the refspecs on the command line.")
FETCH_CONFIG = ("forced fetch into a branch", "sets a fetch refspec whose destination is a "
                "local branch (refs/heads/ or a bare name), which makes a plain fetch "
                "force-update that branch (a + refspec) and a fetch --force or --prune move or "
                "delete it, dropping its commits from its name. A remote-tracking destination "
                "(refs/remotes/...) stays available.")
MIRROR_FETCH_REMOTE = ("forced fetch into a branch", "sets up a fetch mirror, whose refspec "
                       "+refs/*:refs/* makes every later fetch from it overwrite each local "
                       "branch the remote also has (it dropped a branch's commit in a throwaway "
                       "repo). git remote add <name> <url> stays available.")
MIRROR_PUSH_REMOTE = ("forced/deleting push", "sets up a push mirror, which makes every plain "
                      "push to it mirror (force-update and delete remote branches), which "
                      + PUSH_WHY)


class Parsed(object):
    """One subcommand's arguments: short letters, long names as typed (without
    `--` or `=value`), each long option's value as (typed name, value),
    positional words, and whether `--` was seen."""

    def __init__(self):
        self.shorts = set()
        self.longs = []
        self.values = []
        self.positional = []
        self.dashdash = False
        self.data = {}

    def short(self, letters):
        return any(letter in self.shorts for letter in letters)

    def long(self, *options):
        """True when a typed long option is the start of any of these."""
        return any(option.startswith(name) for name in self.longs for option in options)

    def value_of(self, option):
        """Every value given to a typed long option that is the start of this one."""
        return [value for name, value in self.values if option.startswith(name)]


def parse(args, spec):
    short_values, short_optional, long_values = spec
    parsed = Parsed()
    index = 0
    while index < len(args):
        arg = args[index]
        index += 1
        if parsed.dashdash:
            parsed.positional.append(arg)
        elif arg == "--":
            parsed.dashdash = True
        elif arg.startswith("--"):
            name, equals, value = arg[2:].partition("=")
            if name:
                parsed.longs.append(name)
                if equals:
                    parsed.values.append((name, value))
                    parsed.data[index - 1] = (name, value)
                elif (index < len(args)
                        and any(option.startswith(name) for option in long_values)):
                    parsed.values.append((name, args[index]))
                    parsed.data[index] = (name, args[index])
                    index += 1
        elif arg.startswith("-") and len(arg) > 1:
            letters = arg[1:]
            for at, letter in enumerate(letters):
                parsed.shorts.add(letter)
                if letter in short_values:
                    value = letters[at + 1:] if at < len(letters) - 1 else (
                        args[index] if index < len(args) else "")
                    parsed.data[index - 1 if at < len(letters) - 1 else index] = (letter, value)
                    if at == len(letters) - 1 and index < len(args):
                        index += 1
                    break
                if letter in short_optional:
                    break
        else:
            parsed.positional.append(arg)
    return parsed


def canonical(path):
    return posixpath.normpath(path) if path else "."


def pathspec_magic(arg):
    """(magic, pattern) of one pathspec, read the way git's parser reads it
    (pathspec.c parse_element_magic): the long form `:(top,glob)`
    by its comma-separated words, `prefix:<n>` and `attr:<spec>` by their names,
    and the short form by SHORT_MAGIC. magic is None when git refuses the
    pathspec, a long form without its closing parenthesis."""
    if not arg.startswith(":"):
        return frozenset(), arg
    if arg.startswith(":("):
        words, start, at = [], 2, 2
        while at < len(arg) and arg[at] != ")":
            if arg[at] == "\\" and at + 1 < len(arg):
                at += 2
                continue
            if arg[at] == ",":
                words.append(arg[start:at])
                start = at + 1
            at += 1
        if at >= len(arg):
            return None, arg
        words.append(arg[start:at])
        # git matches magic names exactly and refuses `:(EXCLUDE)x`; reading any
        # spelling of exclude as exclude keeps this guard's earlier verdict on
        # a pathspec git refuses either way.
        return (frozenset(word.split(":", 1)[0] if word.startswith(("prefix:", "attr:"))
                          else "exclude" if word.strip().lower() == "exclude" else word
                          for word in words if word), arg[at + 1:])
    magic, at = set(), 1
    while at < len(arg) and arg[at] != ":":
        char = arg[at]
        if char in "!^":
            magic.add("exclude")
        elif char == "/":
            magic.add("top")
        elif char in SHORT_MAGIC:
            magic.add("unimplemented")
        else:
            break
        at += 1
    if arg[at:at + 1] == ":":
        at += 1
    return frozenset(magic), arg[at:]


def pattern_parts(pattern, where):
    """The components of a pathspec's pattern below the directory it may be
    anchored at, or None when that cannot be known. A relative pattern loses
    its leading `..` components, since the working directory may be any depth
    below the top; an absolute one is read below the deepest directory it
    shares with the working directory, which may be the top."""
    path = canonical(pattern)
    if os.name == "nt" and not where and re.match(r"[A-Za-z]:(?![/\\])", pattern):
        path = canonical(pattern[2:])  # a bare drive names its current folder, here unknown
    anchored = path.startswith("/")
    if os.name == "nt" and where and (anchored or os.path.splitdrive(pattern)[0]):
        # Read as change_dir reads a folder: on where's drive unless it names its own.
        # Where that folder is unknown, the pattern is read below as on other systems.
        path, anchored = os.path.normpath(os.path.join(where, pattern)), True
    if anchored:
        if not where:
            return None
        mine = [part for part in path.replace(os.sep, "/").split("/") if part]
        held = [part for part in os.path.normpath(where).replace(os.sep, "/").split("/") if part]
        shared = 0
        while (shared < min(len(mine), len(held))
               and mine[shared].casefold() == held[shared].casefold()):
            shared += 1
        return mine[shared:]
    parts = [part for part in path.split("/") if part not in ("", ".")]
    while parts and parts[0] == "..":
        parts.pop(0)
    return parts


# On Windows, a path on a drive letter, rooted on the working folder's drive, or behind the
# \\.\ or \\?\ prefix (other than its UNC form): never one on a network share.
LOCAL_ABSOLUTE = re.compile(r"[A-Za-z]:|[\\/](?![\\/])|[\\/]{2}[.?][\\/](?!UNC[\\/])", re.I)


def sweeps_tree(arg, where, mode=""):
    """True when one pathspec reaches the whole tree or ranges over the top of
    it: `.` and `..` however they are written (`./.`, `.//`, `src/..`, `../..`),
    an absolute path that is the working directory or holds it, any magic with
    an empty pattern (`:/`, `:(top)`, `:`, `::`, `:(literal)`), or a pattern
    whose first component starts with a wildcard (`*`, `*.md`, `?*`, `[a-z]*`,
    `[[:alpha:]]*`, `**/*`, `*/notes.md`) unless it is literal. Without glob
    magic a wildcard matches `/` too, so `*.md` is every .md change anywhere;
    with it `*.md` is every one at the top, which `git add *.md`
    unquoted is as well. The magic is read the way git reads it, so `:.`, `:*`,
    `::*` and `:/:*` are `.` and `*`. `outputs/*.md` and
    `:/outputs/foo.md` name a directory first and stay open."""
    magic, pattern = (frozenset(), arg) if mode == "literal" else pathspec_magic(arg)
    if magic is None or "exclude" in magic:
        return False
    readings = [pattern]
    if pattern.startswith("~"):
        readings = [os.path.expanduser(pattern)]
        # Python reads ~ on Windows from the user profile, Git Bash from HOME: judge both.
        home = os.environ.get("HOME")
        if os.name == "nt" and home and pattern.split("/", 1)[0] == "~":
            readings.append(home + pattern[1:])
    pairs = [(reading, where) for reading in readings]
    if os.name == "nt" and where:
        # An absolute pattern and the working folder again as the system resolves both:
        # 8.3 names, trailing dots and spaces and the \\.\ prefix, where the path exists.
        # A network share is not looked up: its host may take seconds to answer.
        pairs += [(os.path.realpath(os.path.join(where, reading)), os.path.realpath(where))
                  for reading in readings if LOCAL_ABSOLUTE.match(reading)]
    for reading, folder in pairs:
        parts = pattern_parts(reading, folder)
        if parts is None:
            continue
        if not parts:
            return True
        if "literal" in magic or mode == "literal" or (mode == "noglob" and "glob" not in magic):
            continue
        if parts[0][:1] in GLOB_CHARS or all(SWEEP_PART.fullmatch(part) for part in parts):
            return True
    return False


def excludes_only(args, mode=""):
    """True when every pathspec is an exclusion, in the long form or the short
    one (`:!x`, `:^x`, `:/!x`, `:!/x`): git then adds everything else."""
    def excluding(arg):
        magic, _pattern = pathspec_magic(arg)
        return bool(magic) and "exclude" in magic
    return mode != "literal" and bool(args) and all(excluding(arg) for arg in args)


PATHSPEC_FILE_LIMIT = 65536


def pathspec_file_hit(parsed, where, label):
    """Read only bounded regular files of unquoted, explicit literal paths."""
    from .env import check_env_tool
    files = parsed.value_of("pathspec-from-file")
    if not files:
        return deny(label, "requires a pathspec file naming explicit literal paths.")
    for source in files:
        path = change_dir(where, source)
        detail = "must name an existing regular file of at most 65536 bytes"
        if source == "-" or not source or path is None:
            return deny(label, detail + "; stdin or an unresolved source cannot be validated.")
        if check_env_tool("Read", {"file_path": path}, cwd=where):
            return deny(label, "cannot read a protected pathspec file.")
        try:
            # Windows has no O_NONBLOCK; opening a pipe there does not wait, and fstat refuses it.
            fd = os.open(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0))
            with os.fdopen(fd, "rb") as handle:
                info = os.fstat(handle.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_size > PATHSPEC_FILE_LIMIT:
                    return deny(label, detail + ".")
                content = handle.read(PATHSPEC_FILE_LIMIT + 1)
            if len(content) > PATHSPEC_FILE_LIMIT:
                return deny(label, detail + ".")
            text = content.decode("utf-8")
        except (OSError, UnicodeError, ValueError):
            return deny(label, detail + ", readable as UTF-8.")
        paths = (text.split("\x00") if parsed.long("pathspec-file-nul")
                 else [line.removesuffix("\r") for line in text.split("\n")])
        if paths and paths[-1] == "":
            paths.pop()
        if not paths or any(not path or path.startswith((":", "-", '"'))
                            or any(char in path for char in "*?[]\\")
                            or any(ord(char) < 32 for char in path)
                            or sweeps_tree(path, where) for path in paths):
            return deny(label, "requires nonempty explicit literal paths, without sweeps, "
                        "glob characters, quoting, control characters or pathspec magic.")
        for path in set(paths):
            spend()
            if check_env_tool("Read", {"file_path": path}, cwd=where):
                return deny(label, "pathspec file selects a protected path.")
        parsed.positional.extend(paths)
    return None


def names_pathspec(arg, where):
    """A checkout argument that can only be a pathspec: glob characters or magic
    (never legal in a branch name), or a spelling of the whole tree."""
    return (any(char in arg for char in GLOB_CHARS) or arg.startswith(":")
            or sweeps_tree(arg, where))


def is_absolute(path):
    """os.path.isabs as Python 3.13 answers it: on Windows a path with one leading
    slash (/tmp, \\x) names a folder on the current drive, so it is relative there."""
    if os.name == "nt" and path[:1] in ("/", "\\") and path[1:2] not in ("/", "\\"):
        return False
    return os.path.isabs(path)


def exists_here(arg, where):
    if not where or arg in ("-", "") or "$" in arg or "`" in arg:
        return False
    path = os.path.expanduser(arg)
    return os.path.lexists(path if is_absolute(path) else os.path.join(where, path))


def change_dir(where, target):
    """The directory after a literal cd or -C, or None when it cannot be known."""
    if where is None or "$" in target or "`" in target or target == "-":
        return None
    target = os.path.expanduser(target)
    return os.path.normpath(target if is_absolute(target) else os.path.join(where, target))


def rule_reset(args, where):
    parsed = parse(args, SPECS["reset"])
    if parsed.long("hard"):
        return deny(*RESET_HARD)
    if parsed.long("merge"):
        return deny(*RESET_MERGE)
    return deny(*RESET_KEEP) if parsed.long("keep") else None


def rule_read_tree(args, where):
    """read-tree -u with --reset is reset --hard, with -m it is reset --merge, and
    --index-output writes an index over any path it names. Without -u only the
    index changes, as with reset --mixed, and with --prefix git refuses to
    overwrite a file the index or the working tree already holds, so those
    stay open."""
    parsed = parse(args, SPECS["read-tree"])
    if parsed.long("index-output"):
        return deny(*READ_TREE_OUTPUT)
    if parsed.short("u") and (parsed.short("m") or parsed.long("reset")):
        return deny(*READ_TREE_UPDATE)
    return None


def rule_rm(args, where, mode=""):
    """Deny forced removals and sweep scopes; validate path files before use."""
    parsed = parse(args, SPECS["rm"])
    if parsed.short("f") or parsed.long("force"):
        return deny(*FORCED_RM)
    if parsed.long("pathspec-from-file"):
        hit = pathspec_file_hit(parsed, where, RM_PATHSPEC_FILE)
        if hit:
            return hit
    if (any(sweeps_tree(arg, where, mode) for arg in parsed.positional)
            or excludes_only(parsed.positional, mode)):
        return deny(*RM_SWEEP)
    return None


def rule_clean(args, where):
    """-f overrides clean.requireForce, and so does -i: interactive cleaning is
    exempt from it (`printf 'c\\n' | git clean -idx` deletes)."""
    parsed = parse(args, SPECS["clean"])
    if parsed.short("f") or parsed.long("force"):
        return deny(*FORCED_CLEAN)
    if parsed.short("i") or parsed.long("interactive"):
        return deny(*INTERACTIVE_CLEAN)
    return None


def rule_checkout(args, where):
    parsed = parse(args, SPECS["checkout"])
    if parsed.short("fB") or parsed.long("force"):
        return deny(*FORCED_CHECKOUT)
    if parsed.short("p") or parsed.long("patch"):
        return deny(*PATCH_CHECKOUT)
    if parsed.dashdash or parsed.long("pathspec-from-file") or len(parsed.positional) > 1:
        return deny(*FORCED_CHECKOUT)
    if not parsed.positional:
        return None
    arg = parsed.positional[0]
    if names_pathspec(arg, where):
        return deny(*FORCED_CHECKOUT)
    creating = parsed.short("bt") or parsed.long("orphan", "detach", "track")
    if not creating and exists_here(arg, where):
        return deny("checkout of an existing path", CHECKOUT_PATH_WHY % arg[:200])
    return None


def rule_checkout_index(args, where):
    parsed = parse(args, SPECS["checkout-index"])
    return deny(*FORCED_CHECKOUT) if parsed.short("f") or parsed.long("force") else None


def rule_restore(args, where):
    parsed = parse(args, SPECS["restore"])
    staged = parsed.short("S") or parsed.long("staged")
    worktree = parsed.short("W") or parsed.long("worktree")
    return deny(*WORKTREE_RESTORE) if worktree or not staged else None


def rule_switch(args, where):
    parsed = parse(args, SPECS["switch"])
    if parsed.short("fC") or parsed.long("force", "discard-changes", "force-create"):
        return deny(*FORCED_SWITCH)
    return None


def rule_branch(args, where):
    parsed = parse(args, SPECS["branch"])
    force = parsed.short("f") or parsed.long("force")
    if parsed.short("D") or (force and (parsed.short("d") or parsed.long("delete"))):
        return deny(*BRANCH_FORCE_DELETE)
    if parsed.short("MC") or (force and (parsed.short("mc") or parsed.long("move", "copy"))):
        return deny(*BRANCH_FORCED_MOVE)
    # branch -f <name> [<start>] resets an existing branch the way checkout -B
    # and switch -C do, so it is denied the same way.
    return deny(*BRANCH_FORCED_RESET) if force else None


def destructive_refspec(value):
    return value.startswith("+") or (value.startswith(":") and len(value) > 1)


def rule_push(args, where):
    parsed = parse(args, SPECS["push"])
    if parsed.short("fd") or parsed.long("force", "force-with-lease", "force-if-includes",
                                         "mirror", "delete", "prune"):
        return deny(*FORCED_PUSH)
    if any(destructive_refspec(arg) for arg in parsed.positional):
        return deny(*FORCED_PUSH)
    return deny(*PUSH_NO_VERIFY) if parsed.long("no-verify") else None


def rule_add(args, where, mode=""):
    """Deny sweep staging in add/stage, including an unscoped update or prompt.
    A path file is allowed only after its literal scope has been validated."""
    parsed = parse(args, SPECS["add"])
    if parsed.short("A") or parsed.long("all", "no-ignore-removal"):
        return deny(*SWEEP)
    if parsed.long("pathspec-from-file"):
        hit = pathspec_file_hit(parsed, where, ADD_PATHSPEC_FILE)
        if hit:
            return hit
    if not parsed.positional and (parsed.short("u") or parsed.long("update")):
        return deny(*SWEEP)
    if (any(sweeps_tree(arg, where, mode) for arg in parsed.positional)
            or excludes_only(parsed.positional, mode)):
        return deny(*SWEEP)
    if not parsed.positional and (parsed.short("pie")
                                  or parsed.long("patch", "interactive", "edit")):
        return deny(*INTERACTIVE_SWEEP)
    return None


def rule_commit(args, where, mode=""):
    """commit -a and a whole-tree pathspec sweep, and so do -p and --interactive
    with no path once a pipe answers them (commit's -i is --include)."""
    parsed = parse(args, SPECS["commit"])
    if parsed.short("a") or parsed.long("all"):
        return deny(*COMMIT_SWEEP)
    if parsed.long("pathspec-from-file"):
        return deny(*COMMIT_PATHSPEC_FILE)
    if (any(sweeps_tree(arg, where, mode) for arg in parsed.positional)
            or excludes_only(parsed.positional, mode)):
        return deny(*COMMIT_SWEEP)
    if not parsed.positional and (parsed.short("p") or parsed.long("patch", "interactive")):
        return deny(*COMMIT_INTERACTIVE)
    if parsed.short("n") or parsed.long("no-verify"):
        return deny(*COMMIT_NO_VERIFY)
    return None


def config_int(value):
    """The integer git_parse_int reads from a config value, or None when git
    rejects it (see CONFIG_INT)."""
    found = CONFIG_INT.fullmatch(value)
    if not found:
        return None
    sign, hexadecimal, octal, decimal, unit = found.groups()
    if not unit.isascii() or unit.lower() not in UNITS:
        return None
    if hexadecimal is not None:
        digits, base = hexadecimal, 16
    elif octal is not None:
        digits, base = octal, 8
    else:
        digits, base = decimal, 10
    digits = digits.lstrip("0")
    if not digits:
        return 0
    if len(digits) > 11:  # past any int, and never a huge int() conversion
        return None
    number = int(digits, base) * UNITS[unit.lower()]
    if number > INT_MAX:
        return None
    return -number if sign == "-" else number


def config_bool(value, known=True):
    """What git reads a boolean config value as: True, False, or None when that
    cannot be known here or git rejects the value. value is None when it is
    hidden (--config-env names a variable); known is False when there is no
    value at all (`-c key` alone), which git reads as true."""
    if value is None:
        return None
    if not known:
        return True
    if value == "":
        return False
    word = value.lower() if value.isascii() else None
    if word in TRUE_WORDS:
        return True
    if word in FALSE_WORDS:
        return False
    number = config_int(value)
    return None if number is None else number != 0


def config_key_hit(key, value, known, rewrite):
    """Deny for setting one config key: core.hooksPath (unless it names the
    sanctioned .githooks), an include, a + push refspec, a mirror git may read
    as true, a fetch refspec into a local branch, or a
    clean.requireForce git may not read as true. Each boolean is
    judged the fail-safe way: what git's own rules cannot show to be safe is
    denied. value is None when it cannot be seen
    (--config-env); known is False when it is absent (`-c key` alone sets a
    boolean true)."""
    key = key.strip().casefold()
    if key.startswith("alias."):
        return deny("persistent alias definition" if rewrite else "inline alias definition",
                    "alias definitions cannot be resolved safely; use the explicit git command.")
    if key == "core.hookspath":
        if known and value is not None and value.strip() == ".githooks":
            return None
        return deny("core.hooksPath %s" % ("rewrite" if rewrite else "override"), HOOKS_WHY)
    if key.split(".", 1)[0] in ("include", "includeif"):
        return deny("config include%s" % ("" if rewrite else " override"), INCLUDE_WHY)
    if PUSH_KEY.fullmatch(key) and (value is None or destructive_refspec(value.strip())):
        return deny("forced/deleting push", PUSH_CONFIG_WHY)
    if MIRROR_KEY.fullmatch(key) and config_bool(value, known) is not False:
        return deny("forced/deleting push", PUSH_CONFIG_WHY)
    if FETCH_KEY.fullmatch(key) and (value is None or refspec_reach(value)[1]):
        return deny(*FETCH_CONFIG)
    if key == "clean.requireforce" and config_bool(value, known) is not True:
        return deny("forced clean", REQUIRE_FORCE_WHY)
    return None


def config_override(pair, from_env=False):
    """Deny for one `-c key=value` or `--config-env key=VAR` pair, or None."""
    key, equals, value = pair.partition("=")
    return config_key_hit(key, None if from_env else value, bool(equals), False)


def config_flag(typed):
    """The git config long options a typed flag (without `--`) can be."""
    if not typed:
        return frozenset()
    if typed in CONFIG_OPTIONS:
        return frozenset((typed,))
    return frozenset(name for name in CONFIG_OPTIONS if name.startswith(typed))


def config_arguments(args):
    """(flags, names) of one `git config` call, read the way git reads it: for
    each flag the set of options it can be, then the positional words. Options
    stop at the first word that is not one (after a subcommand, at the next),
    so every word after the key is positional, dashes and all: `git config
    core.hooksPath --get` writes the value --get, and `git config
    clean.requireForce -0` writes -0."""
    flags, names = [], []
    index = 0
    while index < len(args):
        arg = args[index]
        index += 1
        if names and (names[0] not in CONFIG_SUBCOMMANDS or len(names) > 1):
            names.append(arg)
        elif arg == "--":
            names.extend(args[index:])
            break
        elif arg.startswith("--"):
            typed, equals, _value = arg[2:].partition("=")
            options = config_flag(typed)
            flags.append(options)
            if not equals and options & CONFIG_VALUE_OPTIONS:
                index += 1
        elif arg.startswith("-") and arg != "-":
            for at, letter in enumerate(arg[1:]):
                if letter in CONFIG_SHORT_ACTIONS:
                    flags.append(frozenset((CONFIG_SHORT_ACTIONS[letter],)))
                if letter in CONFIG_SHORT_VALUES:
                    if at == len(arg) - 2:
                        index += 1
                    break
        else:
            names.append(arg)
    return flags, names


def renamed_into(section):
    """Deny for renaming a config section into clean, include, includeIf or
    remote.<name>: every key the old section held comes along, so a key set
    first under an innocent name becomes clean.requireForce, include.path or
    remote.<name>.mirror (each made a plain clean delete, a
    commit skip its hook, or a plain push mirror in a throwaway repo)."""
    name = section.split(".", 1)[0].casefold()
    if name == "alias":
        return config_key_hit("alias.*", None, False, True)
    if name == "clean":
        return deny(*RENAME_CLEAN)
    if name in ("include", "includeif"):
        return deny(*RENAME_INCLUDE)
    if name == "remote":
        return deny(*RENAME_REMOTE)
    return None


def rule_config(args, where):
    """`git config` that writes core.hooksPath (anything but .githooks), unsets
    it or drops its section, writes an include, sets a + push refspec, a
    mirror git may read as true, a fetch refspec into a local branch,
    or a clean.requireForce git may not read as true, renames a
    section into one of those, or opens an editor on the file.
    Reads and unrelated keys stay open."""
    flags, names = config_arguments(args)

    def can_be(actions):
        return any(options & actions for options in flags)

    sub = names[0] if names and names[0] in CONFIG_SUBCOMMANDS else None
    rest = names[1:] if sub else names
    if can_be(frozenset(("edit",))) or sub == "edit":
        return deny(*CONFIG_EDIT)
    if can_be(CONFIG_SECTIONS) or sub in ("rename-section", "remove-section"):
        if any(name.casefold() == "core" for name in rest):
            return deny("core.hooksPath rewrite", HOOKS_WHY)
        renaming = can_be(frozenset(("rename-section",))) or sub == "rename-section"
        return renamed_into(rest[1]) if renaming and len(rest) > 1 else None
    reads = any(options and options <= CONFIG_READS for options in flags)
    if reads or sub in ("get", "list") or not rest:
        return None
    key, values = rest[0], rest[1:]
    unset = can_be(CONFIG_UNSETS) or sub == "unset"
    adds = can_be(CONFIG_ADDS)
    if key.casefold() == "core.hookspath":
        if unset or adds or (values and values != [".githooks"]):
            return deny("core.hooksPath rewrite", HOOKS_WHY)
        return None
    if unset or not (values or adds):
        return None
    return config_key_hit(key, values[0] if values else "", bool(values), True)


def rule_merge(args, where):
    """merge --abort runs reset --merge, which is denied."""
    return deny(*MERGE_ABORT) if parse(args, SPECS["merge"]).long("abort") else None


def sequencer_rule(name):
    """cherry-pick, revert, rebase and am: --abort and --skip rewrite working-tree
    files and drop the conflict resolution in progress."""
    def rule(args, where):
        parsed = parse(args, SPECS[name])
        return deny(*SEQUENCER_ABORT) if parsed.long("abort", "skip") else None
    return rule


def rule_stash(args, where):
    """stash drop and stash clear delete stashed work. git takes a stash
    subcommand only as the first word, whole (`stash dro` and `stash -q drop`
    are refused), so stash, stash list and stash pop stay open."""
    return deny(*STASH_DROP) if args and args[0] in ("drop", "clear") else None


def rule_reflog(args, where):
    """reflog delete and expire delete reflog entries, stashes among them;
    --dry-run stays open."""
    if not args or args[0] not in ("delete", "expire"):
        return None
    return None if parse(args[1:], SPECS["reflog"]).long("dry-run") else deny(*REFLOG_DELETE)


def rule_worktree(args, where):
    """worktree remove -f deletes a worktree's modified, untracked and ignored
    files; -f twice also removes a locked one. Plain remove refuses a
    modified or untracked file, and stays open."""
    if not args or args[0] != "remove":
        return None
    parsed = parse(args[1:], SPECS["worktree-remove"])
    return deny(*FORCED_WORKTREE_REMOVE) if parsed.short("f") or parsed.long("force") else None


def rule_update_ref(args, where):
    """update-ref -d deletes a ref (a branch past branch -d's check, or
    refs/stash with every stash), --stdin takes updates this call does not
    show, and moving a refs/heads/ ref is branch -f by another name. update-ref
    HEAD (reset --soft by another name) and other refs stay open."""
    parsed = parse(args, SPECS["update-ref"])
    if parsed.short("d") or parsed.long("stdin"):
        return deny(*REF_DELETE)
    if parsed.positional and parsed.positional[0].startswith("refs/heads/"):
        return deny(*BRANCH_FORCED_RESET)
    return None


def local_branch(destination):
    """True when a fetch refspec's destination is a local branch or may reach
    one. git makes refs/heads/<name> of a bare name and of heads/<name>, and
    keeps tags/ and remotes/ where they say (remote.c get_local_ref); a
    wildcard in the part after refs/ may match heads, and a case-insensitive
    disk may store refs/Heads/ as refs/heads/, so both count, conservatively."""
    if not destination:
        return False
    if destination.startswith("refs/"):
        first = destination[5:].split("/", 1)[0]
        return first.lower() == "heads" or "*" in first
    return not destination.startswith(("tags/", "remotes/"))


def refspec_reach(spec):
    """(forced, reaches a local branch) of one fetch refspec."""
    spec = spec.strip()
    forced = spec.startswith("+")
    body = spec[1:] if forced else spec
    if body.startswith("^") or ":" not in body:
        return forced, False
    return forced, local_branch(body.rpartition(":")[2])


def fetch_rule(name):
    """fetch and pull: a refspec whose destination is a local
    branch, forced by a leading + or by --force, points that branch at the
    fetched commit whatever it held, and with --prune a pattern into
    refs/heads/ deletes each branch the remote lacks; --refmap values are
    refspecs too, and fetch --stdin takes refspecs this call does not show.
    Each lost a branch's commit in a throwaway repo. The first positional word
    is the repository; a refspec with no destination only writes FETCH_HEAD."""
    def rule(args, where):
        parsed = parse(args, SPECS[name])
        if name == "fetch" and parsed.long("stdin"):
            return deny(*FETCH_STDIN)
        force = parsed.short("f") or parsed.long("force")
        prune = parsed.short("p") or parsed.long("prune")
        for spec in parsed.positional[1:] + parsed.value_of("refmap"):
            forced, local = refspec_reach(spec)
            if local and (forced or force or prune):
                return deny(*FORCED_FETCH)
        return None
    return rule


def rule_remote(args, where):
    """remote add --mirror: a fetch mirror (the default) writes
    +refs/*:refs/*, so the next fetch from it overwrote a local branch in a
    throwaway repo, and a push mirror makes every plain push mirror."""
    at = 0
    while at < len(args) and args[at].startswith("-"):
        at += 1
    if at >= len(args) or args[at] != "add":
        return None
    parsed = parse(args[at + 1:], SPECS["remote-add"])
    if not parsed.long("mirror"):
        return None
    kinds = parsed.value_of("mirror")
    return deny(*(MIRROR_PUSH_REMOTE if kinds and kinds[-1] == "push" else MIRROR_FETCH_REMOTE))


# What a reversed `git apply` reads. git diff, diff-files and
# diff-index print the working diff (diff-tree, show and stash show print
# committed changes, which stay recoverable), and these names are stdin.
DIFF_PRODUCERS = frozenset(("diff", "diff-files", "diff-index"))
STDIN_NAMES = frozenset(("-", "/dev/stdin", "/dev/fd/0", "/proc/self/fd/0"))
# git apply's long options (2.43, `git apply -h`); those in APPLY_VALUES take a
# value, and those in APPLY_READ_ONLY turn applying off unless --apply is given.
APPLY_OPTIONS = (
    "exclude", "include", "no-add", "add", "stat", "numstat", "summary", "check", "index",
    "intent-to-add", "cached", "unsafe-paths", "apply", "3way", "build-fake-ancestor",
    "whitespace", "ignore-space-change", "ignore-whitespace", "reverse", "unidiff-zero",
    "reject", "allow-overlap", "verbose", "quiet", "inaccurate-eof", "recount", "directory",
    "allow-empty")
APPLY_VALUES = frozenset(("exclude", "include", "build-fake-ancestor", "whitespace",
                          "directory"))
APPLY_READ_ONLY = ("stat", "numstat", "summary", "check", "build-fake-ancestor")


def apply_option(typed):
    """[(name, on)] for one typed git apply long option: its exact name, its --no-
    form, else every option it abbreviates either way (git takes a unique
    abbreviation and refuses an ambiguous one)."""
    if typed in APPLY_OPTIONS:
        return [(typed, True)]
    if typed.startswith("no-") and typed[3:] in APPLY_OPTIONS:
        return [(typed[3:], False)]
    found = [(name, True) for name in APPLY_OPTIONS if name.startswith(typed)]
    if typed.startswith("no-"):
        found += [(name, False) for name in APPLY_OPTIONS if name.startswith(typed[3:])]
    return found


def apply_reading(args, start):
    """(reverse, writes the working tree, patch word indexes) of the git apply
    whose arguments start at args[start], its options read in order, the last
    one winning, as git reads them: --check, --stat, --numstat, --summary and
    --build-fake-ancestor only read the patch unless --apply is given too, and
    --cached writes the index alone. -p and -C take a value, in the cluster or
    the next word. It stops at the next git word, so a command of many git
    words is read in one pass."""
    state, patches, index, dashdash = {}, [], start, False
    while index < len(args):
        arg = args[index]
        index += 1
        if arg == "git" or arg.endswith("/git"):
            break
        if dashdash or arg == "-" or not arg.startswith("-"):
            patches.append(index - 1)
        elif arg == "--":
            dashdash = True
        elif arg.startswith("--"):
            typed, equals, _value = arg[2:].partition("=")
            options = apply_option(typed)
            for name, on in options:
                state[name] = on
            if not equals and any(on and name in APPLY_VALUES for name, on in options):
                index += 1
        else:
            for at, letter in enumerate(arg[1:]):
                if letter in "pC":
                    index += 1 if at == len(arg) - 2 else 0
                    break
                if letter == "R":
                    state["reverse"] = True
    applying = state.get("apply") or not any(state.get(name) for name in APPLY_READ_ONLY)
    return bool(state.get("reverse")), bool(applying and not state.get("cached")), patches


def file_key(word, where, resolve=True):
    """A file's path as a comparable key, absolute when where is known, or None
    for a stdin name, a device, or a word built from a variable or a
    substitution. Without resolve, a Windows key is not looked up on disk."""
    if not word or word in STDIN_NAMES or "$" in word or "`" in word:
        return None
    path = os.path.expanduser(word)
    if path.startswith("/dev/"):
        return None
    if os.name == "nt" and where:  # resolved as change_dir resolves a folder, drive and all
        path = os.path.join(where, path)  # a Git Bash drive: windows_readings
        return same_file(path) if resolve else path
    if path.startswith("/"):
        return posixpath.normpath(path)
    if where:
        return posixpath.normpath(posixpath.join(where, path))
    return "?/" + posixpath.normpath(path)


def same_file(path):
    """On Windows, one spelling for every spelling of a file: its folder's 8.3 names
    expanded and links followed where it exists, a short-looking name resolved too,
    letter case folded. Each folder is resolved once per check (RESOLVED)."""
    folder, name = os.path.split(os.path.normpath(path))
    if "~" in name:
        folder, name = os.path.join(folder, name), ""
    if folder not in RESOLVED:
        try:
            RESOLVED[folder] = os.path.normcase(os.path.realpath(folder))
        except (OSError, ValueError):
            RESOLVED[folder] = os.path.normcase(folder)
    return os.path.join(RESOLVED[folder], os.path.normcase(name)) if name else RESOLVED[folder]


def subcommand_at(args, start):
    """The index of the subcommand after one git word's global options, or None."""
    index = start
    while index < len(args):
        arg = args[index]
        if arg in ("-C", "-c", "--config-env") or arg in GLOBAL_VALUE_OPTIONS:
            index += 2
        elif arg.startswith("-"):
            index += 1
        else:
            return index
    return None


def argument_roles(words):
    """Classify simple-command words after shell redirects have been separated.

    Unknown interpreter arguments retain conservative command scanning. Known
    prose and search patterns are data; search files and selectors are paths.
    """
    roles = [("unknown", word) for word in words]
    at = 0
    while at < len(words):
        wrapper = posixpath.basename(words[at])
        if ASSIGNMENT.match(words[at]) or (words[at] in LEADING_KEYWORDS
                                          and wrapper not in WRAPPER_VALUES):
            at += 1
        elif wrapper in WRAPPER_VALUES:
            at += 1
            while at < len(words) and words[at].startswith("-"):
                option = words[at]
                takes_value = option in WRAPPER_VALUES[wrapper]
                if not option.startswith("--"):
                    value_at = next((offset for offset, letter in enumerate(option[1:])
                                     if "-" + letter in WRAPPER_VALUES[wrapper]), None)
                    takes_value = value_at == len(option) - 2
                at += 1 + takes_value
                if option == "--":
                    break
        else:
            break
    if at == len(words):
        return roles
    command = posixpath.basename(words[at])
    roles[at] = ("command", words[at])
    at += 1
    if command in ("echo", "printf"):
        roles[at:] = [("data", word) for word in words[at:]]
        return roles
    if command == "git":
        sub = subcommand_at(words, at)
        if sub is None:
            return roles
        command, at = words[sub], sub + 1
        if command != "grep":
            if at < len(words) and words[at] in GIT_DATA_TAILS.get(command, ()):
                roles[at + 1:] = [("data", word) for word in words[at + 1:]]
            short, optional, longs = SPECS.get(command, ("", "", ()))
            literal = GIT_DATA_SHORTS.get(command, "")
            spec = (short + literal, optional, longs + GIT_DATA_OPTIONS)
            for index, (option, value) in parse(words[at:], spec).data.items():
                path = option in ("F", "t") or any(name.startswith(option) for name in (
                    "file", "template", "pathspec-from-file"))
                if path or option in literal or any(name.startswith(option) for name in GIT_DATA_OPTIONS):
                    roles[at + index] = ("path" if path else "data", value)
            return roles
    search = command in ("grep", "rg")
    if not search:
        return roles
    roles[at:] = [("path", word) for word in words[at:]]
    values = {name: "data" for name in (
        "regexp", "exclude", "exclude-dir", "label", "max-count", "after-context",
        "before-context", "context", "binary-files", "directories", "devices")}
    values.update({"file": "path", "include": "path", "exclude-from": "path",
                   "ignore-file": "path", "glob": "glob", "iglob": "glob"})
    shorts = "efmABCdDg"
    if command == "rg":
        shorts += "tTEjrM"
        values.update({name: "data" for name in (
            "type", "type-not", "type-add", "encoding", "threads", "replace", "max-columns",
            "max-depth", "max-filesize", "sort", "sortr")})
        values["pre"] = "path"
    pattern = command == "rg" and "--files" in words[at:]
    options = True
    while at < len(words):
        word, value_at, kind, name = words[at], at, None, ""
        if options and word == "--":
            options = False
        elif options and word.startswith("--"):
            name, equals, value = word[2:].partition("=")
            kind = values.get(name)
            if kind and not equals:
                at += 1
                value_at = at
                value = words[at] if at < len(words) else ""
        elif options and word.startswith("-") and word != "-":
            for offset, name in enumerate(word[1:], 2):
                if name in shorts:
                    kind = "path" if name == "f" else "glob" if name == "g" else "data"
                    value = word[offset:]
                    if not value:
                        at += 1
                        value_at = at
                        value = words[at] if at < len(words) else ""
                    break
        elif search and not pattern:
            roles[at], pattern = ("data", word), True
        if kind and value_at < len(words):
            role = ("data" if value.startswith("!") else "path") if kind == "glob" else kind
            roles[value_at] = (role, value)
            pattern |= name in ("regexp", "file", "e", "f")
        at += 1
    return roles


def diff_reading(words, at):
    """(reversed, --output files) of git diff's words from at on. It stops at
    `--` and at the next git word, so a command of many git words is read in
    one pass; -R reverses the diff, in any short cluster (`-pR`)."""
    reverse, outputs, index = False, [], at
    while index < len(words):
        word = words[index]
        if word == "--" or word == "git" or word.endswith("/git"):
            break
        if word.startswith("--output="):
            outputs.append(word[len("--output="):])
        elif word == "--output" and index + 1 < len(words):
            index += 1
            outputs.append(words[index])
        elif word.startswith("-") and not word.startswith("--") and "R" in word:
            reverse = True
        index += 1
    return reverse, outputs


def producers_in(text):
    """Whether each git diff, diff-files or diff-index a shell text runs is
    reversed (blunt: any such git word, in a substitution too)."""
    if "diff" not in text or not GIT_WORD.search(QUOTING.sub("", text)):
        return []
    try:
        commands, _here = simple_commands(shell_tokens(text))
    except ValueError:
        commands = blunt_commands(text)
    flags = []
    for words in commands:
        for index, word in enumerate(words):
            if GIT_WORD.search(word):
                at = subcommand_at(words, index + 1)
                if at is not None and words[at] in DIFF_PRODUCERS:
                    flags.append(diff_reading(words, at + 1)[0])
    return flags


class Scan(object):
    """What one check has seen across every text it reads: each
    file a working diff was written to, by key, with whether that diff was
    reversed, and each file an apply to the working tree reads, with whether
    that apply reverses. A file read is judged once the whole command is read
    (late_hit), so the order in which texts are read does not matter."""

    def __init__(self):
        self.diff_files = {}
        self.reads = {}
        self.pathspec_files = set()
        self.changed_files = set()
        self.command_count = 0
        self.uncertain_shell = False

    def wrote(self, key, flags):
        self.diff_files.setdefault(key, set()).update(flags)
        self.changed_files.add(os.path.realpath(key))

    def read(self, keys, reverse):
        for key in keys:
            if key:
                self.reads.setdefault(key, set()).add(reverse)

    def late_hit(self):
        if self.pathspec_files and (self.command_count != 1 or self.uncertain_shell):
            return deny("pathspec file in an unvalidated shell context",
                        "cannot validate the list across shell composition, expansions or runtime "
                        "configuration. Run plain Git staging/removal in a separate tool call, "
                        "using -C to select its directory.")
        if self.pathspec_files & self.changed_files:
            return deny("pathspec file changed in command", "cannot validate the paths Git will read "
                        "after this command overwrites the pathspec file.")
        for key, reverses in self.reads.items():
            flags = self.diff_files.get(key)
            if flags and (any(reverses) or any(flags)):
                return deny(*REVERSED_WORKING_DIFF)
        return None


class Read(object):
    """One shell text as analyze reads it: its commands and their
    Shapes, which of them run git diff, by id, with whether the diff is
    reversed (-1: a diff piped into the whole text from outside it), its
    here-document lines, and whether it was read bluntly, as one command."""

    def __init__(self, commands, shapes, body, blunt, scan):
        self.commands, self.shapes, self.body = commands, shapes, body
        self.blunt, self.scan = blunt, scan
        self.producers = {}
        self.body_found = None
        self.stage_found = {}
        self.stage_read = set()

    def sub_flags(self, ids):
        return [self.producers[ident] for ident in ids if ident in self.producers]

    def stage_flags(self, stage):
        """Whether each git diff upstream of a Stage, however far, is reversed.
        A stage's commands all come before any command it feeds, so its answer
        is final when first asked, and each stage is walked once."""
        chain = []
        while stage is not None and id(stage) not in self.stage_found:
            chain.append(stage)
            stage = stage.up
        flags = frozenset() if stage is None else self.stage_found[id(stage)]
        for stage in reversed(chain):
            flags = flags | frozenset(self.sub_flags(stage.ids))
            self.stage_found[id(stage)] = flags
        return flags

    def stdin_flags(self, ident):
        """Whether each git diff that feeds command ident's stdin is reversed:
        through a pipe, however nested, a here-string, a here-document or a
        process substitution."""
        shape = self.shapes[ident]
        flags = []
        for kind, value in shape.ins:
            if kind == "here":
                flags.extend(producers_in(value))
            elif kind == "heredoc":
                if self.body_found is None:
                    self.body_found = [flag for line in self.body for flag in producers_in(line)]
                flags.extend(self.body_found)
            elif kind == "sub":
                flags.extend(self.sub_flags(shape.subs.get(value, ("", ()))[1]))
        if not shape.ins:
            flags.extend(self.stage_flags(shape.up))
        if self.blunt:
            flags.extend(self.producers.values())
        return flags

    def stdin_reads(self, ident, where, reverse):
        """Note, for Scan.late_hit, the files command ident's stdin comes from: a
        redirected file, or a word or a redirected file of a command upstream
        (`cat f | ...`). Each stage is walked once per directory and direction,
        so a long pipeline of applies stays linear."""
        shape = self.shapes[ident]
        if shape.ins:
            self.scan.read((file_key(value, where) for kind, value in shape.ins
                            if kind == "file"), reverse)
            return
        stage = shape.up
        while stage is not None and (id(stage), where, reverse) not in self.stage_read:
            self.stage_read.add((id(stage), where, reverse))
            for up in stage.ids:
                if up >= 0 and up not in self.producers:
                    self.scan.read((file_key(word, where) for word in self.commands[up][1:]),
                                   reverse)
                    self.scan.read((file_key(value, where) for kind, value
                                    in self.shapes[up].ins if kind == "file"), reverse)
            stage = stage.up

    def produced(self, ident, words, at, where):
        """Command ident runs git diff with the words from at on: note whether it
        is reversed, and the file --output writes (relative to where, after -C)."""
        reverse, outputs = diff_reading(words, at)
        self.producers[ident] = self.producers.get(ident, False) or reverse
        for path in outputs:
            key = file_key(path, where)
            if key:
                self.scan.wrote(key, (reverse,))

    def wrote_files(self, ident, words, where):
        """Note the files command ident writes a working diff to: its output
        redirections when it runs git diff, or reads one through a pipe, a
        here-string or a process substitution, and then tee's files too."""
        shape = self.shapes[ident]
        targets = list(shape.outs)
        if words and posixpath.basename(words[0]) == "tee":
            targets.extend(word for word in words[1:] if not word.startswith("-"))
        self.scan.changed_files.update(os.path.realpath(key) for key in
                                       (file_key(target, where) for target in targets) if key)
        flags = self.stdin_flags(ident)
        if ident in self.producers:
            flags.append(self.producers[ident])
        for _kind, ids in shape.subs.values():
            flags.extend(self.sub_flags(ids))
        if not flags:
            return
        for target in targets:
            key = file_key(target, where)
            if key:
                self.scan.wrote(key, flags)


def rule_apply(args, start, where, seen):
    """git apply that reverses the working diff made in the same command, which
    reverts every uncommitted change it holds: -R or --reverse
    on git diff's output, or a plain apply of git diff -R's. The patch words
    (from args[start] on) and stdin (a pipe, however nested, a here-string or
    here-document, or a process substitution) are followed back to git diff,
    diff-files or diff-index, and a patch file, or a file stdin comes from, is
    judged once the whole command is read, against the files a working diff
    was written to (a redirection, tee or --output). --check and --stat only
    read the patch, and --cached writes the index alone, so they stay open.
    Documented limit: an input this cannot trace (a variable, a file an
    earlier call wrote, a copied file) is allowed. seen is analyze's record of
    this git word."""
    if seen is None:
        return None
    reverse, worktree, patches = apply_reading(args, start)
    if not worktree:
        return None
    read, ident = seen["read"], seen["ident"]
    shape = read.shapes[ident]
    flags, reads, stdin = [], [], not patches
    for position in patches:
        word = args[position]
        sub = shape.subs.get(position)
        if word in STDIN_NAMES:
            stdin = True
        elif sub is not None:
            if sub[0] == "<(":
                flags.extend(read.sub_flags(sub[1]))
        else:
            reads.append(file_key(word, where))
    if stdin:
        flags.extend(read.stdin_flags(ident))
        read.stdin_reads(ident, seen["shell_where"], reverse)
    elif read.blunt:  # read as one command, the words after apply may be others
        flags.extend(read.producers.values())
    read.scan.read(reads, reverse)
    return deny(*REVERSED_WORKING_DIFF) if flags and (reverse or any(flags)) else None


RULES = {
    "reset": rule_reset,
    "read-tree": rule_read_tree,
    "rm": rule_rm,
    "clean": rule_clean,
    "checkout": rule_checkout,
    "checkout-index": rule_checkout_index,
    "restore": rule_restore,
    "switch": rule_switch,
    "branch": rule_branch,
    "push": rule_push,
    "add": rule_add,
    "stage": rule_add,  # git's own synonym for add
    "commit": rule_commit,
    "config": rule_config,
    "merge": rule_merge,
    "cherry-pick": sequencer_rule("cherry-pick"),
    "revert": sequencer_rule("revert"),
    "rebase": sequencer_rule("rebase"),
    "am": sequencer_rule("am"),
    "stash": rule_stash,
    "reflog": rule_reflog,
    "worktree": rule_worktree,
    "update-ref": rule_update_ref,
    "fetch": fetch_rule("fetch"),
    "pull": fetch_rule("pull"),
    "remote": rule_remote,
}


def config_source(word):
    """"file" or "command" when an assignment word makes git read config this
    call does not show (see CONFIG_SOURCE_PREFIXES), else None."""
    if not word.startswith(CONFIG_SOURCE_PREFIXES):
        return None
    name, equals, value = word.partition("=")
    if not equals:
        return None
    if name in CONFIG_FILE_NAMES:
        return None if value in EMPTY_CONFIG_FILES else "file"
    if name in CONFIG_DIR_NAMES:
        return "file"
    if name == "GIT_CONFIG_PARAMETERS":
        return "command"
    if CONFIG_KEY_NAME.fullmatch(name) and (not value or "$" in value or "`" in value):
        return "command"
    return None


def declared_sources(commands):
    """The config sources simple commands set for every command after them: a
    command made only of assignments (HOME is exported already, so assigning
    it is enough), or export, declare, typeset, local or readonly, after any
    leading keyword (`then export HOME=/x`)."""
    found = set()
    for words in commands:
        at = 0
        while at < len(words) and words[at] in LEADING_KEYWORDS:
            at += 1
        rest = words[at:]
        if rest and (rest[0] in DECLARERS or all(ASSIGNMENT.match(word) for word in rest)):
            found.update(kind for kind in map(config_source, rest) if kind)
    return frozenset(found)


def declared_in_lines(lines):
    """declared_sources over here-document lines, each read on its own, so an
    export on one line reaches a git command on a later one."""
    found = set()
    for line in lines:
        if CONFIG_SOURCE_LINE.search(line):
            try:
                commands, _here = simple_commands(shell_tokens(line))
            except ValueError:
                commands = blunt_commands(line)
            found.update(declared_sources(commands))
    return frozenset(found)


def judge(args, start, where, sources=frozenset(), seen=None):
    """Deny for the words from args[start] on (the words after one git word), or
    None: global options first, then the subcommand's rule, then the config
    sources in effect ("command" denies any subcommand, "file" a clean, a push,
    a fetch or a pull). It takes an index, not a slice, so a command holding
    many git words costs no copy per word (a 180 KB message of repeated
    `git word` took about 2 s with a copy per word). seen, when given, is the caller's
    record of this git word: judge notes the subcommand, where its arguments
    start and the directory after -C, and an apply reads the rest (see
    rule_apply)."""
    index = start
    literal, noglob, runtime_config = False, False, False
    while index < len(args):
        arg = args[index]
        if arg == "-C":
            if index + 1 < len(args):
                where = change_dir(where, args[index + 1])
            index += 2
        elif arg in ("-c", "--config-env"):
            runtime_config = True
            if index + 1 < len(args):
                hit = config_override(args[index + 1], from_env=arg == "--config-env")
                if hit:
                    return hit
            index += 2
        elif arg.startswith("-c") and not arg.startswith("--"):
            runtime_config = True
            hit = config_override(arg[2:])
            if hit:
                return hit
            index += 1
        elif arg in ("--literal-pathspecs", "--no-literal-pathspecs"):
            literal = arg == "--literal-pathspecs"
            index += 1
        elif arg in ("--noglob-pathspecs", "--no-noglob-pathspecs"):
            noglob = arg == "--noglob-pathspecs"
            index += 1
        elif arg.startswith("--config-env="):
            runtime_config = True
            hit = config_override(arg.split("=", 1)[1], from_env=True)
            if hit:
                return hit
            index += 1
        elif arg in GLOBAL_VALUE_OPTIONS:
            if arg == "--git-dir":
                sources = sources | {"file"}
            index += 2
        elif arg.startswith("-"):
            runtime_config |= arg in ("-p", "--paginate")
            if arg.startswith("--git-dir="):
                sources = sources | {"file"}
            index += 1
        else:
            break
    if index >= len(args):
        return None
    sub = args[index]
    if seen is not None:
        seen["read"].scan.uncertain_shell |= runtime_config
        seen["sub"], seen["at"], seen["where"] = sub, index + 1, where
        if sub in ("add", "stage", "rm"):
            for source in parse(args[index + 1:], SPECS["add" if sub == "stage" else sub]).value_of(
                    "pathspec-from-file"):
                key = file_key(source, where)
                if key:
                    seen["read"].scan.pathspec_files.add(os.path.realpath(key))
    if sub == "apply":
        hit = rule_apply(args, index + 1, where, seen)
    else:
        rule = RULES.get(sub)
        if sub in ("add", "stage", "rm", "commit"):
            hit = rule(args[index + 1:], where, "literal" if literal else "noglob" if noglob else "")
        else:
            hit = rule(args[index + 1:], where) if rule else None
    if hit or not sources:
        return hit
    if "command" in sources:
        return deny(*HIDDEN_COMMAND_CONFIG)
    if sub == "clean":
        return deny(*HIDDEN_FILE_CLEAN)
    if sub in ("fetch", "pull"):
        return deny(*HIDDEN_FILE_FETCH)
    return deny(*HIDDEN_FILE_PUSH) if sub == "push" else None


def lift_heredocs(text, bodies=None):
    """(text, body lines): every here-document body lifted out of the text. A body
    is data unless a shell reads it (`bash <<EOF`), so each line is still read as
    a command, bluntly, by the caller."""
    kept, body, waiting = [], [], []
    for line in text.split("\n"):
        if waiting:
            strip, word, lines = waiting[0]
            if (line.lstrip("\t") if strip else line) == word:
                waiting.pop(0)
            else:
                body.append(line)
                lines.append(line)
            continue
        kept.append(line)
        waiting = [(bool(dash), word, []) for dash, _quote, word in HEREDOC.findall(line)]
        if bodies is not None:
            for _strip, word, lines in waiting:
                bodies.setdefault(word, []).append(lines)
    return "\n".join(kept), body


def shell_tokens(text):
    """Words and operator runs after quote/comment normalization; newlines separate
    commands, and file-descriptor numbers are dropped from redirections."""
    text = normalize_shell_quotes(text)
    if text is None:
        raise ValueError("Malformed dollar quoting")
    text = text.replace("\n", ";")
    text = re.sub(r"'[^']*'|\"(?:[^\"\\]|\\.)*\"|\\.|`",
                  lambda found: " ` " if found.group(0) == "`" else found.group(0),
                  text, flags=re.DOTALL)
    text = re.sub(r"(^|[\s;&|()])\d+(?=[<>])", r"\1", text)
    return shell_words(text, SHELL_PUNCTUATION, expansions=True)


def split_ops(token):
    found = []
    at = 0
    while at < len(token):
        op = next((op for op in OPS if token.startswith(op, at)), token[at])
        found.append(op)
        at += len(op)
    return found


OUTPUT_REDIRECTS = frozenset((">", ">>", ">|", "&>", "&>>", ">&"))
STDIN_REDIRECTS = frozenset(("<", "<>", "<&"))
PIPES = frozenset(("|", "|&"))


class Stage(object):
    """One stage of a pipeline: the ids of every command in it,
    however nested, and the Stage whose output feeds it (None when nothing
    does). A chain of stages is linear in the size of the text, however long
    the pipeline. OUTSIDE stands for a pipe into a whole text from the command
    that holds it."""

    __slots__ = ("ids", "up")

    def __init__(self, ids, up):
        self.ids = ids
        self.up = up


OUTSIDE = Stage([-1], None)


class Shape(object):
    """How one simple command is wired to the rest of its text.
    up: the Stage whose output reaches its stdin through a pipe, however
    nested, or None; outs: its output redirection targets; ins: its stdin
    redirections, as ("file", word), ("here", text), ("heredoc", delimiter) or
    ("sub", word index); subs: for each substitution placeholder in its words,
    by word index, the kind ("$(", "<(", ">(" or "`") and the ids of the
    commands inside it."""

    __slots__ = ("up", "outs", "ins", "subs")

    def __init__(self, up):
        self.up = up
        self.outs = []
        self.ins = []
        self.subs = {}


def shell_commands(tokens, inherited=None):
    """(commands, here-strings, shapes). Simple commands as word lists, split at
    operators outside quotes, empty ones kept so that a command's id is its
    index; parentheses and backticks nest, and a substitution leaves the word
    `$(` in the command that holds it. A redirection's target is dropped from
    the words, and a here-string is kept apart too, since a shell can read it
    as commands. Each command has a Shape: pipes, groups ({ } and ( )) and
    substitutions are followed, so a command a pipe feeds, however nested,
    reaches every command upstream of it. inherited is the Stage that feeds
    the whole text, or None."""
    done, shapes, here, frames, words, target = [], [], [], [], [], None
    shape = Shape(inherited)
    # Each open group: [Stage it inherits, ids in its current pipeline stage,
    # every id inside it, what opened it].
    groups = [[inherited, [], [], ""]]
    closed, stdin_sub = None, False

    def finish(words, shape):
        done.append(words)
        shapes.append(shape)
        groups[-1][1].append(len(done) - 1)
        groups[-1][2].append(len(done) - 1)

    def close_group():
        group = groups.pop()
        groups[-1][1].extend(group[2])
        groups[-1][2].extend(group[2])
        return group

    for token_index, token in enumerate(tokens):
        spend()
        syntax = getattr(token, "syntax", True)
        if syntax and token and set(token) <= PUNCT:
            pieces = [(True, op) for op in split_ops(token)]
        else:
            pieces = [(syntax and token in ("{", "}"), token)]
        for is_op, piece in pieces:
            if len(groups) > 256:
                raise TooLarge(TOO_LARGE)
            if target and not is_op and (piece != "`" or not syntax):
                if (piece.endswith("$") and token_index + 1 < len(tokens)
                        and getattr(tokens[token_index + 1], "syntax", True)
                        and tokens[token_index + 1].startswith("(")):
                    words.append(piece)
                    continue
                if target == "<<<":
                    here.append(piece)
                    shape.ins.append(("here", piece))
                elif target in ("<<", "<<-"):
                    shape.ins.append(("heredoc", piece))
                elif target in STDIN_REDIRECTS:
                    shape.ins.append(("file", piece))
                elif target in OUTPUT_REDIRECTS and not (
                        target == ">&" and (piece.isdigit() or piece == "-")):
                    shape.outs.append(piece)
                    for ident in (closed if closed and not words else ()):
                        shapes[ident].outs.append(piece)  # `(...) > f`, `{ ...; } > f`
                target, stdin_sub = None, False
            elif piece == "`" and not is_op and syntax:
                if frames and frames[-1][1] == "`":
                    finish(words, shape)
                    words, _kind, shape, sub = frames.pop()
                    shape.subs[sub[0]] = (sub[1], close_group()[2])
                else:
                    words.append("$(")
                    kind = "redirect" if target else "`"
                    if target in STDIN_REDIRECTS:
                        shape.ins.append(("sub", len(words) - 1))
                    target = None
                    frames.append((words, "`", shape, (len(words) - 1, kind)))
                    groups.append([None, [], [], "`"])
                    words, shape = [], Shape(None)
                closed = None
            elif not is_op:
                words.append(piece)
                closed = None
            elif piece in REDIRECTS:
                stdin_sub = target == "<" and piece == "<"  # `< <(...)`
                target = piece
            elif piece == "(":
                if target or (words and words[-1].endswith("$")):
                    if words and words[-1].endswith("$"):
                        words[-1] = words[-1][:-1] + "$("
                        kind = "redirect" if target else "$("
                        if target in STDIN_REDIRECTS:
                            shape.ins.append(("sub", len(words) - 1))
                    else:
                        words.append("$(")
                        kind = "<(" if target.startswith("<") else ">("
                        if stdin_sub and kind == "<(":
                            shape.ins.append(("sub", len(words) - 1))
                    target = None
                    frames.append((words, "(", shape, (len(words) - 1, kind)))
                    # What a command writes into >(...) is that inner command's
                    # stdin, so it inherits the writer's upstream (tee >(...)).
                    inner = shape.up if kind == ">(" else None
                    groups.append([inner, [], [], kind])
                    words, shape = [], Shape(inner)
                else:
                    frames.append((words, "(", shape, None))
                    groups.append([shape.up, [], [], "("])
                    words, shape = [], Shape(shape.up)
                closed, stdin_sub = None, False
            elif piece == ")" and frames and frames[-1][1] == "(":
                finish(words, shape)
                words, _kind, shape, sub = frames.pop()
                group = close_group()
                if sub is None:
                    closed = group[2]
                else:
                    shape.subs[sub[0]] = (sub[1], group[2])
                    closed = None
            else:  # a separator, a brace, or the ) that ends a case pattern
                finish(words, shape)
                words, group, closed = [], groups[-1], None
                if piece in PIPES:
                    shape = Shape(Stage(group[1], shape.up))
                    group[1] = []
                elif piece == "{":
                    groups.append([shape.up, [], [], "{"])
                    shape = Shape(shape.up)
                elif piece == "}" and group[3] == "{":
                    group = close_group()
                    closed, shape = group[2], Shape(group[0])
                else:
                    group[1] = []
                    shape = Shape(group[0])
    finish(words, shape)
    for saved, _kind, saved_shape, _sub in reversed(frames):  # unclosed: still read
        finish(saved, saved_shape)
    return done, here, shapes


def simple_commands(tokens):
    """(commands, here-strings): shell_commands' non-empty commands."""
    commands, here, _shapes = shell_commands(tokens)
    return [words for words in commands if words], here


def command_substitutions(word):
    """Commands executed by a word, excluding its literal quoted fragments."""
    expanding = getattr(word, "expanding", "")
    if "$(" not in expanding and "`" not in expanding:
        return []
    inner, _here, shapes = shell_commands(shell_tokens(expanding))
    ids = {at for shape in shapes for _kind, held in shape.subs.values() for at in held}
    return [(inner[at], shapes[at], inner) for at in sorted(ids)]


def blunt_commands(text):
    """Text that does not parse as shell, read as one list of words: split on
    blanks and operator characters, quote characters dropped."""
    words = [QUOTING.sub("", word) for word in re.split(r"[\s;&|()<>`]+", text)]
    return [[word for word in words if word]]


def track_cd(words, where):
    if not words or words[0] not in ("cd", "pushd"):
        return where
    targets = [word for word in words[1:] if not word.startswith("-") or word == "-"]
    return change_dir(where, targets[0] if targets else "~")


class TooLarge(Exception):
    """The command takes longer to check than a hook may run: deny, not a match."""


_BUDGET = {}


def spend():
    """Stop once the check has run past its time budget (see check_git_command)."""
    deadline = _BUDGET.get("deadline")
    if deadline is not None and time.monotonic() > deadline:
        raise TooLarge()


def analyze(text, where, depth, sources=frozenset(), scan=None, outside=None):
    """Deny for one shell text, or None, after every git invocation in it and in
    everything nested in it (substitutions, here-documents, here-strings, quoted
    words that read as git commands) is judged. sources are the config sources
    (see config_source) set around this text; the text's own assignment-only
    and export-style commands, and its here-documents' lines, add theirs, and
    an assignment before a git word in its own command adds to that one. scan
    is the whole check's Scan (see rule_apply); outside, when not None, says a
    git diff is piped into this whole text from the command that holds it (a
    quoted word such as `bash -c '...'`), and whether it is reversed."""
    if depth > MAX_DEPTH:
        return fail_closed("the command nests too deep to check")
    text = normalize_shell_quotes(text)
    if text is None:
        return fail_closed("malformed shell quoting")
    if not GIT_WORD.search(QUOTING.sub("", text)):
        return None
    spend()
    scan = Scan() if scan is None else scan
    inherited = None if outside is None else OUTSIDE
    text, body = lift_heredocs(text)
    try:
        tokens = shell_tokens(text)
        commands, here, shapes = shell_commands(tokens, inherited)
        blunt = False
    except ValueError:
        tokens = []
        commands, here, shapes, blunt = blunt_commands(text), [], [Shape(inherited)], True
    scan.uncertain_shell |= (blunt or bool(body) or bool(here) or any(shape.subs for shape in shapes)
                             or any("$" in getattr(word, "expanding", "")
                                    or "`" in getattr(word, "expanding", "") for word in tokens))
    read = Read(commands, shapes, body, blunt, scan)
    if outside is not None:
        read.producers[-1] = outside
    nested = [(line, None) for line in body] + [(string, None) for string in here]
    for shape in shapes:
        targets = shape.outs + [word for kind, word in shape.ins if kind == "file"]
        for word in targets:
            nested.extend((" ".join(shlex.quote(part) for part in inner), None)
                          for inner, _shape, _commands in command_substitutions(word))
    sources = sources | declared_sources(commands) | declared_in_lines(body)
    for ident, words in enumerate(commands):
        if not words:
            read.wrote_files(ident, words, where)
            continue
        where = track_cd(words, where)
        scan.command_count += 1
        prefix = frozenset()
        seen = {"read": read, "ident": ident, "shell_where": where}
        for index, (word, (role, _value)) in enumerate(zip(words, argument_roles(words))):
            if role in ("data", "path"):
                nested.extend((" ".join(shlex.quote(part) for part in inner), None)
                              for inner, _shape, _commands in command_substitutions(word))
                continue
            if CONFIG_ENV.search(word):
                scan.uncertain_shell = True
                hit = env_config_hit(word)
                if hit:
                    return hit
            kind = config_source(word)
            if kind:
                scan.uncertain_shell = True
                prefix = prefix | {kind}
            if not GIT_WORD.search(word):
                continue
            spend()
            # Config sources apply to git itself (`git`, `/usr/bin/git`), not to
            # every word that contains the name (`scripts/test-git-guard`).
            runs_git = word == "git" or word.endswith("/git")
            seen["sub"] = None
            hit = judge(words, index + 1, where, sources | prefix if runs_git else frozenset(),
                        seen)
            if hit:
                return hit
            if seen["sub"] in DIFF_PRODUCERS:
                read.produced(ident, words, seen["at"], seen["where"])
            if NESTED.search(word):
                flags = read.stdin_flags(ident)
                nested.append((word, any(flags) if flags else None))
        read.wrote_files(ident, words, where)
    for inner, fed in nested:
        hit = analyze(inner, where, depth + 1, sources, scan, fed)
        if hit:
            return hit
    return None


def env_config_hit(command):
    """Deny when GIT_CONFIG_* in the environment names a dangerous key. The value
    sits in another variable, so the key alone decides."""
    if re.search(r"\balias\.", command, re.IGNORECASE):
        return deny("inline alias definition", "inline alias definitions cannot be resolved safely; use the explicit git command.")
    if "hookspath" in command.casefold():
        return deny("core.hooksPath override", HOOKS_WHY)
    if CONFIG_ENV_INCLUDE.search(command):
        return deny("config include override", INCLUDE_WHY)
    if CONFIG_ENV_PUSH.search(command):
        return deny("forced/deleting push", PUSH_CONFIG_WHY)
    if CONFIG_ENV_FETCH.search(command):
        return deny(*FETCH_CONFIG)
    if "clean.requireforce" in command.casefold():
        return deny("forced clean", REQUIRE_FORCE_WHY)
    return None


def current_dir():
    try:
        return os.getcwd()
    except OSError:
        return None


# A word that starts like a Windows path: a drive with a backslash (C:\x, which
# bash reads unquoted as C:x but a native shell keeps), or a Git Bash drive
# (/c/x and /cygdrive/c/x name C:/x there).
WINDOWS_PATH_WORD = re.compile(r"(?:^|(?<=[\s;&|()<>=]))(?:[A-Za-z]:\\|/(?:cygdrive/)?[A-Za-z]"
                               r"(?=[/\s;&|()<>]|$))[^\s'\"`$;&|()<>]*")
GIT_BASH_DRIVE = re.compile(r"^/(?:cygdrive/)?([A-Za-z])(?:/|$)")
# A Git Bash drive at the start of a word, quoted or not, and `~` at the start of one.
GIT_BASH_PREFIX = re.compile(r"(?:^|(?<=[\s;&|()<>='\"]))/(?:cygdrive/)?([A-Za-z])"
                             r"(?:/|(?=[\s;&|()<>'\"]|$))")
HOME_WORD = re.compile(r"(?:^|(?<=[\s;&|()<>=]))~(?=[/\s;&|()<>]|$)")
WORD_PART = _word_patterns(";")[0]  # one plain run, quoted part or escape of a shell word


def git_bash_drives(text):
    """text with each word whose value, as the shell reads it, starts with a Git Bash drive
    read as that drive, however the prefix is quoted or escaped (/\\c/x, '/'c/x, /"c"/x); and
    each Git Bash drive that starts a word inside quotes, as an inner script's words do."""
    def word(found):
        raw = found.group(0)
        try:
            value = shell_words(raw, ";")  # a source word holds no unquoted ;
        except ValueError:
            return raw
        drive = GIT_BASH_DRIVE.match(value[0]) if len(value) == 1 else None
        skip, rest = drive.end() if drive else 0, ""
        for piece in WORD_PART.finditer(raw) if drive else ():
            inner = piece.lastindex  # the prefix's characters are its value's, one for one
            if skip < len(piece.group(inner)):  # keep the rest, an opened quote and all
                opening = raw[piece.start():piece.start(inner)] if skip else ""
                rest = opening + raw[piece.start() + len(opening) + skip:]
                break
            skip -= len(piece.group(inner))
        return drive.group(1).upper() + ":/" + rest if drive else raw
    return GIT_BASH_PREFIX.sub(lambda found: found.group(1).upper() + ":/",
                               SHELL_SOURCE_WORD.sub(word, text))


def windows_readings(command):
    """On Windows, the command read again as that system reads it: each Windows
    path word quoted; each Git Bash drive that starts a word, quoted, escaped or
    not, as a drive; and `~` from HOME, as Git Bash reads it, where that is not
    the user profile Python reads it from; then all of them together, `~` first.
    A reading that changes nothing or cannot be parsed is dropped. Each is judged
    after the command itself, so they only add denials."""
    if os.name != "nt":
        return []
    home = os.environ.get("HOME")
    steps = [lambda text: WINDOWS_PATH_WORD.sub(
        lambda found: "'" + GIT_BASH_DRIVE.sub(r"\1:/", found.group(0)) + "'", text),
        git_bash_drives]
    if home and os.path.normcase(home) != os.path.normcase(os.path.expanduser("~")):
        steps.append(lambda text: HOME_WORD.sub(lambda _found: shlex.quote(home), text))
    readings, together = [step(command) for step in steps], command
    for step in reversed(steps):
        together = step(together)
    readings.append(together)
    kept = []
    for reading in readings:
        if reading == command or reading in kept:
            continue
        try:
            shell_tokens(reading)
        except ValueError:
            continue
        kept.append(reading)
    return kept


def check_git_command(command, cwd=None):
    """Return GuardDeny if command hits a denied git class, else None.

    cwd is where a checkout's lone path argument is looked up (default: this
    process's working directory). A check that runs past TIME_BUDGET_SECONDS
    stops and fails closed, because a hook the host stops at its 10 s timeout
    has denied nothing."""
    if not isinstance(command, str):
        return None
    _BUDGET["deadline"] = time.monotonic() + TIME_BUDGET_SECONDS
    RESOLVED.clear()
    try:
        where = cwd if cwd else current_dir()
        for text in [command] + windows_readings(command):
            # A patch file is judged against the files a working diff went to once
            # every text in the command is read (see rule_apply).
            scan = Scan()
            try:  # analyze reads text it cannot split bluntly; the sinks need the words
                sinks = code_sink_texts(text, where)[0]
            except ValueError:
                try:  # only a command that cannot be split into words is named so
                    shell_tokens(lift_heredocs(text)[0])
                except ValueError:
                    return fail_closed("command could not be parsed")
                raise
            for candidate in sinks:
                for reading in [candidate] + windows_readings(candidate):  # an inner script's too
                    hit = analyze(reading, where, 0, scan=scan)
                    if hit:
                        return hit
            hit = analyze(text, where, 0, scan=scan) or scan.late_hit()
            if hit:
                return hit
        return None
    except TooLarge:
        return fail_closed(TOO_LARGE)
    except Exception:
        return fail_closed("internal error")
    finally:
        _BUDGET.pop("deadline", None)


# Patch-shaped surfaces carry file CONTENT in tool_input.command (Codex
# apply_patch), so the git rules must not read it as a command line.
PATCH_TOOLS = {"apply_patch"}


def evaluate_git_envelope(data):
    """Evaluate a PreToolUse envelope; return GuardDeny or None.

    Fails closed on a non-object envelope, a missing or non-object tool input,
    and a command that is neither a string nor a list of strings. An argv list
    is joined as quoted shell words. A call with no command field has nothing to
    run and is allowed. Patch-shaped tool names are exempt. The envelope's cwd,
    when it has one, is where a checkout's path argument is looked up.
    """
    if not isinstance(data, dict):
        return fail_closed("hook input is not a JSON object")
    tool_name, tool_input = envelope_tool(data)
    if tool_input is None:
        return fail_closed("missing or non-object tool input")
    if tool_name.strip().lower() in PATCH_TOOLS:
        return None
    cmd = tool_input.get("command")
    if cmd is None:
        return None
    if isinstance(cmd, (list, tuple)):
        if not all(isinstance(item, str) for item in cmd):
            return fail_closed("argv command has a non-string member")
        cmd = " ".join(shlex.quote(item) for item in cmd)
    elif not isinstance(cmd, str):
        return fail_closed("command is not a string")
    cwd = data.get("cwd")
    return check_git_command(cmd, cwd if isinstance(cwd, str) and cwd else None)


def deny_payload_for(deny_result):
    return pretooluse_deny_payload(deny_result.reason)
