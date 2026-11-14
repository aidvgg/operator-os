"""Time budget for guard evaluation where the platform has no alarm signal.

Where signal.SIGALRM exists, evaluate() calls the guard in this process, the
same call the hooks always made. Where it does not (Windows), a stuck parse
cannot be interrupted in process, so the guard runs in an isolated worker
interpreter that is killed at WORKER_TIMEOUT_SECONDS, below the hosts' 10
second hook timeout. A timeout, a worker failure or a malformed answer denies.
The worker only evaluates: it reads the guard call as JSON on stdin, prints the
decision as JSON, and never runs the user command.

The interpreter that starts the worker is sys.executable, which environment
variables can point at another program. So the parent hands the worker a fresh
random secret on stdin with each call and accepts only a well-formed answer that
carries it back; any other output, a bare `null` included, denies. A party that
controls this process's environment or Python path can still defeat the guard:
it is a floor under command envelopes, not a fence.

Fixtures: scripts/test-windows-guards.
"""
import hmac
import json
import os
import secrets
import signal
import subprocess
import sys

from . import env, git
from .common import GuardDeny

WORKER_TIMEOUT_SECONDS = 7.0
# Same wording as the git hook's own fail-closed reason.
GIT_FAIL_CLOSED_REASON = (
    "Blocked by the destructive-git guard, which failed closed: it could not "
    "confirm the tool call is safe, so it denied WITHOUT matching a denied git "
    "command."
)
ENTRY_POINTS = {
    "check_env_command": env,
    "check_env_tool": env,
    "evaluate_env_envelope": env,
    "check_git_command": git,
    "evaluate_git_envelope": git,
}


def evaluate(name, *args, **kwargs):
    """Return the named guard's GuardDeny or None, bounded where no alarm exists."""
    module = ENTRY_POINTS[name]
    if hasattr(signal, "SIGALRM"):
        return getattr(module, name)(*args, **kwargs)
    try:
        return _worker(name, args, kwargs)
    except subprocess.TimeoutExpired:
        detail = "too large to check in time; split the command"
    except Exception:
        detail = "guard worker failed"
    if module is env:
        return env.make_deny(detail + ", failing closed")
    return GuardDeny("%s [%s, failing closed]" % (GIT_FAIL_CLOSED_REASON, detail),
                     rule="fail-closed")


def _worker(name, args, kwargs):
    code = ("import sys; sys.path.insert(0, sys.argv[1]); "
            "from agent_guards.bounded import _worker_main; _worker_main()")
    lib = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    secret = secrets.token_hex(32)
    result = subprocess.run(
        [sys.executable, "-I", "-B", "-c", code, lib],
        input=json.dumps([secret, name, list(args), kwargs]), capture_output=True, text=True,
        timeout=WORKER_TIMEOUT_SECONDS,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if result.returncode != 0:
        raise RuntimeError("guard worker exited %d" % result.returncode)
    answer = json.loads(result.stdout)
    if (not isinstance(answer, dict) or set(answer) != {"secret", "deny"}
            or not isinstance(answer["secret"], str)
            or not hmac.compare_digest(answer["secret"], secret)):
        raise ValueError("guard worker answer lacks this call's secret")
    decision = answer["deny"]
    if decision is None:
        return None
    if (not isinstance(decision, dict) or set(decision) != {"reason", "rule"}
            or not isinstance(decision["reason"], str) or not decision["reason"]
            or not isinstance(decision["rule"], (str, type(None)))):
        raise ValueError("malformed guard worker answer")
    return GuardDeny(decision["reason"], rule=decision["rule"])


def _worker_main():
    """Worker side of the protocol, started only by _worker()."""
    secret, name, args, kwargs = json.loads(sys.stdin.read())
    deny = getattr(ENTRY_POINTS[name], name)(*args, **kwargs)
    print(json.dumps({"secret": secret, "deny": None if deny is None else
                      {"reason": deny.reason, "rule": deny.rule}}))
