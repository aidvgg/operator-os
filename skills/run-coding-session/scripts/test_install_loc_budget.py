#!/usr/bin/env python3

from __future__ import annotations

import functools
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
PROBE = "posix shell works"


@functools.lru_cache(maxsize=None)
def posix_shell() -> tuple[str | None, str]:
    """(full path of a working POSIX shell or None, what was tried).

    A hook host finds `bash` through PATH, as shutil.which does. A bare name handed to Windows
    CreateProcess searches System32 first, where a hosted runner keeps the WSL launcher, so the
    tests start the shell by the full path found here. A `bash` that cannot run a trivial command
    is passed over for Git for Windows' own copies beside `git`.
    """
    name = "bash.exe" if os.name == "nt" else "bash"
    candidates = [shutil.which("bash")]
    git = shutil.which("git")
    for folder in list(Path(git).parents)[:3] if git else []:
        candidates += [str(folder / "bin" / name), str(folder / "usr" / "bin" / name)]
    tried = []
    for candidate in dict.fromkeys(c for c in candidates if c and os.path.isfile(c)):
        try:
            result = subprocess.run([candidate, "--noprofile", "--norc", "-c", f"printf %s '{PROBE}'"],
                                    capture_output=True, stdin=subprocess.DEVNULL, timeout=60)
        except (OSError, subprocess.TimeoutExpired) as error:
            tried.append(f"{candidate} did not start ({error.__class__.__name__})")
            continue
        if result.returncode == 0 and result.stdout == PROBE.encode():
            return candidate, ""
        tried.append(f"{candidate} is not a working POSIX shell (exit {result.returncode})")
    return None, "; ".join(tried) or "no bash on PATH or beside git"


class InstallLocBudgetTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        # The installer names its own files by their resolved path; a short-name or linked temporary
        # folder must read the same here, so fixture, expectation and installer share one spelling.
        self.root = Path(self.temporary.name).resolve()
        self.home = self.root / "home"
        (self.home / ".claude").mkdir(parents=True)
        (self.home / ".codex").mkdir()
        self.record = self.root / "repo" / "knowledge" / "ops" / "loc-budget.json"
        self.env = {
            **os.environ, "HOME": str(self.home), "USERPROFILE": str(self.home),
            "CODEX_HOME": str(self.home / ".codex"), "LOC_BUDGET_RECORD": str(self.record),
            "LOC_BUDGET_STATE": str(self.root / "state"), "PYTHONDONTWRITEBYTECODE": "1",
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

    def test_approved_profile_without_host_folders_reports_why(self) -> None:
        self.decide("approved")
        (self.home / ".claude").rmdir()
        (self.home / ".codex").rmdir()
        for mode in ("--ensure", "--check"):
            with self.subTest(mode=mode):
                result = subprocess.run(["python3", str(SCRIPT), mode], capture_output=True, text=True, env=self.env)
                self.assertEqual(result.stdout.strip(), "Line budget: no host folder found.")
                self.assertEqual(result.returncode, int(mode == "--check"))
                self.assertEqual(list(self.home.iterdir()), [])

    def test_codex_home_selects_both_codex_files(self) -> None:
        configured = self.home / "settings elsewhere"
        configured.mkdir()
        self.env["CODEX_HOME"] = str(configured)
        self.decide("approved")
        installed = self.run_script("--ensure").stdout
        self.assertTrue((configured / "hooks.json").is_file(), "no hooks in configured home")
        self.assertEqual(set(json.loads((configured / "hooks.json").read_bytes())["hooks"]), {"SessionStart", "Stop"})
        self.assertIn(b"delta-loc-budget.md", (configured / "AGENTS.md").read_bytes())
        self.assertEqual(list((self.home / ".codex").iterdir()), [])
        self.assertIn("trust both entries", installed)
        self.assertEqual(self.run_script("--ensure").stdout, "")
        self.assertIn("already wired everywhere", self.run_script("--check").stdout)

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
        spaced_rule = any(c.isspace() for c in str(rule))
        if os.name == "nt" or spaced_rule:
            changes = self.run_script("--ensure").stdout
            self.assertEqual(changes.count("installed: "), 3 * (os.name == "nt") + int(spaced_rule), changes)
            after = self.snapshot()
            changed = set()
            if os.name == "nt":
                settings = os.path.join(".claude", "settings.json")
                changed.add(settings)
                data = json.loads(after[settings])
                for groups in data["hooks"].values():
                    hook = groups[0]["hooks"][0]
                    executable, script, action, host = shlex.split(hook["command"])
                    self.assertEqual((executable, Path(script), action, host), ("python3", CHECKER.resolve(), "hook", "claude"))
                    hook["command"] = old_form
                self.assertEqual(data, json.loads(before[settings]))
            if spaced_rule:
                pointer = os.path.join(".claude", "CLAUDE.md")
                changed.add(pointer)
                self.assertEqual(after[pointer], f"# Coding tasks\n\nBefore any coding task, read {rule} and follow it.\n".encode())
            for name in changed:
                self.assertEqual(after[name + ".bak-loc-budget"], before[name])
            self.assertEqual({name for name in before.keys() | after.keys() if before.get(name) != after.get(name)},
                             changed | {name + ".bak-loc-budget" for name in changed})
            before = after
        self.assertEqual(self.run_script().stdout, "")
        self.assertEqual(self.snapshot(), before)

    def test_hook_command_names_the_interpreter(self) -> None:
        self.decide("approved")
        self.run_script()
        for name, host in (("settings.json", "claude"), ("hooks.json", "codex")):
            folder = self.home / (".claude" if host == "claude" else ".codex")
            data = json.loads((folder / name).read_text(encoding="utf-8"))
            for event, groups in data["hooks"].items():
                command = groups[0]["hooks"][0]["command"]
                if "'" in str(CHECKER.resolve()):
                    interpreter, script, action, target = shlex.split(command)
                    self.assertEqual((interpreter, Path(script), action, target), ("python3", CHECKER.resolve(), "hook", host))
                    shell = "powershell" if os.name == "nt" and host == "codex" else "bash"
                    with self.subTest(host=host, event=event, shell=shell):  # a missing shell skips only its own run
                        result = self.shell_command(shell, command, {"session_id": host, "hook_event_name": "SessionStart"})
                        self.assertEqual(result.returncode, 0, result.stderr)
                        self.assertTrue((Path(self.env["LOC_BUDGET_STATE"]) / (host + ".json")).is_file())
                else:
                    self.assertEqual(shlex.split(command), ["python3", str(CHECKER.resolve()), "hook", host])
                    self.assertTrue(command.startswith(f"python3 '{CHECKER.resolve()}'") or " " not in str(CHECKER), command)

    def copy_installer(self, base: Path) -> Path:
        scripts = base / "skills" / "run-coding-session" / "scripts"
        scripts.mkdir(parents=True)
        for name in ("install_loc_budget.py", "loc_budget.py", "observe_repo.py"):
            shutil.copy(SCRIPT.with_name(name), scripts / name)
        return scripts / SCRIPT.name

    def shell_command(self, shell: str, command: str, event: dict | None = None) -> subprocess.CompletedProcess:
        env = {**self.env, "PYTHONIOENCODING": "utf-8"}
        if shell == "powershell":
            args = [shell, "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", "-"]
            if event:
                env["BUDGET_TEST_EVENT"] = json.dumps(event)
                command = "$env:BUDGET_TEST_EVENT | " + command
            stdin = command + "\nexit $LASTEXITCODE\n"
        else:
            path, tried = posix_shell()
            if path is None:
                self.skipTest(f"needs a working POSIX shell, and none was found: {tried}")
            args = [path, "--noprofile", "--norc", "-c", command]
            stdin = json.dumps(event) if event else ""
        return subprocess.run(args, input=stdin, capture_output=True, text=True, encoding="utf-8", env=env)

    def test_printed_approval_runs_in_an_apostrophe_checkout(self) -> None:
        installer = self.copy_installer(self.root / "operator's copy")
        for shell in (("bash", "powershell") if os.name == "nt" else ("bash",)):
            with self.subTest(shell=shell):
                self.record.unlink(missing_ok=True)
                ask = subprocess.run(["python3", str(installer), "--ensure"], capture_output=True,
                                     text=True, check=True, env=self.env)
                command = ask.stdout.split("with `", 1)[1].split(" --approve N --by NAME`", 1)[0]
                result = self.shell_command(shell, command + " --approve 17 --by Fixture")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(json.loads(self.record.read_bytes())["budget"], 17)

    def test_legacy_hook_is_checked_and_migrated_in_place(self) -> None:
        installer = self.copy_installer(self.root / "operator copy")
        self.decide("approved")
        cli = ["python3", str(installer)]
        subprocess.run(cli, capture_output=True, check=True, env=self.env)
        expected = {}
        for host, name in (("claude", "settings.json"), ("codex", "hooks.json")):
            path = self.home / ("." + host) / name
            settings = json.loads(path.read_bytes())
            old = f"{shlex.quote(str(installer.with_name('loc_budget.py')))} hook {host}"
            for groups in settings["hooks"].values():
                group = groups[0]
                group["hooks"][0]["timeout"] = 17
                group["hooks"].insert(0, {"type": "command", "command": "echo keep"})
            expected[path] = json.loads(json.dumps(settings))
            for groups in settings["hooks"].values():
                groups[0]["hooks"][1]["command"] = old
            path.write_text(json.dumps(settings), encoding="utf-8")
            if os.name != "nt":
                expected[path] = settings
        before = self.snapshot()
        check = subprocess.run([*cli, "--check"], capture_output=True, text=True, env=self.env)
        with self.subTest(mode="check"):
            self.assertEqual(check.returncode, int(os.name == "nt"), check.stdout)
            self.assertEqual(self.snapshot(), before)
        subprocess.run([*cli, "--ensure"], capture_output=True, check=True, env=self.env)
        for path, settings in expected.items():
            with self.subTest(file=path.name):
                self.assertEqual(json.loads(path.read_bytes()), settings)
        if os.name != "nt":
            self.assertEqual(self.snapshot(), before)
        check = subprocess.run([*cli, "--check"], capture_output=True, text=True, env=self.env)
        self.assertEqual(check.returncode, 0, check.stdout)
        self.assertIn("already wired everywhere", check.stdout)

    def test_apostrophe_checkout_installs_one_runnable_hook_per_event(self) -> None:
        installer = self.copy_installer(self.root / "operator's copy")
        self.decide("approved")
        for number in range(3):
            result = subprocess.run(["python3", str(installer), "--ensure"], capture_output=True,
                                    text=True, check=True, env=self.env)
            if number:
                with self.subTest(ensure=number + 1):
                    self.assertEqual(result.stdout, "")
        check = subprocess.run(["python3", str(installer), "--check"], capture_output=True, text=True, env=self.env)
        with self.subTest(mode="check"):
            self.assertEqual(check.returncode, 0, check.stdout)
            self.assertIn("already wired everywhere", check.stdout)
        for host, filename in (("claude", "settings.json"), ("codex", "hooks.json")):
            data = json.loads((self.home / ("." + host) / filename).read_bytes())
            for event, groups in data["hooks"].items():
                hooks = [hook for group in groups for hook in group["hooks"]]
                with self.subTest(host=host, event=event):
                    self.assertEqual(len(hooks), 1)
                for shell in (("bash", "powershell") if os.name == "nt" else ("bash",)):
                    session = f"{shell}-{host}"
                    with self.subTest(shell=shell, host=host, event=event):  # a missing shell skips only its own run
                        result = self.shell_command(shell, hooks[0]["command"], {
                            "session_id": session, "hook_event_name": event, "cwd": str(self.home),
                        })
                        self.assertEqual(result.returncode, 0, result.stderr)
                        self.assertEqual(result.stdout, "")
                        self.assertTrue((Path(self.env["LOC_BUDGET_STATE"]) / (session + ".json")).is_file())

    def test_earlier_interpreter_form_in_an_apostrophe_checkout_is_recognised(self) -> None:
        # An earlier release wrote `python3 '<path>' hook <host>`. In a checkout whose path holds an
        # apostrophe that quoting differs from today's: never a second entry, and on Windows, where
        # PowerShell runs the Codex hooks, each one is rewritten to the form a fresh install writes.
        installer = self.copy_installer(self.root / "operator's copy")
        checker = installer.with_name("loc_budget.py")
        cli = ["python3", str(installer)]
        self.decide("approved")
        subprocess.run(cli, capture_output=True, check=True, env=self.env)
        files = {self.home / ".claude" / "settings.json": "claude", self.home / ".codex" / "hooks.json": "codex"}
        fresh = {path: json.loads(path.read_bytes()) for path in files}
        for path, host in files.items():
            earlier = f"python3 {shlex.quote(str(checker))} hook {host}"
            data = json.loads(path.read_bytes())
            for groups in data["hooks"].values():
                self.assertNotEqual(groups[0]["hooks"][0]["command"], earlier)
                groups[0]["hooks"][0]["command"] = earlier
            path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        before = self.snapshot()
        check = subprocess.run([*cli, "--check"], capture_output=True, text=True, env=self.env)
        self.assertEqual(check.returncode, int(os.name == "nt"), check.stdout)
        self.assertEqual(self.snapshot(), before)
        ensure = subprocess.run([*cli, "--ensure"], capture_output=True, text=True, check=True, env=self.env)
        self.assertEqual(ensure.stdout.count("installed: "), 5 * (os.name == "nt"), ensure.stdout)
        after = self.snapshot()
        for path in files:
            for event, groups in json.loads(path.read_bytes())["hooks"].items():
                with self.subTest(file=path.name, event=event):
                    self.assertEqual(len([hook for group in groups for hook in group["hooks"]]), 1)
            if os.name == "nt":
                self.assertEqual(json.loads(path.read_bytes()), fresh[path])
                name = str(path.relative_to(self.home))
                self.assertEqual(after[name + ".bak-loc-budget"], before[name])
        if os.name != "nt":
            self.assertEqual(after, before)
        check = subprocess.run([*cli, "--check"], capture_output=True, text=True, env=self.env)
        self.assertEqual(check.returncode, 0, check.stdout)

    def test_rule_pointer_is_a_sentence_when_the_path_holds_a_space(self) -> None:
        root = self.root
        self.decide("approved")
        for base, form in ((root / "my repo", "Before any coding task, read {} and follow it."), (root / "plain", "@{}")):
            installer = self.copy_installer(base)
            scripts = installer.parent
            cli, env, source = ["python3", str(installer)], self.env, None
            if form == "@{}" and any(c.isspace() for c in str(root)):
                # The entire temp tree contains whitespace. Give the same source a virtual filename
                # for the space-free case. The modules, home and working directory stay in the fixture.
                scripts = Path(root.anchor) / "fixture" / "scripts"
                loader = "import sys\n__file__ = sys.argv.pop(1)\nexec(compile(sys.stdin.buffer.read(), __file__, 'exec'))"
                cli = ["python3", "-c", loader, str(scripts / installer.name)]
                env, source = {**self.env, "PYTHONPATH": str(installer.parent)}, installer.read_bytes()
            (self.home / ".claude" / "CLAUDE.md").unlink(missing_ok=True)
            for args in ((), ("--check",)):  # the check then finds the pointer in that form installed
                result = subprocess.run([*cli, *args], input=source, capture_output=True, cwd=base, env=env)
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

    def test_rule_pointers_preserve_existing_bytes_and_line_endings(self) -> None:
        installer = self.copy_installer(self.root / "spaced copy")
        rule = installer.parent.parent / "references" / "delta-loc-budget.md"
        sentence = f"Before any coding task, read {rule} and follow it.".encode()
        self.decide("approved")
        for ending in (b"\r\n", b"\n", b"\r"):
            self.fresh_home()
            prefix = b"\xef\xbb\xbf# Existing" + ending + "Résumé\t".encode() + ending
            paths = [self.home / ".claude" / "CLAUDE.md", self.home / ".codex" / "AGENTS.md"]
            for path in paths:
                path.write_bytes(prefix)
            subprocess.run(["python3", str(installer)], capture_output=True, check=True, env=self.env)
            suffix = ending.join([b"", b"# Coding tasks", b"", sentence, b""])
            for path in paths:
                with self.subTest(file=path.name, ending=ending):
                    self.assertEqual(path.read_bytes(), prefix + suffix)
                    self.assertEqual(path.with_name(path.name + ".bak-loc-budget").read_bytes(), prefix)
        old = self.home / ".claude" / "CLAUDE.md"
        old.write_bytes(b"\xef\xbb\xbf@" + str(rule).encode() + b"\r\n# Other\n")
        subprocess.run(["python3", str(installer)], capture_output=True, check=True, env=self.env)
        self.assertEqual(old.read_bytes(), b"\xef\xbb\xbf" + sentence + b"\r\n# Other\n")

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

    def test_a_declined_record_stays_silent_whatever_line_budget_holds(self) -> None:
        entry = SCRIPT.resolve().parents[3] / "scripts" / "loc-budget-ensure"
        for decision, value in ((None, "0"), (None, "abc"), ("declined", "0"), ("declined", "abc"), ("approved", "0")):
            with self.subTest(decision=decision, value=value):
                self.record.unlink(missing_ok=True)
                if decision:
                    self.decide(decision)
                self.env["LOC_BUDGET"] = value
                result = subprocess.run(["python3", str(entry)], capture_output=True, text=True, env=self.env, check=False)
                self.assertEqual(result.returncode, 0, result.stderr)
                if decision == "declined":
                    self.assertEqual((result.stdout, result.stderr), ("", ""))
                else:
                    self.assertEqual(len(result.stderr.splitlines()), 1, result.stderr)
                    self.assertIn(f"LOC_BUDGET={value!r} ignored", result.stderr)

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

    def test_failed_decision_preserves_the_record_and_directory(self) -> None:
        self.decide("approved", 37)
        before = self.record.read_bytes()
        backup = self.record.with_name(self.record.name + ".bak-loc-budget")
        backup.mkdir()
        for args in (("--approve", "5"), ("--decline",)):
            with self.subTest(args=args):
                result = subprocess.run(["python3", str(SCRIPT), *args], capture_output=True, env=self.env)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(self.record.read_bytes(), before)
                self.assertEqual(set(self.record.parent.iterdir()), {self.record, backup})
                self.assertEqual(self.snapshot(), {})

    @unittest.skipUnless(os.name == "nt", "Windows enforces byte-range locks on the record")
    def test_locked_decision_survives_approve_and_decline(self) -> None:
        import msvcrt

        for args in (("--approve", "5"), ("--decline",)):
            with self.subTest(args=args):
                self.decide("approved", 37)
                before = self.record.read_bytes()
                with self.record.open("r+b") as handle:
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                    result = subprocess.run(["python3", str(SCRIPT), *args], capture_output=True, env=self.env)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(self.record.read_bytes(), before)
                self.assertEqual(list(self.record.parent.iterdir()), [self.record])
                self.assertEqual(self.snapshot(), {})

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
        real = self.root / "dotfiles" / "settings.json"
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
        copy = self.root / "copy"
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
