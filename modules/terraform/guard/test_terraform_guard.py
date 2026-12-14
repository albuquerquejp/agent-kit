from __future__ import annotations

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from guard_testing import assert_cases, shell_outcome, use_config  # noqa: E402

GUARDS = ["files_guard", "terraform_guard"]

STRICT_CASES = [
    ("terraform validate", "pass"),
    ("terraform fmt -check", "pass"),
    ("terraform version", "pass"),
    ("terraform state list", "pass"),
    ("terraform plan", "ask"),
    ("terraform init", "ask"),
    ("terraform fmt", "ask"),
    ("terraform apply", "ask"),
    ("terraform destroy", "ask"),
    ("tofu state rm x.y", "ask"),
    ("terraform apply -auto-approve", "deny"),
    ("bash -c 'terraform apply'", "deny"),
]


class CommandTests(unittest.TestCase):
    def test_strict_policy(self) -> None:
        use_config(GUARDS)
        assert_cases(self, STRICT_CASES)

    def test_changes_denied_policy(self) -> None:
        use_config(GUARDS, policies={"changes": "deny"})
        self.assertEqual(shell_outcome("terraform apply"), "deny")
        self.assertEqual(shell_outcome("terraform plan"), "ask")
        self.assertEqual(shell_outcome("terraform validate"), "pass")


if __name__ == "__main__":
    unittest.main()
