from __future__ import annotations

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from guard_testing import assert_cases, shell_outcome, use_config  # noqa: E402

GUARDS = ["files_guard", "dbt_guard"]
TARGETS = {"dev_targets": ["dev"], "read_only_targets": ["prod"]}
DATA_ALLOWED = {"data_access": "allowed"}

# These hold under both data policies.
COMMON_CASES = [
    # Local commands need no target.
    ("dbt --version", "pass"),
    ("dbt parse", "pass"),
    ("dbt ls --select tag:daily --resource-type model", "pass"),
    ("dbt list -s +orders", "pass"),
    ("dbt deps", "pass"),
    ("dbt debug", "pass"),
    ("dbt run --help", "pass"),
    # Compile and docs connect, so they want a known target.
    ("dbt compile --target dev", "pass"),
    ("dbt compile -t prod -s orders", "pass"),
    ("dbt docs generate --target dev", "pass"),
    ("DBT_TARGET=dev dbt compile", "pass"),
    ("dbt compile", "ask"),
    ("dbt compile --target staging", "ask"),
    # Building: follows the policy in dev, denied elsewhere.
    ("dbt run --target dev -s orders", "ask"),
    ("dbt build --target dev", "ask"),
    ("dbt seed -t dev", "ask"),
    ("dbt snapshot --target dev", "ask"),
    ("dbt run-operation grant_select --target dev", "ask"),
    ("dbt run --target dev --full-refresh", "ask"),
    ("uv run dbt run --target dev", "ask"),
    ("poetry run dbt build -t dev", "ask"),
    ("cd transform && dbt run --target dev", "ask"),
    ("dbt run --target prod", "deny"),
    ("dbt build -t prod -s orders", "deny"),
    ("uv run dbt run --target prod", "deny"),
    ("dbt run", "deny"),
    ("dbt run -s orders", "deny"),
    ("dbt build --target staging", "deny"),
    ("dbt retry", "deny"),
    # Other.
    ("dbt docs serve", "ask"),
    ("dbt init my_project", "ask"),
    ("DBT_ENV_SECRET_PASSWORD=x dbt run --target dev", "deny"),
    ("bash -c 'dbt run --target prod'", "deny"),
    ("echo orders | xargs dbt run --target dev -s", "deny"),
    ("cat ~/.dbt/profiles.yml", "deny"),
    ("pip install dbt-core", "pass"),
]
STRICT_CASES = [
    ("dbt show --select orders --target dev", "ask"),
    ("dbt test --target dev", "ask"),
    ("dbt source freshness --target dev", "ask"),
]
DATA_ALLOWED_CASES = [
    ("dbt show --select orders --limit 5 --target dev", "pass"),
    ("dbt show --inline 'select 1' --target prod", "pass"),
    ("dbt show --select orders", "ask"),
    ("dbt test --target dev", "pass"),
    ("dbt test --target dev -s orders", "pass"),
    ("dbt source freshness --target dev", "pass"),
    ("dbt test --target prod", "ask"),
    ("dbt test", "ask"),
]


class CommandTests(unittest.TestCase):
    def test_strict_policy(self) -> None:
        use_config(GUARDS, dbt=TARGETS)
        assert_cases(self, COMMON_CASES)
        assert_cases(self, STRICT_CASES)

    def test_data_allowed_policy(self) -> None:
        use_config(GUARDS, dbt=TARGETS, policies=DATA_ALLOWED)
        assert_cases(self, COMMON_CASES)
        assert_cases(self, DATA_ALLOWED_CASES)

    def test_changes_denied_policy(self) -> None:
        use_config(GUARDS, dbt=TARGETS, policies={"changes": "deny"})
        self.assertEqual(shell_outcome("dbt run --target dev"), "deny")
        self.assertEqual(shell_outcome("dbt compile --target dev"), "pass")


if __name__ == "__main__":
    unittest.main()
