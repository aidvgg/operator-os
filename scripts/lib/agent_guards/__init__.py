"""Shared agent deny guards for PreToolUse hooks and remote CLIs.

One owner for env-path and destructive-git deny classes. Hooks stay thin
stdin adapters; the scripts/agent-guard CLI calls the same functions. The
check and envelope functions enter through bounded.py and are decided by
union.py: the old checks decide first, the parser only adds denials, and
anything that goes wrong refuses.
"""
from .common import GuardDeny, envelope_tool, pretooluse_deny_payload
from .bounded import check_git_command, evaluate_git_envelope
from .bounded import check_env_command, check_env_tool, evaluate_env_envelope

__all__ = [
    "GuardDeny",
    "envelope_tool",
    "pretooluse_deny_payload",
    "check_git_command",
    "evaluate_git_envelope",
    "check_env_command",
    "check_env_tool",
    "evaluate_env_envelope",
]
