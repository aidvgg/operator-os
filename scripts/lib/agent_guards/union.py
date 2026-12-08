"""Legacy-first union of the old checks (legacy_git, legacy_env) and the bounded
command parser (git, env): the old check's deny is returned with its own text,
the parser runs only when it allows, and an expiry or error refuses.

Callers enter through bounded.py (the package's exported functions). Where there
is an alarm signal the deadline below bounds a call in process; where there is
none the union runs inside bounded's worker, which its parent kills at the
deadline."""
import signal
import time
from contextlib import contextmanager, nullcontext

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
            with port_deadline() if hasattr(signal, "SIGALRM") else nullcontext():
                denied = getattr(legacy, name)(*legacy_args, **legacy_kwargs)
                return denied if denied else getattr(port, name)(*args, **kwargs)
        except EvaluationExpired:
            detail = "too large to check in time; split the command"
        except Exception:
            detail = "internal error"
        return GuardDeny(failure_reason + " [" + detail + ", failing closed]", rule="fail-closed")
    return evaluate


check_git_command = _union(legacy_git, git, "check_git_command", GIT_FAILURE_REASON,
                           legacy_arity=1)
evaluate_git_envelope = _union(legacy_git, git, "evaluate_git_envelope", GIT_FAILURE_REASON)
check_env_command = _union(legacy_env, env, "check_env_command", env.FAIL_CLOSED_REASON,
                           legacy_arity=2)
check_env_tool = _union(legacy_env, env, "check_env_tool", env.FAIL_CLOSED_REASON)
evaluate_env_envelope = _union(legacy_env, env, "evaluate_env_envelope", env.FAIL_CLOSED_REASON)
