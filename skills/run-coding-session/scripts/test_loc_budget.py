#!/usr/bin/env python3

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).with_name("loc_budget.py")


def lines(count: int, prefix: str = "value") -> str:
    return "".join(f"{prefix}_{index} = {index}\n" for index in range(count))


class LocBudgetTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.repo = Path(self.temporary.name) / "repo"
        self.repo.mkdir()
        home = Path(self.temporary.name) / "home"
        home.mkdir()
        self.env = {**os.environ, "LOC_BUDGET_STATE": str(Path(self.temporary.name) / "state"), "LOC_BUDGET": "300",
                    "HOME": str(home), "USERPROFILE": str(home), "CODEX_HOME": str(home / ".codex"),
                    "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "PYTHONDONTWRITEBYTECODE": "1",
                    "PYTHONIOENCODING": "utf-8",  # the report holds a delta sign; read it the same on every locale
                    "LOC_BUDGET_RECORD": str(Path(self.temporary.name) / "no-record.json")}  # never the instance's record
        for args in (["init", "-q"], ["config", "user.email", "t@t"], ["config", "user.name", "t"]):
            self.git(*args)
        self.write("src/old.py", lines(150, "old"))
        self.git("add", "src/old.py")
        self.git("commit", "-qm", "base")
        self.write("scratch.py", lines(500, "preexisting"))  # user-owned dirt before the session

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def git(self, *args: str) -> None:
        subprocess.run(["git", "-C", str(self.repo), *args], check=True, capture_output=True, env=self.env)

    def write(self, rel: str, text: str) -> None:
        (self.repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (self.repo / rel).write_text(text)

    def run_script(self, *args: str, event: dict | None = None) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["python3", str(SCRIPT), *args],
            input=json.dumps(event) if event else None,
            capture_output=True, text=True, encoding="utf-8", env=self.env, cwd=self.repo, check=False,
        )

    def hook(self, name: str, host: str = "claude", **fields) -> dict:
        event = {"session_id": "s1", "hook_event_name": name, "cwd": str(self.repo), **fields}
        result = self.run_script("hook", host, event=event)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout) if result.stdout.strip() else {}

    def edit(self, rel: str, text: str) -> None:
        self.hook("PreToolUse", tool_name="Write", tool_input={"file_path": str(self.repo / rel)})
        self.write(rel, text)

    def test_net_growth_blocks_until_deletion_pays_for_it(self) -> None:
        self.hook("SessionStart", source="startup")
        self.edit("src/feature.py", lines(350))
        blocked = self.hook("Stop")
        self.assertEqual(blocked["decision"], "block")
        self.assertIn("ΔLOC +350", blocked["reason"])
        self.assertNotIn("scratch.py", blocked["reason"])
        self.git("add", "src/feature.py")
        self.git("commit", "-qm", "mid-session commit does not reset the budget")
        self.assertEqual(self.hook("Stop")["decision"], "block")
        self.edit("src/old.py", lines(90, "old"))
        self.assertEqual(self.hook("Stop"), {})

    def test_forced_passes_are_capped_then_handed_to_user(self) -> None:
        self.hook("SessionStart", source="startup")
        self.edit("src/feature.py", lines(400))
        self.assertEqual(self.hook("Stop")["decision"], "block")
        self.assertEqual(self.hook("Stop", stop_hook_active=True)["decision"], "block")
        self.assertIn("systemMessage", self.hook("Stop", stop_hook_active=True))
        self.assertEqual(self.run_script("set", "500").returncode, 0)
        self.assertEqual(self.hook("Stop"), {})

    def test_untouched_repo_tests_and_markers(self) -> None:
        self.hook("SessionStart", source="startup")
        self.write("src/parallel_session.py", lines(400))
        self.assertEqual(self.hook("Stop"), {})  # a Claude session that edited nothing here
        self.assertEqual(self.hook("Stop", host="codex")["decision"], "block")
        self.hook("SessionStart", source="clear")
        self.edit("tests/test_feature.py", lines(400))
        self.assertEqual(self.hook("Stop"), {})
        self.edit("src/old.py", lines(150, "old") + "# TO" + "DO finish later\n")
        self.assertIn("placeholder markers +1", self.hook("Stop")["reason"])

    def test_test_paths_are_reported_not_budgeted(self) -> None:
        self.hook("SessionStart", source="startup")
        tests = (
            "e2e/checkout.e2e.ts", "e2e/global-setup.ts", "web/e2e/fixtures/users.ts",
            "src/cart.e2e.ts", "src/cart.e2e.tsx", "src/cart.spec.ts", "src/cart.spec.tsx",
            "src/cart.test.ts", "src/cart.test.tsx", "src/__tests__/cart.tsx", "tests/helpers.ts",
        )
        for rel in tests:
            self.edit(rel, lines(400))
        self.assertEqual(self.hook("Stop"), {})
        self.edit("src/cart.ts", lines(301))
        reason = self.hook("Stop")["reason"]
        self.assertIn("ΔLOC +301", reason)
        self.assertIn(f"tests +{400 * len(tests)}", reason)

    def test_check_against_head_without_session(self) -> None:
        self.assertEqual(self.run_script("check").returncode, 1)  # the 500-line untracked file
        (self.repo / "scratch.py").unlink()
        self.git("mv", "src/old.py", "src/moved.py")  # a staged rename is not growth
        result = self.run_script("check")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("ΔLOC +0", result.stdout)
        self.assertIn("measured against HEAD", result.stdout)

    def test_explicit_base_counts_the_whole_build_at_the_approved_limit(self) -> None:
        (self.repo / "scratch.py").unlink()
        del self.env["LOC_BUDGET"]
        Path(self.env["LOC_BUDGET_RECORD"]).write_text(json.dumps({"decision": "approved", "budget": 5}))
        self.git("tag", "build-start")
        for name in ("first", "second"):
            self.hook("SessionStart", host="codex", source="startup", session_id=name)
            self.write(name + ".py", lines(4))
            self.git("add", name + ".py")
            self.git("commit", "-qm", name)
        latest = self.run_script("check")
        self.assertEqual(latest.returncode, 0, latest.stdout)
        self.assertIn("LOC +4 net non-blank source lines, budget 5", latest.stdout)
        self.env["LOC_BUDGET"] = "99"
        for ref, growth in (("build-start", 8), ("HEAD", 0)):
            with self.subTest(ref=ref):
                result = self.run_script("check", "--base", ref)
                self.assertIn(f"LOC {growth:+d} net non-blank source lines, budget 5", result.stdout)
                self.assertEqual(result.returncode, int(growth > 5))
        self.write("first.py", lines(3))
        self.write("staged.py", lines(2))
        self.git("add", "staged.py")
        self.write("untracked.py", lines(1))
        result = self.run_script("check", "--repo", str(self.repo), "--base", "build-start")
        self.assertIn("LOC +10 net non-blank source lines, budget 5", result.stdout)
        self.assertEqual(result.returncode, 1)

    def test_base_requires_one_commit_for_check(self) -> None:
        for args in (("check", "--base"), ("check", "--base", "unknown-ref"),
                     ("check", "--base", "HEAD:src/old.py"), ("check", "--base", "HEAD", "--base", "HEAD"),
                     ("reset", "--base", "HEAD")):
            with self.subTest(args=args):
                result = self.run_script(*args)
                self.assertEqual(result.returncode, 2, result.stdout)
                self.assertIn("--base", result.stderr)
                self.assertEqual(result.stdout, "")

    def test_check_report_survives_a_console_that_cannot_encode_it(self) -> None:
        self.env.update(PYTHONIOENCODING="ascii", PYTHONUTF8="0")
        self.assertEqual(self.run_script("check").returncode, 1)  # the 500-line untracked file
        (self.repo / "scratch.py").unlink()
        result = self.run_script("check")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("LOC +0 net non-blank source lines", result.stdout)
        self.assertNotIn("Traceback", result.stderr)

    def test_default_budget_comes_from_an_approved_record(self) -> None:
        record = Path(self.temporary.name) / "loc-budget.json"
        self.env = {key: value for key, value in self.env.items() if key != "LOC_BUDGET"}
        self.env["LOC_BUDGET_RECORD"] = str(record)
        record.write_text(json.dumps({"decision": "approved", "budget": 120, "date": "2026-01-01", "by": "t"}))
        self.hook("SessionStart", source="startup")
        self.edit("src/feature.py", lines(150))
        self.assertIn("budget 120", self.hook("Stop")["reason"])
        self.env["LOC_BUDGET"] = "200"  # a number set for this run still wins
        self.hook("SessionStart", source="clear")
        self.assertEqual(self.hook("Stop"), {})

    def test_default_budget_is_300_without_an_approved_record(self) -> None:
        record = Path(self.temporary.name) / "loc-budget.json"
        self.env = {key: value for key, value in self.env.items() if key != "LOC_BUDGET"}
        self.env["LOC_BUDGET_RECORD"] = str(record)
        (self.repo / "scratch.py").unlink()
        for content in (None, {"decision": "declined", "budget": 120, "date": "2026-01-01", "by": "t"}):
            if content:
                record.write_text(json.dumps(content))
            self.assertIn("budget 300", self.run_script("check").stdout)

    def test_hook_input_may_begin_with_a_byte_order_mark(self) -> None:
        for name in ("SessionStart", "Stop"):  # PowerShell 5.1 puts one in front of what it pipes
            event = {"session_id": "s1", "hook_event_name": name, "source": "startup", "cwd": str(self.repo)}
            result = subprocess.run(
                ["python3", str(SCRIPT), "hook", "codex"], input=b"\xef\xbb\xbf" + json.dumps(event).encode(),
                capture_output=True, env=self.env, check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
        state = json.loads((Path(self.env["LOC_BUDGET_STATE"]) / "s1.json").read_text(encoding="utf-8"))
        self.assertEqual([Path(root).resolve() for root in state["repos"]], [self.repo.resolve()])

    def test_decline_silences_previously_installed_hooks(self) -> None:
        home = Path(self.env["HOME"])
        (home / ".claude").mkdir()
        (home / ".codex").mkdir()
        installer = SCRIPT.with_name("install_loc_budget.py")
        for args in (("--approve", "5"), ("--decline",)):
            subprocess.run(["python3", str(installer), *args], capture_output=True, check=True, env=self.env)
        self.env["LOC_BUDGET"] = "invalid"
        feature = self.repo / "feature.py"
        for host in ("claude", "codex"):
            event = {"session_id": host, "cwd": str(self.repo), "source": "startup"}
            events = ["SessionStart", "PreToolUse", "Stop"] if host == "claude" else ["SessionStart", "Stop"]
            for name in events:
                if name == "Stop":
                    self.write(feature.name, lines(301))
                result = self.run_script("hook", host, event={
                    **event, "hook_event_name": name, "tool_input": {"file_path": str(feature)},
                })
                with self.subTest(host=host, event=name):
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stdout, "")
                    self.assertEqual(result.stderr, "")
            with self.subTest(host=host, state="absent"):
                self.assertFalse(Path(self.env["LOC_BUDGET_STATE"]).exists(), "declined hook created session state")
            feature.unlink()

    def test_check_and_hook_run_on_a_non_utf8_locale(self) -> None:
        self.env.update(PYTHONUTF8="0", PYTHONIOENCODING="cp1251")
        (self.repo / "scratch.py").unlink()
        self.hook("SessionStart", source="startup")
        self.edit("src/feature.py", lines(350))
        self.assertIn("LOC +350", self.hook("Stop")["reason"])
        result = self.run_script("check")  # prints the ΔLOC line, which cp1251 cannot encode
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("LOC +350", result.stdout)

    def test_an_invalid_budget_value_falls_back_with_one_line(self) -> None:
        record = Path(self.temporary.name) / "loc-budget.json"
        self.env["LOC_BUDGET_RECORD"] = str(record)
        (self.repo / "scratch.py").unlink()
        for content, fallback in ((None, 300), ({"decision": "approved", "budget": 120, "date": "2026-01-01", "by": "t"}, 120)):
            if content:
                record.write_text(json.dumps(content))
            for value in ("abc", "-5", "0", "", chr(0x663)):
                self.env["LOC_BUDGET"] = value
                result = self.run_script("check")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(f"budget {fallback}", result.stdout)
                self.assertEqual(len(result.stderr.splitlines()), 1, result.stderr)
                self.assertIn("ignored", result.stderr)
        self.hook("SessionStart", source="startup")  # the hook entry runs too, the last bad value still set
        self.assertEqual(self.hook("Stop"), {})

    def test_a_budget_value_too_long_is_refused_and_spaces_around_one_are_allowed(self) -> None:
        self.env["LOC_BUDGET_RECORD"] = str(Path(self.temporary.name) / "loc-budget.json")
        (self.repo / "scratch.py").unlink()
        for value in ("1234567890", "9" * 5000):
            self.env["LOC_BUDGET"] = value
            result = self.run_script("check")
            self.assertNotIn("Traceback", result.stdout + result.stderr)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("budget 300", result.stdout)
            self.assertEqual(len(result.stderr.splitlines()), 1, result.stderr)
            self.assertIn("ignored", result.stderr)
        self.env["LOC_BUDGET"] = " 120\n"
        result = self.run_script("check")
        self.assertIn("budget 120", result.stdout)
        self.assertEqual(result.stderr, "")


if __name__ == "__main__":
    unittest.main()
