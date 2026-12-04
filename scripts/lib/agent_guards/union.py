"""Legacy-first union of the old checks (legacy_git, legacy_env) and the bounded
command parser (git, env): the old check's deny is returned with its own text,
the parser runs only when it allows, and an expiry or error refuses."""
import json
import os
import signal
import subprocess
import sys
import time
from contextlib import contextmanager
from pathlib import Path

from . import env, git, legacy_env, legacy_git
from .common import GuardDeny, envelope_tool

PORT_TIMEOUT_SECONDS = 7.0
GIT_FAILURE_REASON = (
    "Blocked by the destructive-git guard, which failed closed: it could not "
    "confirm the tool call is safe, so it denied WITHOUT matching a denied git "
    "command."
)


class EvaluationExpired(BaseException):
    """Escape the parser's internal Exception handlers when wall time expires."""


def _expired(_signum, _frame):
    raise EvaluationExpired()


@contextmanager
def port_deadline():
    """Interrupt union evaluation on the main thread and restore the caller's timer."""
    handler = signal.getsignal(signal.SIGALRM)
    previous, interval = signal.getitimer(signal.ITIMER_REAL)
    started = time.monotonic()
    signal.signal(signal.SIGALRM, _expired)
    try:
        limit = min(PORT_TIMEOUT_SECONDS, previous) if previous else PORT_TIMEOUT_SECONDS
        signal.setitimer(signal.ITIMER_REAL, limit)
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, handler)
        if previous:
            signal.setitimer(signal.ITIMER_REAL,
                             max(0.000001, previous - (time.monotonic() - started)), interval)


def _union(legacy, port, name, failure_reason, legacy_arity=None):
    def evaluate(*args, **kwargs):
        try:
            if name in ("check_git_command", "check_env_command"):
                command = args[0] if args else kwargs.get("command")
            else:
                if name == "check_env_tool":
                    tool_name = args[0] if args else kwargs.get("tool_name")
                    tool_input = args[1] if len(args) > 1 else kwargs.get("tool_input")
                else:
                    data = args[0] if args else kwargs.get("data")
                    tool_name, tool_input = envelope_tool(data) if isinstance(data, dict) else ("", None)
                command = (tool_input.get("command") if isinstance(tool_input, dict)
                           and isinstance(tool_name, str)
                           and tool_name.strip().lower() not in legacy_git.PATCH_TOOLS else None)
            if isinstance(command, str) and len(command) > 262144:
                raise EvaluationExpired()
            legacy_kwargs = dict(kwargs)
            legacy_args = args
            if legacy_arity is not None:
                legacy_kwargs.pop("cwd", None)
                legacy_args = args[:legacy_arity]
            if not hasattr(signal, "SIGALRM"):
                return _worker_evaluate(name, args, kwargs)
            with port_deadline():
                return _evaluate(legacy, port, name, legacy_args, legacy_kwargs, args, kwargs)
        except EvaluationExpired:
            detail = "too large to check in time; split the command"
        except Exception:
            detail = "internal error"
        return GuardDeny(failure_reason + " [" + detail + ", failing closed]", rule="fail-closed")
    return evaluate


def _evaluate(legacy, port, name, legacy_args, legacy_kwargs, args, kwargs):
    denied = getattr(legacy, name)(*legacy_args, **legacy_kwargs)
    if denied:
        return denied
    return getattr(port, name)(*args, **kwargs)


def _worker_evaluate(name, args, kwargs):
    """Enforce the same wall-clock budget where SIGALRM is unavailable.

    A thread cannot interrupt a stuck parser. The isolated interpreter is killed
    by subprocess.run on timeout; no user command is ever executed by it.
    """
    code = ("import sys; sys.path.append(sys.argv[1]); "
            "from agent_guards.union import _worker_main; _worker_main()")
    payload = json.dumps([name, args, kwargs], default=os.fspath)
    try:
        result = subprocess.run(
            [sys.executable, "-I", "-B", "-X", "pycache_prefix=" + os.devnull,
             "-c", code, str(Path(__file__).resolve().parents[1])],
            input=payload, text=True, encoding="utf-8", capture_output=True,
            timeout=PORT_TIMEOUT_SECONDS,
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
    except subprocess.TimeoutExpired:
        raise EvaluationExpired()
    if result.returncode:
        raise RuntimeError("guard worker failed")
    decision = json.loads(result.stdout)
    if decision is None:
        return None
    if (not isinstance(decision, dict) or set(decision) != {"reason", "rule"}
            or not isinstance(decision["reason"], str) or not decision["reason"]
            or decision["rule"] is not None and not isinstance(decision["rule"], str)):
        raise ValueError("invalid guard worker decision")
    return GuardDeny(decision["reason"], rule=decision["rule"])


def _worker_main():
    """Private worker protocol, reached only by the bounded parent process."""
    name, args, kwargs = json.loads(sys.stdin.read())
    legacy, port, arity = {
        "check_git_command": (legacy_git, git, 1),
        "evaluate_git_envelope": (legacy_git, git, None),
        "check_env_command": (legacy_env, env, 2),
        "check_env_tool": (legacy_env, env, None),
        "evaluate_env_envelope": (legacy_env, env, None),
    }[name]
    legacy_kwargs = dict(kwargs)
    if arity is not None:
        legacy_kwargs.pop("cwd", None)
    denied = _evaluate(legacy, port, name, args[:arity] if arity is not None else args,
                       legacy_kwargs, args, kwargs)
    print(json.dumps(None if denied is None else {"reason": denied.reason, "rule": denied.rule}))


check_git_command = _union(legacy_git, git, "check_git_command", GIT_FAILURE_REASON,
                           legacy_arity=1)
evaluate_git_envelope = _union(legacy_git, git, "evaluate_git_envelope", GIT_FAILURE_REASON)
check_env_command = _union(legacy_env, env, "check_env_command", env.FAIL_CLOSED_REASON,
                           legacy_arity=2)
check_env_tool = _union(legacy_env, env, "check_env_tool", env.FAIL_CLOSED_REASON)
evaluate_env_envelope = _union(legacy_env, env, "evaluate_env_envelope", env.FAIL_CLOSED_REASON)
