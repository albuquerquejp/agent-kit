from __future__ import annotations

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from guard_testing import assert_cases, shell_outcome, use_config  # noqa: E402

GUARDS = ["files_guard", "airflow_guard"]
DATA_ALLOWED = {"data_access": "allowed"}
API = "http://localhost:8080/api/v1"

# These hold under both data policies.
COMMON_CASES = [
    # Reads.
    ("airflow version", "pass"),
    ("airflow info", "pass"),
    ("airflow dags list", "pass"),
    ("airflow dags list-import-errors", "pass"),
    ("airflow dags list-runs -d my_dag --state failed", "pass"),
    ("airflow dags next-execution my_dag", "pass"),
    ("airflow tasks list my_dag --tree", "pass"),
    ("airflow tasks states-for-dag-run my_dag 2025-01-01", "pass"),
    ("airflow tasks render my_dag my_task 2025-01-01", "pass"),
    ("airflow variables list", "pass"),
    ("airflow pools list", "pass"),
    ("airflow providers list", "pass"),
    ("airflow dags --help", "pass"),
    ("docker compose exec scheduler airflow dags list", "pass"),
    ("astro dev parse", "pass"),
    ("astro dev pytest", "pass"),
    ("astro dev run dags list", "pass"),
    # Secrets.
    ("airflow connections list", "deny"),
    ("airflow connections get my_conn", "deny"),
    ("airflow connections export out.json", "deny"),
    ("airflow variables get API_KEY", "deny"),
    ("airflow variables export vars.json", "deny"),
    ("airflow config get-value database sql_alchemy_conn", "deny"),
    ("astro dev run connections list", "deny"),
    ("docker compose exec scheduler airflow variables get API_KEY", "deny"),
    # Running tasks and changing state.
    ("airflow dags test my_dag 2025-01-01", "ask"),
    ("airflow tasks test my_dag my_task 2025-01-01", "ask"),
    ("airflow dags trigger my_dag", "ask"),
    ("airflow dags pause my_dag", "ask"),
    ("airflow dags unpause my_dag", "ask"),
    ("airflow dags backfill my_dag -s 2025-01-01 -e 2025-01-05", "ask"),
    ("airflow tasks clear my_dag -y", "ask"),
    ("airflow variables set KEY value", "ask"),
    ("airflow connections add my_conn --conn-uri x", "ask"),
    ("airflow db reset -y", "ask"),
    ("airflow standalone", "ask"),
    ("docker compose exec scheduler airflow dags trigger my_dag", "ask"),
    ("astro dev run dags trigger my_dag", "ask"),
    ("astro dev start", "ask"),
    ("astro deploy", "ask"),
    ("AIRFLOW_CONN_MY_DB='postgres://u:p@h/db' airflow dags list", "ask"),
    ("bash -c 'airflow dags trigger my_dag'", "deny"),
    ("echo my_dag | xargs airflow dags trigger", "deny"),
    # REST API on a configured host.
    (f"curl -s {API}/dags", "pass"),
    (f"curl -s {API}/dags/my_dag/dagRuns?limit=5", "pass"),
    (f"curl -s {API}/variables", "deny"),
    (f"curl -s {API}/connections/my_conn", "deny"),
    (f"curl -s {API}/config", "deny"),
    (f"curl -s -X POST {API}/dags/my_dag/dagRuns -d '{{}}'", "ask"),
    (f"curl -s {API}/dags/my_dag/dagRuns --json '{{}}'", "ask"),
    (f"curl -s -X PATCH {API}/dags/my_dag?update_mask=is_paused -d x", "ask"),
    (f"http POST {API}/dags/my_dag/dagRuns", "ask"),
    (f"http {API}/dags", "pass"),
    # Other APIs are not this guard's business.
    ("curl -s -X POST https://example.com/api/v1/items -d x", "pass"),
    ("pip install apache-airflow", "pass"),
]
STRICT_CASES = [
    (f"curl -s {API}/dags/d/dagRuns/r/taskInstances/t/logs/1", "ask"),
    (f"curl -s {API}/dags/d/dagRuns/r/taskInstances/t/xcomEntries", "ask"),
    ("astro dev logs", "ask"),
]
DATA_ALLOWED_CASES = [
    (f"curl -s {API}/dags/d/dagRuns/r/taskInstances/t/logs/1", "pass"),
    (f"curl -s {API}/dags/d/dagRuns/r/taskInstances/t/xcomEntries", "pass"),
    ("astro dev logs", "pass"),
]


class CommandTests(unittest.TestCase):
    def test_strict_policy(self) -> None:
        use_config(GUARDS)
        assert_cases(self, COMMON_CASES)
        assert_cases(self, STRICT_CASES)

    def test_data_allowed_policy(self) -> None:
        use_config(GUARDS, policies=DATA_ALLOWED)
        assert_cases(self, COMMON_CASES)
        assert_cases(self, DATA_ALLOWED_CASES)

    def test_changes_denied_policy(self) -> None:
        use_config(GUARDS, policies={"changes": "deny"})
        self.assertEqual(shell_outcome("airflow dags trigger my_dag"), "deny")
        self.assertEqual(shell_outcome("airflow dags list"), "pass")

    def test_configured_api_hosts(self) -> None:
        use_config(GUARDS, airflow={"api_hosts": ["airflow.internal.example"]})
        remote = "https://airflow.internal.example/api/v1"
        self.assertEqual(shell_outcome(f"curl -s {remote}/dags"), "pass")
        self.assertEqual(shell_outcome(f"curl -s -X POST {remote}/dags/d/dagRuns -d x"), "ask")
        self.assertEqual(shell_outcome(f"curl -s {remote}/variables"), "deny")
        self.assertEqual(shell_outcome(f"curl -s -X POST {API}/dags/d/dagRuns -d x"), "pass")


if __name__ == "__main__":
    unittest.main()
