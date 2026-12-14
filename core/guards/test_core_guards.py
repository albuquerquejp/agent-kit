from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import guard_config  # noqa: E402
from guard_testing import assert_cases, outcome_of, shell_outcome, tool_outcome, use_config, write_file  # noqa: E402

CORE_GUARDS = ["files_guard", "github_guard"]

GIT_CASES = [
    ("git status", "pass"),
    ("git diff HEAD~1", "pass"),
    ("git switch -c feature-x --no-track origin/develop", "pass"),
    ("git add -A", "pass"),
    ("git commit -m x", "deny"),
    ("git push origin HEAD", "deny"),
    ("git rebase main", "deny"),
    ("git reset --hard HEAD~1", "deny"),
    ("git rebase --abort", "pass"),
    ("git pull --ff-only", "pass"),
    ("git pull", "deny"),
    ("cd /tmp/scratch && git commit -m x", "pass"),
    ("git -C /tmp/scratch commit -m x", "pass"),
    ("bash -c 'git push'", "deny"),
    ("echo x | xargs git push", "deny"),
]
GH_CASES = [
    ("gh pr view 12", "pass"),
    ("gh pr list --state open", "pass"),
    ("gh pr diff 3", "pass"),
    ("gh api repos/o/r/pulls/1/comments", "pass"),
    ("gh pr create --title x --body y", "ask"),
    ("gh api -X POST repos/o/r/pulls/3/reviews --input /tmp/nonexistent-review.json", "ask"),
    ("gh pr merge 12", "deny"),
    ("gh pr review 12 --approve", "deny"),
    ("gh api -X PUT repos/o/r/pulls/1/merge", "deny"),
    ("gh auth token", "deny"),
    ("GH_TOKEN=abc gh pr list", "deny"),
    ("gh secret list", "pass"),
    ("gh secret set NAME --body x", "deny"),
    ("gh repo delete o/r", "deny"),
]
FILE_SHELL_CASES = [
    ("cat ~/.databrickscfg", "deny"),
    ("grep token /home/someone/.azure/msal_token_cache.json", "deny"),
    ("cat ~/.config/gh/hosts.yml", "deny"),
    ("head data/customers.csv", "ask"),
    ("python load.py --input extract.parquet", "ask"),
    ("ls -la data/customers.csv", "pass"),
    ("wc -l data/customers.csv", "pass"),
    ("git add data/seed.csv", "pass"),
    ("git diff data/seed.csv", "ask"),
    ("sed -i s/a/b/ ~/.copilot/hooks/agent_guards/files_guard.py", "ask"),
    ("ls -la", "pass"),
    ("python -c 'print(1)'", "pass"),
]


class GitTests(unittest.TestCase):
    def test_user_makes_every_commit(self) -> None:
        use_config(CORE_GUARDS)
        assert_cases(self, GIT_CASES)
        assert_cases(self, GH_CASES)

    def test_commits_ask(self) -> None:
        use_config(CORE_GUARDS, git={"commits": "ask", "push": "ask"})
        self.assertEqual(shell_outcome("git commit -m x"), "ask")
        self.assertEqual(shell_outcome("git push origin HEAD"), "ask")
        self.assertEqual(shell_outcome("gh pr merge 12"), "deny")

    def test_commits_allowed(self) -> None:
        use_config(CORE_GUARDS, git={"commits": "allow", "push": "ask"})
        self.assertEqual(shell_outcome("git commit -m x"), "pass")
        self.assertEqual(shell_outcome("git rebase main"), "pass")
        self.assertEqual(shell_outcome("git push origin HEAD"), "ask")

    def test_protected_roots_limit_the_rule(self) -> None:
        use_config(CORE_GUARDS, git={"protected_roots": ["/home/someone/work"]})
        self.assertEqual(shell_outcome("git commit -m x", cwd="/home/someone/work/repo"), "deny")
        self.assertEqual(shell_outcome("git commit -m x", cwd="/home/someone/personal/repo"), "pass")
        self.assertEqual(shell_outcome("git push", cwd="/home/someone/personal/repo"), "deny")


