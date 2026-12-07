#!/usr/bin/env python3

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path


SCRIPT = Path(__file__).with_name("install_loc_budget.py")
CHECKER = Path(__file__).with_name("loc_budget.py")


class InstallLocBudgetTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.home = Path(self.temporary.name) / "home"
        (self.home / ".claude").mkdir(parents=True)
        (self.home / ".codex").mkdir()
        self.record = Path(self.temporary.name) / "repo" / "knowledge" / "ops" / "loc-budget.json"
        self.env = {
            **os.environ, "HOME": str(self.home), "USERPROFILE": str(self.home),
            "LOC_BUDGET_RECORD": str(self.record),
        }

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def run_script(self, *args: str) -> subprocess.CompletedProcess[str]:
        result = subprocess.run(
            ["python3", str(SCRIPT), *args], capture_output=True, text=True, env=self.env, check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return result

    def snapshot(self) -> dict:
        return {str(p.relative_to(self.home)): p.read_bytes() for p in self.home.rglob("*") if p.is_file()}

    def decide(self, decision: str, budget: int = 300) -> None:
        self.record.parent.mkdir(parents=True, exist_ok=True)
        self.record.write_text(json.dumps({"decision": decision, "budget": budget, "date": "2026-01-01", "by": "t"}))

    def test_undecided_writes_nothing_and_asks_the_operator(self) -> None:
        for args in ((), ("--ensure",)):
            result = self.run_script(*args)
            self.assertEqual(self.snapshot(), {})
            self.assertFalse(self.record.exists())
            output = result.stdout.strip().splitlines()
            self.assertEqual(len(output), 1, result.stdout)
            self.assertIn("ask the operator", output[0])
            self.assertIn("--approve N", output[0])
            self.assertIn("--decline", output[0])

    def test_declined_writes_nothing_and_says_nothing(self) -> None:
        self.decide("declined")
        record = self.record.read_bytes()
        for args in ((), ("--ensure",)):
            self.assertEqual(self.run_script(*args).stdout, "")
            self.assertEqual(self.snapshot(), {})
            self.assertEqual(self.record.read_bytes(), record)

    def test_approved_wires_each_missing_item_once_with_backups(self) -> None:
        (self.home / ".claude" / "settings.json").write_bytes(b'{"model": "x"}\n')
        (self.home / ".codex" / "AGENTS.md").write_bytes(b"# Mine\n")
        self.decide("approved", 120)
        installed = [line for line in self.run_script("--ensure").stdout.splitlines() if line.startswith("installed: ")]
        self.assertEqual(len(installed), 7, installed)  # 3 Claude hooks, 2 Codex hooks, 2 pointers
        files = self.snapshot()
        self.assertEqual(files[os.path.join(".claude", "settings.json.bak-loc-budget")], b'{"model": "x"}\n')
        self.assertEqual(files[os.path.join(".codex", "AGENTS.md.bak-loc-budget")], b"# Mine\n")
        settings = json.loads(files[os.path.join(".claude", "settings.json")])
        self.assertEqual(settings["model"], "x")
        self.assertEqual(sorted(settings["hooks"]), ["PreToolUse", "SessionStart", "Stop"])
        self.assertEqual(sorted(json.loads(files[os.path.join(".codex", "hooks.json")])["hooks"]), ["SessionStart", "Stop"])
        for pointer in (".claude/CLAUDE.md", ".codex/AGENTS.md"):
            self.assertIn(b"delta-loc-budget.md", files[os.path.join(*pointer.split("/"))])
        self.assertEqual(self.run_script().stdout, "")
        self.assertEqual(self.snapshot(), files)

    def test_approve_records_then_installs_and_decline_records_only(self) -> None:
        self.run_script("--decline", "--by", "Ops")
        record = json.loads(self.record.read_text())
        self.assertEqual((record["decision"], record["by"]), ("declined", "Ops"))
        self.assertRegex(record["date"], r"^\d{4}-\d{2}-\d{2}$")
        self.assertEqual(self.snapshot(), {})
        self.assertIn("installed: ", self.run_script("--approve", "250", "--by", "Sam").stdout)
        record = json.loads(self.record.read_text())
        self.assertEqual({k: record[k] for k in ("decision", "budget", "by")}, {"decision": "approved", "budget": 250, "by": "Sam"})
        self.assertRegex(record["date"], r"^\d{4}-\d{2}-\d{2}$")
        self.assertIn(os.path.join(".claude", "settings.json"), self.snapshot())

    def test_existing_install_by_hand_is_recognised(self) -> None:
        checker = str(CHECKER.resolve())
        rule = CHECKER.resolve().parent.parent / "references" / "delta-loc-budget.md"

        def hooks(command: str, *events: str) -> bytes:
            group = [{"hooks": [{"type": "command", "command": command}]}]
            return json.dumps({"hooks": {event: group for event in events}}).encode()

        old_form = f"{shlex.quote(checker)} hook claude"  # the hand install, no interpreter
        (self.home / ".claude" / "settings.json").write_bytes(hooks(old_form, "SessionStart", "PreToolUse", "Stop"))
        (self.home / ".codex" / "hooks.json").write_bytes(hooks(f'python "{checker}" hook codex', "SessionStart", "Stop"))
        (self.home / ".claude" / "CLAUDE.md").write_bytes(f"# Coding tasks\n\n@{rule}\n".encode())
        (self.home / ".codex" / "AGENTS.md").write_bytes(f"Before any coding task, read {rule} and follow it.\n".encode())
        before = self.snapshot()
        self.decide("approved")
        self.assertEqual(self.run_script().stdout, "")
        self.assertEqual(self.snapshot(), before)

    def test_hook_command_names_the_interpreter(self) -> None:
        self.decide("approved")
        self.run_script()
        for name, host in (("settings.json", "claude"), ("hooks.json", "codex")):
            folder = self.home / (".claude" if host == "claude" else ".codex")
            data = json.loads((folder / name).read_text(encoding="utf-8"))
            for groups in data["hooks"].values():
                command = groups[0]["hooks"][0]["command"]
                self.assertEqual(shlex.split(command), ["python3", str(CHECKER.resolve()), "hook", host])
                self.assertTrue(command.startswith(f"python3 '{CHECKER.resolve()}'") or " " not in str(CHECKER), command)

    def test_rule_pointer_is_a_sentence_when_the_path_holds_a_space(self) -> None:
        plain = Path(tempfile.mkdtemp()).resolve()
        if any(c.isspace() for c in str(plain)):  # a Windows user folder with a space in its name
            shutil.rmtree(plain)
            plain = Path(tempfile.mkdtemp(dir=plain.anchor))
        self.addCleanup(shutil.rmtree, plain)
        self.decide("approved")
        for base, form in ((Path(self.temporary.name) / "my repo", "Before any coding task, read {} and follow it."), (plain, "@{}")):
            scripts = base / "skills" / "run-coding-session" / "scripts"
            scripts.mkdir(parents=True)
            for name in ("install_loc_budget.py", "loc_budget.py", "observe_repo.py"):
                shutil.copy(SCRIPT.with_name(name), scripts / name)
            (self.home / ".claude" / "CLAUDE.md").unlink(missing_ok=True)
            for args in ((), ("--check",)):  # the check then finds the pointer in that form installed
                result = subprocess.run(["python3", str(scripts / "install_loc_budget.py"), *args], capture_output=True, text=True, env=self.env)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            rule = scripts.resolve().parent / "references" / "delta-loc-budget.md"
            self.assertIn(form.format(rule), (self.home / ".claude" / "CLAUDE.md").read_text(encoding="utf-8").splitlines())

    def test_files_are_utf8_and_output_never_crashes_on_a_non_utf8_locale(self) -> None:
        self.env.update(PYTHONUTF8="0", PYTHONIOENCODING="cp1251")
        settings = self.home / ".claude" / "settings.json"
        settings.write_bytes('{"statusLine": "Δ → é"}\n'.encode("utf-8"))
        self.decide("approved")
        self.run_script()
        self.run_script("--check")  # prints the ΔLOC line, which cp1251 cannot encode
        self.assertEqual(json.loads(settings.read_bytes().decode("utf-8"))["statusLine"], "Δ → é")

    def test_session_start_entry_script_runs_the_ensure_step(self) -> None:
        entry = SCRIPT.resolve().parents[3] / "scripts" / "loc-budget-ensure"
        result = subprocess.run(["python3", str(entry)], capture_output=True, text=True, env=self.env, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("ask the operator", result.stdout)
        self.assertEqual(self.snapshot(), {})
        self.assertFalse(self.record.exists())
        self.decide("approved")
        result = subprocess.run(["python3", str(entry)], capture_output=True, text=True, env=self.env, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("installed: ", result.stdout)
        self.assertIn(os.path.join(".claude", "settings.json"), self.snapshot())

    def test_an_unusable_hook_file_is_skipped_and_the_rest_is_wired(self) -> None:
        self.decide("approved")
        broken = (b"{not json", b"[]\n", b'{"hooks": []}', b'{"hooks": {"Stop": {"a": 1}}}')
        for folder, name, wired, count in ((".claude", "settings.json", ".codex/hooks.json", 4), (".codex", "hooks.json", ".claude/settings.json", 5)):
            for content in broken:
                shutil.rmtree(self.home)
                (self.home / ".claude").mkdir(parents=True)
                (self.home / ".codex").mkdir()
                target = self.home / folder / name
                target.write_bytes(content)
                result = self.run_script("--ensure")
                self.assertNotIn("Traceback", result.stdout + result.stderr)
                skipped = [line for line in result.stdout.splitlines() if str(target) in line]
                self.assertEqual(len(skipped), 1, result.stdout)
                self.assertTrue(skipped[0].startswith("skipped: "), skipped)
                self.assertEqual(target.read_bytes(), content)
                self.assertFalse(target.with_name(name + ".bak-loc-budget").exists())
                installed = [line for line in result.stdout.splitlines() if line.startswith("installed: ")]
                self.assertEqual(len(installed), count, result.stdout)
                self.assertIn("hooks", json.loads((self.home / wired).read_text(encoding="utf-8")))
                check = subprocess.run(["python3", str(SCRIPT), "--check"], capture_output=True, text=True, env=self.env)
                self.assertNotIn("Traceback", check.stdout + check.stderr)
                self.assertEqual(check.stdout.splitlines(), skipped, check.stdout)
                self.assertEqual(check.returncode, 1)

    def test_the_first_backup_survives_a_later_change(self) -> None:
        settings = self.home / ".claude" / "settings.json"
        settings.write_bytes(b'{"model": "x"}\n')
        self.decide("approved")
        self.run_script()
        backup = settings.with_name("settings.json.bak-loc-budget")
        self.assertEqual(backup.read_bytes(), b'{"model": "x"}\n')
        data = json.loads(settings.read_text(encoding="utf-8"))
        del data["hooks"]["Stop"]
        settings.write_text(json.dumps(data), encoding="utf-8")
        self.assertIn("Stop hook", self.run_script().stdout)
        self.assertEqual(backup.read_bytes(), b'{"model": "x"}\n')

    def test_an_invalid_line_budget_value_is_ignored_with_one_line(self) -> None:
        self.decide("approved")
        for value in ("abc", "-5", "0", "", chr(0x663)):
            self.env["LOC_BUDGET"] = value
            for args in (("--ensure",), ("--check",)):
                result = self.run_script(*args)
                self.assertNotIn("Traceback", result.stdout + result.stderr)
                self.assertEqual(len(result.stderr.splitlines()), 1, result.stderr)
                self.assertIn("LOC_BUDGET", result.stderr)
                self.assertIn("ignored", result.stderr)

    def test_approve_takes_ascii_digits_and_by_needs_a_name(self) -> None:
        refused = (
            ("--approve", chr(0x663)), ("--approve", "3", "--by"), ("--approve", "3", "--by", ""),
            ("--decline", "--by"), ("--by", "--decline"),
        )
        for args in refused:
            result = subprocess.run(["python3", str(SCRIPT), *args], capture_output=True, text=True, env=self.env)
            self.assertEqual(result.returncode, 2, args)
            self.assertIn("--approve N", result.stderr)
            self.assertEqual(self.snapshot(), {})
            self.assertFalse(self.record.exists())

    def fresh_home(self) -> None:
        shutil.rmtree(self.home)
        (self.home / ".claude").mkdir(parents=True)
        (self.home / ".codex").mkdir()

    def ensure_skips(self, target: Path, count: int) -> list[str]:
        """Run ensure; the target gets exactly one skipped line and `count` other items are installed."""
        result = self.run_script("--ensure")
        self.assertNotIn("Traceback", result.stdout + result.stderr)
        named = [line for line in result.stdout.splitlines() if str(target) in line]
        self.assertEqual(len(named), 1, result.stdout)
        self.assertTrue(named[0].startswith("skipped: "), named)
        installed = [line for line in result.stdout.splitlines() if line.startswith("installed: ")]
        self.assertEqual(len(installed), count, result.stdout)
        return named

    def test_a_hook_file_that_is_a_folder_or_too_deeply_nested_is_skipped(self) -> None:
        self.decide("approved")
        for folder, name, count in ((".claude", "settings.json", 4), (".codex", "hooks.json", 5)):
            for kind in ("folder", "deep"):
                self.fresh_home()
                target = self.home / folder / name
                target.mkdir() if kind == "folder" else target.write_bytes(b"[" * 200000)
                self.ensure_skips(target, count)
                if kind == "folder":
                    self.assertEqual(list(target.iterdir()), [])
                else:
                    self.assertEqual(target.read_bytes(), b"[" * 200000)
                self.assertFalse(target.with_name(name + ".bak-loc-budget").exists())

    def test_an_unreadable_pointer_file_is_skipped_and_the_rest_still_reported(self) -> None:
        self.decide("approved")
        for folder, name in ((".claude", "CLAUDE.md"), (".codex", "AGENTS.md")):
            for kind in ("folder", "bytes"):
                self.fresh_home()
                target = self.home / folder / name
                target.mkdir() if kind == "folder" else target.write_bytes(b"# Mine \xff\xfe\n")
                self.ensure_skips(target, 6)  # the five hooks written before it and the other pointer
                self.assertEqual(target.is_dir(), kind == "folder")
                if kind == "bytes":
                    self.assertEqual(target.read_bytes(), b"# Mine \xff\xfe\n")
                for wired in (".claude/settings.json", ".codex/hooks.json"):
                    self.assertIn("hooks", json.loads((self.home / wired).read_text(encoding="utf-8")))

    def test_a_file_whose_backup_path_is_not_a_file_is_left_unchanged(self) -> None:
        self.decide("approved")
        for folder, name, count in ((".claude", "settings.json", 4), (".codex", "AGENTS.md", 6)):
            self.fresh_home()
            target = self.home / folder / name
            target.write_bytes(b"{}\n" if name.endswith(".json") else b"# Mine\n")
            before = target.read_bytes()
            target.with_name(name + ".bak-loc-budget").mkdir()
            self.ensure_skips(target, count)
            self.assertEqual(target.read_bytes(), before)
            self.assertEqual(list(target.with_name(name + ".bak-loc-budget").iterdir()), [])

    def test_a_number_too_long_for_a_budget_is_refused(self) -> None:
        self.decide("approved")
        for value in ("1234567890", "9" * 5000):
            self.env["LOC_BUDGET"] = value
            result = self.run_script("--ensure")
            self.assertNotIn("Traceback", result.stdout + result.stderr)
            self.assertEqual(len(result.stderr.splitlines()), 1, result.stderr)
            self.assertIn("ignored", result.stderr)
        self.env["LOC_BUDGET"] = " 250 "
        self.assertEqual(self.run_script("--check").stderr, "")
        del self.env["LOC_BUDGET"]
        self.record.unlink()
        for value in ("1234567890", "9" * 5000):
            result = subprocess.run(["python3", str(SCRIPT), "--approve", value], capture_output=True, text=True, env=self.env)
            self.assertNotIn("Traceback", result.stderr)
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertIn("--approve N", result.stderr)
            self.assertFalse(self.record.exists())

    def test_unknown_arguments_and_two_modes_are_refused(self) -> None:
        for args in (
            ("--approve=300",), ("--aprove", "300"), ("--check", "--approve", "5"), ("--ensure", "--decline"),
            ("--check", "extra"), ("--approve", "5", "--decline"), ("--by", "Ops"),
        ):
            result = subprocess.run(["python3", str(SCRIPT), *args], capture_output=True, text=True, env=self.env)
            self.assertEqual(result.returncode, 2, args)
            self.assertIn("--approve N", result.stderr)
            self.assertEqual(result.stdout, "")
            self.assertEqual(self.snapshot(), {})
            self.assertFalse(self.record.exists())

    def test_approve_with_leading_zeros_records_the_number(self) -> None:
        result = self.run_script("--approve", "007")
        self.assertEqual(json.loads(self.record.read_text())["budget"], 7)
        self.assertIn("approved at 7 in", result.stdout)

    @unittest.skipUnless(os.name == "nt", "a share lock held by another process is a Windows behaviour")
    def test_a_locked_hook_file_is_skipped(self) -> None:
        import msvcrt

        self.decide("approved")
        target = self.home / ".claude" / "settings.json"
        target.write_bytes(b'{"model": "x"}\n')
        with open(target, "r+b") as handle:
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 15)
            try:
                self.ensure_skips(target, 4)
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 15)
        self.assertEqual(target.read_bytes(), b'{"model": "x"}\n')

    def skip_reason(self, target: Path, count: int) -> str:
        """Run ensure on a file it must skip: unchanged, no backup, nothing left beside it; the line's reason."""
        before = {p.name: p.read_bytes() if p.is_file() else None for p in target.parent.iterdir()}
        named = self.ensure_skips(target, count)
        after = {p.name: p.read_bytes() if p.is_file() else None for p in target.parent.iterdir()}
        wired = {"settings.json", "hooks.json", "CLAUDE.md", "AGENTS.md"} - {target.name}  # the other files it may write
        self.assertEqual({k: v for k, v in after.items() if k in before or k not in wired}, before)
        self.assertTrue(named[0].endswith("; left unchanged, fix it by hand"), named)
        return named[0]

    def test_a_hook_file_that_cannot_be_written_back_is_left_byte_identical(self) -> None:
        self.decide("approved")
        for folder, name, count in ((".claude", "settings.json", 4), (".codex", "hooks.json", 5)):
            self.fresh_home()
            target = self.home / folder / name
            target.write_bytes(b'{"note": "' + chr(92).encode() + b'ud800"}')
            line = self.skip_reason(target, count)
            self.assertIn("lone surrogate", line)
            self.assertNotIn("not valid JSON", line)

    def test_each_skip_line_gives_the_true_reason(self) -> None:
        self.decide("approved")
        cases = (
            ("settings.json", b"{not json", "it is not valid JSON"),
            ("settings.json", b"[]\n", "its hooks are not in the expected layout"),
            ("settings.json", b'{"hooks": {"Stop": [{"hooks": [{"command": 5}]}]}}', "its hooks are not in the expected layout"),
            ("settings.json", b'{"a": "\xff"}', "it is not UTF-8 text"),
            ("settings.json", b"[" * 200000, "it is nested too deeply to read"),
            ("settings.json", None, "it is a folder, not a file"),
            ("CLAUDE.md", None, "it is a folder, not a file"),
            ("CLAUDE.md", b"# Mine \xff\n", "it is not UTF-8 text"),
        )
        for name, content, reason in cases:
            self.fresh_home()
            target = self.home / ".claude" / name
            target.mkdir() if content is None else target.write_bytes(content)
            line = self.skip_reason(target, 4 if name == "settings.json" else 6)
            self.assertIn(f": {reason}; left unchanged", line)
        self.fresh_home()
        target = self.home / ".claude" / "settings.json"
        target.write_bytes(b"{}\n")
        target.with_name("settings.json.bak-loc-budget").mkdir()
        self.assertIn("no backup can be kept", self.skip_reason(target, 4))

    @unittest.skipIf(getattr(os, "geteuid", lambda: 1)() == 0, "root may write a read-only file")
    def test_a_read_only_file_is_skipped_without_a_backup(self) -> None:
        self.decide("approved")
        for folder, name, count in ((".claude", "settings.json", 4), (".codex", "AGENTS.md", 6)):
            self.fresh_home()
            target = self.home / folder / name
            target.write_bytes(b"{}\n" if name.endswith(".json") else b"# Mine\n")
            os.chmod(target, stat.S_IREAD)
            try:
                self.assertIn("read-only", self.skip_reason(target, count))
            finally:
                os.chmod(target, stat.S_IREAD | stat.S_IWRITE)

    @unittest.skipUnless(os.name == "nt", "a file another process holds open cannot be replaced only on Windows")
    def test_a_file_held_open_elsewhere_is_left_whole_with_nothing_beside_it(self) -> None:
        self.decide("approved")
        target = self.home / ".claude" / "settings.json"
        target.write_bytes(b'{"model": "x"}\n')
        with open(target, "rb"):
            self.skip_reason(target, 4)
        self.assertEqual(target.read_bytes(), b'{"model": "x"}\n')

    def test_a_linked_hook_file_is_written_where_it_lives(self) -> None:
        real = Path(self.temporary.name) / "dotfiles" / "settings.json"
        real.parent.mkdir()
        real.write_bytes(b'{"model": "x"}\n')
        link = self.home / ".claude" / "settings.json"
        try:
            link.symlink_to(real)
        except OSError:
            self.skipTest("this account cannot make a symbolic link")
        self.decide("approved")
        self.run_script()
        self.assertTrue(link.is_symlink())
        self.assertIn("hooks", json.loads(real.read_text(encoding="utf-8")))

    def test_a_programming_error_is_not_reported_as_a_user_file_problem(self) -> None:
        copy = Path(self.temporary.name) / "copy"
        copy.mkdir()
        for name in ("install_loc_budget.py", "loc_budget.py", "observe_repo.py"):
            shutil.copy(SCRIPT.with_name(name), copy / name)
        source = (copy / "install_loc_budget.py").read_text(encoding="utf-8")
        planted, count = re.subn(r"(\ndef hook_file\(.*\n)", r'\1    raise TypeError("planted fault")\n', source, count=1)
        self.assertEqual(count, 1)
        (copy / "install_loc_budget.py").write_text(planted, encoding="utf-8")
        self.decide("approved")
        result = subprocess.run(["python3", str(copy / "install_loc_budget.py")], capture_output=True, text=True, env=self.env)
        self.assertIn("Traceback", result.stderr)
        self.assertIn("planted fault", result.stderr)
        self.assertNotIn("skipped: ", result.stdout)
        self.assertNotEqual(result.returncode, 0)
        root = SCRIPT.resolve().parents[3]  # a session start still goes on: each entry ignores the exit code
        claude = json.loads((root / ".claude" / "settings.json").read_text(encoding="utf-8"))
        codex = json.loads((root / ".codex" / "hooks.json").read_text(encoding="utf-8"))
        entries = [hook for host in (claude, codex) for group in host["hooks"]["SessionStart"] for hook in group["hooks"]]
        entries = [hook for hook in entries if "loc-budget-ensure" in hook["command"]]
        self.assertEqual(len(entries), 2)
        for hook in entries:
            self.assertRegex(hook["command"], r"\|\| true(\s+#.*)?$")
            self.assertTrue(hook.get("commandWindows", "; exit 0").endswith("; exit 0"), hook)

    def test_by_takes_one_printable_name_of_sane_length(self) -> None:
        refused = (
            ("--decline", "--by", "Sam", "--by", "Ops"), ("--decline", "--by", "Sam\nRivera"),
            ("--decline", "--by", "Sam" + chr(27) + "[31m"), ("--decline", "--by", "Sam\tRivera"),
            ("--decline", "--by", "S" * 81), ("--decline", "--by", "-Sam"), ("--approve", "0"),
            ("--approve", "0", "--by", "Sam"),
        )
        for args in refused:
            result = subprocess.run(["python3", str(SCRIPT), *args], capture_output=True, text=True, env=self.env)
            self.assertEqual(result.returncode, 2, args)
            self.assertIn("--approve N", result.stderr)
            self.assertFalse(self.record.exists(), args)
        for name in ("S" * 80, "Sam Rivera", "Jos" + chr(0xE9)):
            self.run_script("--decline", "--by", name)
            self.assertEqual(json.loads(self.record.read_text(encoding="utf-8"))["by"], name)


if __name__ == "__main__":
    unittest.main()
