from __future__ import annotations

import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from guard_testing import assert_cases, shell_outcome, use_config, write_file  # noqa: E402

GUARDS = ["files_guard", "databricks_guard"]
WORKSPACES = {
    "dev_profiles": ["dev"],
    "dev_targets": ["dev"],
    "read_only_profiles": ["prod-ro"],
    "read_only_targets": ["prod"],
}

STRICT_CASES = [
    # Metadata reads in dev pass.
    ("databricks clusters list --profile dev", "pass"),
    ("databricks -p dev tables get main.sales.orders", "pass"),
    ("databricks tables list main sales --profile dev -o json", "pass"),
    ("databricks schemas list main --profile dev", "pass"),
    ("databricks grants get table main.s.t --profile dev", "pass"),
    ("databricks jobs get-run 123 --profile dev", "pass"),
    ("databricks jobs list-runs --job-id 5 --limit 10 --profile dev", "pass"),
    ("databricks pipelines list-pipeline-events abc --profile dev", "pass"),
    ("databricks clusters events 0123 --profile dev", "pass"),
    ("DATABRICKS_CONFIG_PROFILE=dev databricks current-user me", "pass"),
    ("databricks workspace export /Users/me/nb --profile dev", "pass"),
    ("databricks workspace export /Users/me/nb --format SOURCE --profile dev", "pass"),
    ("databricks fs ls dbfs:/mnt --profile dev", "pass"),
    ("databricks api get /api/2.1/unity-catalog/tables/main.sales.orders --profile dev", "pass"),
    ("databricks tables get main.s.t --profile dev -o json | jq '.columns[].name'", "pass"),
    ("databricks bundle validate -t dev", "pass"),
    ("databricks bundle summary -t dev", "pass"),
    ("databricks auth profiles", "pass"),
    ("databricks --version", "pass"),
    ("databricks clusters --help", "pass"),
    ("databricks secrets list-scopes --profile dev", "pass"),
    # Wrong or missing workspace.
    ("databricks clusters list", "deny"),
    ("databricks clusters list --profile other", "deny"),
    ("databricks clusters list --host https://adb-1.azuredatabricks.net", "deny"),
    ("DATABRICKS_HOST=https://x DATABRICKS_TOKEN=abc databricks clusters list", "deny"),
    ("export DATABRICKS_TOKEN=abc", "deny"),
    ("databricks bundle validate", "ask"),
    ("databricks bundle deploy -t staging", "ask"),
    # Credentials.
    ("databricks auth token --profile dev", "deny"),
    ("databricks secrets get-secret scope key --profile dev", "deny"),
    ("databricks api get /api/2.0/secrets/get --profile dev", "deny"),
    # Data reads ask.
    ("databricks fs cat dbfs:/mnt/file.txt --profile dev", "ask"),
    ("databricks jobs get-run-output 123 --profile dev", "ask"),
    ("databricks workspace export /Users/me/nb --format JUPYTER --profile dev", "ask"),
    ("databricks api post /api/2.0/sql/statements --json @q.json --profile dev", "ask"),
    ("databricks api get /api/2.0/sql/statements/abc --profile dev", "ask"),
    ("databricks experimental aitools tools query 'select 1' --profile dev", "ask"),
    # Creating, changing and running ask.
    ("databricks clusters start 0123 --profile dev", "ask"),
    ("databricks jobs run-now 5 --profile dev", "ask"),
    ("databricks jobs create --json @job.json --profile dev", "ask"),
    ("databricks bundle deploy -t dev", "ask"),
    ("databricks workspace import /Users/me/nb --file nb.py --profile dev", "ask"),
    ("databricks sync . /Workspace/x --profile dev", "ask"),
    ("databricks api post /api/2.1/jobs/create --json @job.json --profile dev", "ask"),
    ("databricks auth login --host https://adb-1.azuredatabricks.net --profile dev", "ask"),
    # Indirection.
    ("bash -c 'databricks clusters list --profile dev'", "deny"),
    ("echo 1 | xargs databricks clusters delete --profile dev", "deny"),
    ("echo $(databricks auth token --profile dev)", "deny"),
    # Code that connects to the workspace.
    ("python -c 'from databricks.connect import DatabricksSession'", "ask"),
    ("python -c 'print(1)'", "pass"),
    ("DATABRICKS_CONFIG_PROFILE=dev python script.py", "ask"),
    ("dbsqlcli -e 'select 1'", "ask"),
    ("pip install databricks-connect", "pass"),
]
READ_ONLY_CASES = [
    ("databricks clusters list --profile prod-ro", "pass"),
    ("databricks tables get main.s.t --profile prod-ro", "pass"),
    ("databricks bundle validate -t prod", "pass"),
    ("databricks jobs run-now 5 --profile prod-ro", "deny"),
    ("databricks bundle deploy -t prod", "deny"),
    ("databricks api post /api/2.1/jobs/create --json @j.json --profile prod-ro", "deny"),
    ("databricks fs cat dbfs:/x --profile prod-ro", "ask"),
]
DATA_ALLOWED_CASES = [
    ("databricks fs cat dbfs:/mnt/file.txt --profile dev", "pass"),
    ("databricks jobs get-run-output 123 --profile dev", "pass"),
    ("databricks workspace export /Users/me/nb --format JUPYTER --profile dev", "pass"),
    ("databricks api get /api/2.0/sql/statements/abc --profile dev", "pass"),
    ("databricks api post /api/2.0/sql/statements --json @q.json --profile dev", "ask"),
    ("databricks experimental aitools tools query 'select 1' --profile dev", "ask"),
    ("python -c 'from databricks.connect import DatabricksSession'", "pass"),
    ("dbsqlcli -e 'select 1'", "pass"),
    ("databricks jobs run-now 5 --profile dev", "ask"),
    ("databricks auth token --profile dev", "deny"),
    ("databricks fs cat dbfs:/x --profile prod-ro", "pass"),
    ("databricks api post /api/2.0/sql/statements --json @q.json --profile prod-ro", "deny"),
]