class FileTests(unittest.TestCase):
    def setUp(self) -> None:
        use_config(CORE_GUARDS)
        self.folder = tempfile.TemporaryDirectory()
        self.cwd = self.folder.name
        clean = {"cells": [{"cell_type": "code", "source": ["x = 1"], "outputs": []}]}
        dirty = {"cells": [{"cell_type": "code", "source": ["df.show()"], "outputs": [{"text": ["row"]}]}]}
        write_file(os.path.join(self.cwd, "clean.ipynb"), json.dumps(clean))
        write_file(os.path.join(self.cwd, "dirty.ipynb"), json.dumps(dirty))

    def tearDown(self) -> None:
        self.folder.cleanup()

    def test_shell_cases(self) -> None:
        assert_cases(self, FILE_SHELL_CASES)

    def test_source_files_pass(self) -> None:
        self.assertEqual(tool_outcome("view", {"path": "src/job.py"}), "pass")
        edit = {"path": "src/job.py", "old_str": "a", "new_str": "~/.databrickscfg"}
        self.assertEqual(tool_outcome("edit", edit), "pass")

    def test_credential_files_are_denied(self) -> None:
        self.assertEqual(tool_outcome("view", {"path": "~/.databrickscfg"}), "deny")
        self.assertEqual(tool_outcome("view", {"path": "~/.azure/msal_token_cache.json"}), "deny")
        self.assertEqual(tool_outcome("read_file", {"filePath": "~/.config/gh/hosts.yml"}), "deny")
        self.assertEqual(tool_outcome("Read", {"file_path": os.path.expanduser("~/.ssh/id_ed25519")}), "deny")

    def test_guard_files_are_read_only(self) -> None:
        guard_file = os.path.join(HERE, "files_guard.py")
        self.assertEqual(tool_outcome("view", {"path": guard_file}), "pass")
        self.assertEqual(tool_outcome("edit", {"path": guard_file, "old_str": "a", "new_str": "b"}), "deny")
        self.assertEqual(tool_outcome("Edit", {"file_path": guard_file, "old_string": "a", "new_string": "b"}), "deny")
        new_file = os.path.join(HERE, "new.py")
        self.assertEqual(tool_outcome("create", {"path": new_file, "file_text": "x"}), "deny")

    def test_configured_protected_paths(self) -> None:
        use_config(CORE_GUARDS, files={"protected_paths": ["/home/someone/agent-kit/local"]})
        profile = "/home/someone/agent-kit/local/profile.json"
        self.assertEqual(tool_outcome("view", {"path": profile}), "pass")
        self.assertEqual(tool_outcome("edit", {"path": profile, "old_str": "deny", "new_str": "allow"}), "deny")
        self.assertEqual(shell_outcome(f"sed -i s/deny/allow/ {profile}"), "ask")

    def test_data_files_ask(self) -> None:
        self.assertEqual(tool_outcome("view", {"path": "exports/customers.csv"}), "ask")
        self.assertEqual(tool_outcome("view", {"path": "exports/part-0000.parquet"}), "ask")

    def test_notebook_outputs(self) -> None:
        self.assertEqual(tool_outcome("view", {"path": "clean.ipynb"}, cwd=self.cwd), "pass")
        self.assertEqual(tool_outcome("view", {"path": "dirty.ipynb"}, cwd=self.cwd), "ask")
        self.assertEqual(shell_outcome("cat dirty.ipynb", cwd=self.cwd), "ask")
        clear_command = "jupyter nbconvert --clear-output --inplace dirty.ipynb"
        self.assertEqual(shell_outcome(clear_command, cwd=self.cwd), "pass")

    def test_data_allowed_policy(self) -> None:
        use_config(CORE_GUARDS, policies={"data_access": "allowed"})
        self.assertEqual(tool_outcome("view", {"path": "exports/customers.csv"}), "pass")
        self.assertEqual(shell_outcome("head data/customers.csv"), "pass")
        self.assertEqual(tool_outcome("view", {"path": "dirty.ipynb"}, cwd=self.cwd), "pass")
        self.assertEqual(tool_outcome("view", {"path": "~/.databrickscfg"}), "deny")


