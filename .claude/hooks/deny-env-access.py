#!/usr/bin/env python3
"""PreToolUse adapter for the shared env-file guard.

Rules, shell parsing and evaluation budgets live in scripts/lib/agent_guards.
Startup hardening runs before imports; library failures deny with a neutral reason.
"""
# --- boot: the same lines in each guard and agent entry script (scripts/test-git-guard) ---
# A pipe planted as a module's cached bytecode in an in-tree __pycache__ hangs every import of that
# module, so a guard hook runs into its host's timeout and denies nothing. With only modules Python
# has already loaded (a shared helper would be read through that same cache), the cache moves to a
# private folder or nowhere, this script's folder leaves sys.path, and a repo package loads by path,
# so nothing planted in the clone stands in for a standard module.
import os
import stat
import sys


def _boot_cache():
    """~/.cache/operator-os/pycache ($XDG_CACHE_HOME when set and absolute), made 0700 and used
    only as a real folder of this user's own. Anything else, a link included, turns the cache off:
    the null device by its absolute name, which holds no file whatever the working folder, so each
    import compiles from source. Silent, since what these scripts print is their answer."""
    # POSIX ownership bits cannot authenticate a Windows cache directory. There os.devnull is the
    # relative name nul, which would read bytecode from a folder named nul beside the caller.
    if os.name == "nt":
        sys.dont_write_bytecode = True
        return os.path.abspath(os.devnull)
    base = os.environ.get("XDG_CACHE_HOME", "")
    base = base if os.path.isabs(base) else os.path.join(os.path.expanduser("~"), ".cache")
    folder = os.path.join(base, "operator-os", "pycache")
    try:
        if not os.path.isabs(folder):  # no home folder to name: never one relative to the cwd
            raise OSError("no home folder")
        os.makedirs(folder, mode=0o700, exist_ok=True)
        info = os.lstat(folder)
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid():
            raise OSError("not a folder of this user's own")
        os.chmod(folder, 0o700)
    except OSError:
        sys.dont_write_bytecode = True
        return os.devnull
    return folder


def _boot_package(folder):
    """The repo package in `folder`, loaded from there by path and never looked up on sys.path."""
    name = os.path.basename(folder)
    if name not in sys.modules:  # a test may have loaded it already
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            name, os.path.join(folder, "__init__.py"), submodule_search_locations=[folder])
        sys.modules[name] = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(sys.modules[name])
        except BaseException:
            del sys.modules[name]
            raise
    return sys.modules[name]


def _boot_keeps(entry, own):
    """Whether an import path entry stays: one that resolves to a folder other than `own`. An
    entry that cannot be resolved, such as a relative one once the working folder is gone, is
    dropped, so the filter never raises before the script's own failure path can answer."""
    try:
        return os.path.realpath(entry or os.curdir) != own
    except (OSError, ValueError):
        return False


if __name__ == "__main__":  # a test that loads this file keeps its own cache and path
    sys.pycache_prefix = _boot_cache()
    _BOOT_OWN = os.path.dirname(os.path.realpath(__file__))  # Python put this folder first
    sys.path[:] = [entry for entry in sys.path if _boot_keeps(entry, _BOOT_OWN)]
# --- end boot ---

import json  # noqa: E402

_HOOK_DIR = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.abspath(os.path.join(_HOOK_DIR, "..", ".."))

# Same wording as agent_guards.env.FAIL_CLOSED_REASON, held here so it still
# prints when the library itself cannot load.
FAIL_CLOSED_REASON = (
    "Blocked by the .env access guard, which failed closed: it could not "
    "confirm the tool call is safe, so it denied WITHOUT matching a protected "
    "path. This is not a detected .env access."
)


def fail_closed(detail):
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": "%s [%s, failing closed]" % (
            FAIL_CLOSED_REASON, detail),
    }}))
    raise SystemExit(0)


try:
    _boot_package(os.path.join(_ROOT, "scripts", "lib", "agent_guards"))
    from agent_guards.common import pretooluse_deny_payload
    from agent_guards.bounded import evaluate
except Exception:
    fail_closed("guard library failed to load")

try:
    # utf-8-sig with strict errors is strict UTF-8 that also drops ONE leading byte-order
    # mark, which a Windows PowerShell pipe puts before hook input.
    data = json.loads(sys.stdin.buffer.read().decode("utf-8-sig", errors="strict"))
except Exception:
    fail_closed("malformed hook input")

try:
    deny = evaluate("evaluate_env_envelope", data, project_root=_ROOT)
except Exception:
    fail_closed("internal error")
if deny:
    print(json.dumps(pretooluse_deny_payload(deny.reason)))
raise SystemExit(0)