class CommandTests(unittest.TestCase):
    def test_strict_policy(self) -> None:
        use_config(GUARDS, databricks=WORKSPACES)
        assert_cases(self, STRICT_CASES)

    def test_read_only_workspace(self) -> None:
        use_config(GUARDS, databricks=WORKSPACES)
        assert_cases(self, READ_ONLY_CASES)

    def test_reviewed_statements(self) -> None:
        use_config(GUARDS, databricks=WORKSPACES, policies={"data_access": "ask"})
        submit = "databricks api post /api/2.0/sql/statements --json @q.json"
        assert_cases(self, [
            (f"{submit} --profile dev", "ask"),
            (f"{submit} --profile prod-ro", "deny"),
            (f"{submit} --profile unknown", "deny"),
            ("databricks api get /api/2.0/sql/statements/abc --profile dev", "ask"),
            ("databricks tables get main.s.t --profile dev", "pass"),
            ("databricks fs cat dbfs:/x --profile dev", "ask"),
        ])
        use_config(GUARDS, databricks=WORKSPACES, policies={"data_access": "ask", "changes": "deny"})
        self.assertEqual(shell_outcome(f"{submit} --profile dev"), "deny")

    def test_data_allowed_policy(self) -> None:
        use_config(GUARDS, databricks=WORKSPACES, policies={"data_access": "allowed"})
        assert_cases(self, DATA_ALLOWED_CASES)

    def test_changes_denied_policy(self) -> None:
        use_config(GUARDS, databricks=WORKSPACES, policies={"changes": "deny"})
        self.assertEqual(shell_outcome("databricks jobs run-now 5 --profile dev"), "deny")
        self.assertEqual(shell_outcome("databricks clusters list --profile dev"), "pass")

    def test_no_workspace_configured(self) -> None:
        use_config(GUARDS)
        self.assertEqual(shell_outcome("databricks clusters list --profile dev"), "deny")


class CodeScanTests(unittest.TestCase):
    def setUp(self) -> None:
        use_config(GUARDS, databricks=WORKSPACES)
        self.folder = tempfile.TemporaryDirectory()
        self.cwd = self.folder.name
        connect_code = "from databricks.connect import DatabricksSession\nspark = DatabricksSession.builder.getOrCreate()\n"
        local_code = "from pyspark.sql import SparkSession\nspark = SparkSession.builder.master('local[2]').getOrCreate()\n"
        write_file(os.path.join(self.cwd, "connect_job.py"), connect_code)
        write_file(os.path.join(self.cwd, "local_job.py"), local_code)
        os.mkdir(os.path.join(self.cwd, "tests"))
        write_file(os.path.join(self.cwd, "tests", "test_local.py"), local_code)
        os.mkdir(os.path.join(self.cwd, "integration"))
        write_file(os.path.join(self.cwd, "integration", "test_remote.py"), connect_code)

    def tearDown(self) -> None:
        self.folder.cleanup()

    def test_script_that_connects_asks(self) -> None:
        self.assertEqual(shell_outcome("python connect_job.py", cwd=self.cwd), "ask")
        self.assertEqual(shell_outcome("uv run python connect_job.py", cwd=self.cwd), "ask")

    def test_local_spark_script_passes(self) -> None:
        self.assertEqual(shell_outcome("python local_job.py", cwd=self.cwd), "pass")

    def test_pytest_targets(self) -> None:
        self.assertEqual(shell_outcome("pytest tests", cwd=self.cwd), "pass")
        self.assertEqual(shell_outcome("pytest tests/test_local.py::test_x", cwd=self.cwd), "pass")
        self.assertEqual(shell_outcome("pytest integration", cwd=self.cwd), "ask")
        self.assertEqual(shell_outcome("pytest", cwd=self.cwd), "ask")
        self.assertEqual(shell_outcome("uv run pytest -q", cwd=self.cwd), "ask")

    def test_cd_changes_scan_folder(self) -> None:
        self.assertEqual(shell_outcome("cd tests && pytest", cwd=self.cwd), "pass")

    def test_scan_is_off_when_data_is_allowed(self) -> None:
        use_config(GUARDS, databricks=WORKSPACES, policies={"data_access": "allowed"})
        self.assertEqual(shell_outcome("python connect_job.py", cwd=self.cwd), "pass")


if __name__ == "__main__":
    unittest.main()
