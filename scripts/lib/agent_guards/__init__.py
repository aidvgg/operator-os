"""Shared agent deny guards for PreToolUse hooks and remote CLIs.

One owner for env-path and destructive-git deny classes. Hooks stay thin
stdin adapters; the scripts/agent-guard CLI calls the same functions. The
check and envelope functions enter through bounded.py and are decided by
union.py: the old checks decide first, the parser only adds denials, and
anything that goes wrong refuses.

Every entry point and the worker load this file by its path, so it is where the package is
pinned: before it imports anything of its own, each direct submodule loads from its own .py
file in this folder and from nothing else. A folder, a compiled-only file or an extension
module planted under a module's name is never looked at, and a module without its source
fails to load, which every entry point turns into a refusal.
"""
import importlib.util
import os
import sys


class _OwnSource:
    """First on sys.meta_path: answers only this package's direct submodules."""

    def __init__(self, package, folder):
        self.package, self.folder = package, folder

    def find_spec(self, fullname, path=None, target=None):
        package, _, name = fullname.rpartition(".")
        if package != self.package:
            return None
        source = os.path.join(self.folder, name + ".py")
        if not os.path.isfile(source):
            raise ImportError("%s has no source file %s" % (fullname, source), name=fullname)
        return importlib.util.spec_from_file_location(fullname, source)


sys.meta_path.insert(0, _OwnSource(__name__, os.path.dirname(os.path.abspath(__file__))))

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