class PayloadShapeTests(unittest.TestCase):
    def setUp(self) -> None:
        use_config(CORE_GUARDS)

    def test_tool_args_as_json_string(self) -> None:
        arguments = json.dumps({"command": "git push"})
        payload = {"toolName": "bash", "toolArgs": arguments, "cwd": "/home/someone/repo"}
        self.assertEqual(outcome_of(payload), "deny")

    def test_claude_style_payload(self) -> None:
        payload = {"tool_name": "Bash", "tool_input": {"command": "git push"}, "cwd": "/home/someone/repo"}
        self.assertEqual(outcome_of(payload), "deny")

    def test_other_terminal_tool_name(self) -> None:
        payload = {"toolName": "run_in_terminal", "toolArgs": {"command": "git push"}, "cwd": "/home/someone/repo"}
        self.assertEqual(outcome_of(payload), "deny")


class ConfigTests(unittest.TestCase):
    def test_invalid_setting_is_rejected(self) -> None:
        with self.assertRaises(guard_config.ConfigError):
            guard_config.use({"policies": {"data_access": "sometimes"}})

    def test_unknown_guard_asks(self) -> None:
        guard_config.use({"guards": ["missing_guard"]})
        self.assertEqual(shell_outcome("ls"), "ask")


class EntryPointTests(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = tempfile.TemporaryDirectory()
        self.config_path = os.path.join(self.folder.name, "guard_config.json")
        write_file(self.config_path, json.dumps({"guards": CORE_GUARDS}))

    def tearDown(self) -> None:
        self.folder.cleanup()

    def run_hook(self, stdin_text: str, config_path: str) -> dict:
        script = os.path.join(HERE, "run_guards.py")
        command = [sys.executable, script, "--config", config_path]
        result = subprocess.run(command, input=stdin_text, capture_output=True, text=True, check=True)
        return json.loads(result.stdout)

    def test_copilot_output_shape(self) -> None:
        payload = {"toolName": "bash", "toolArgs": {"command": "git push"}, "cwd": "/home/someone/repo"}
        output = self.run_hook(json.dumps(payload), self.config_path)
        self.assertEqual(output["permissionDecision"], "deny")
        self.assertIn("github-guard", output["permissionDecisionReason"])

    def test_claude_style_output_shape(self) -> None:
        payload = {"tool_name": "Bash", "tool_input": {"command": "git push"}, "cwd": "/home/someone/repo"}
        output = self.run_hook(json.dumps(payload), self.config_path)
        self.assertEqual(output["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_no_opinion_is_empty_object(self) -> None:
        payload = {"toolName": "bash", "toolArgs": {"command": "ls"}, "cwd": "/home/someone/repo"}
        self.assertEqual(self.run_hook(json.dumps(payload), self.config_path), {})

    def test_bad_payload_asks(self) -> None:
        output = self.run_hook("not json", self.config_path)
        self.assertEqual(output["permissionDecision"], "ask")

    def test_broken_config_asks(self) -> None:
        broken = os.path.join(self.folder.name, "broken.json")
        write_file(broken, json.dumps({"guards": ["files_guard"], "git": {"commits": "maybe"}}))
        payload = {"toolName": "bash", "toolArgs": {"command": "ls"}, "cwd": "/home/someone/repo"}
        output = self.run_hook(json.dumps(payload), broken)
        self.assertEqual(output["permissionDecision"], "ask")


if __name__ == "__main__":
    unittest.main()
