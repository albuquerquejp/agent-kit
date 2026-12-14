from __future__ import annotations

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from guard_testing import assert_cases, shell_outcome, tool_outcome, use_config  # noqa: E402

# The guard falls back to the AWS_PROFILE of its own process; the cases assume there is none.
os.environ.pop("AWS_PROFILE", None)

GUARDS = ["files_guard", "aws_guard"]
PROFILES = {"dev_profiles": ["sandbox"], "read_only_profiles": ["live"]}
DATA_ALLOWED = {"data_access": "allowed"}

# These hold under both data policies.
COMMON_CASES = [
    # Metadata reads pass on any profile.
    ("aws --version", "pass"),
    ("aws configure list-profiles", "pass"),
    ("AWS_REGION=us-east-1 aws sts get-caller-identity", "pass"),
    ("AWS_PROFILE=live AWS_REGION=us-east-1 aws glue get-table --database-name db --name orders", "pass"),
    ("aws --profile live s3 ls s3://some-bucket/", "pass"),
    ("aws athena get-query-execution --profile live --query-execution-id abc", "pass"),
    ("aws cloudtrail lookup-events --profile live --max-results 5", "pass"),
    ("aws ecs describe-tasks --profile live --cluster c --tasks t", "pass"),
    ("aws ssm get-parameter --name x --profile live", "pass"),
    ("aws mwaa invoke-rest-api --name env --method GET --path /dags --profile live", "pass"),
    (
        "aws glue get-databases --profile live --query 'DatabaseList[?contains(Name, `sales`)].Name' --output json; "
        "aws athena list-work-groups --profile live",
        "pass",
    ),
    # Changes: follow the policy in dev, denied elsewhere.
    ("aws s3 cp local.txt s3://dev-bucket/x.txt --profile sandbox", "ask"),
    ("aws ecs run-task --profile sandbox --cluster c --task-definition t", "ask"),
    ("aws s3 cp local.txt s3://live-bucket/x.txt --profile live", "deny"),
    ("aws s3 rm s3://live-bucket/x.txt --profile live", "deny"),
    ("aws s3 sync ./out s3://live-bucket/ --profile live", "deny"),
    ("aws ecs run-task --profile live --cluster c --task-definition t", "deny"),
    ("aws s3 rm s3://some-bucket/x.txt", "deny"),
    ("aws s3 rm s3://some-bucket/x.txt --profile unknown", "deny"),
    ("aws mwaa invoke-rest-api --name env --method PATCH --path /dags/x --profile live", "deny"),
    ("aws mwaa invoke-rest-api --name env --method POST --path /dags/x/dagRuns --profile live", "deny"),
    ("aws login", "ask"),
    ("aws sso login --profile live", "ask"),
    # Credentials are denied everywhere.
    ("aws secretsmanager get-secret-value --secret-id x --profile sandbox", "deny"),
    ("aws ssm get-parameter --name x --with-decryption --profile sandbox", "deny"),
    ("aws sts assume-role --role-arn x --role-session-name y --profile sandbox", "deny"),
    ("aws configure export-credentials", "deny"),
    ("aws configure get aws_secret_access_key", "deny"),
    ("aws ecs execute-command --profile sandbox --cluster c --task t --interactive --command sh", "deny"),
    ("aws s3 presign s3://some-bucket/x.txt --profile sandbox", "deny"),
    ("aws mwaa create-cli-token --name env --profile live", "deny"),
    ("aws mwaa invoke-rest-api --name env --method GET --path /variables --profile live", "deny"),
    ("aws mwaa invoke-rest-api --name env --method GET --path /connections/x --profile live", "deny"),
    ("cat ~/.aws/credentials", "deny"),
    ("ls ~/.aws/sso/cache", "deny"),
    ("AWS_SECRET_ACCESS_KEY=abc aws s3 ls", "deny"),
    # Indirection.
    ("bash -c 'aws s3 rm s3://x --profile live'", "deny"),
    ("echo s3://x | xargs aws s3 rm", "deny"),
    ("echo `aws s3 rm s3://x --profile live`", "deny"),
    ("echo $(aws s3 rm s3://x --profile live)", "deny"),
    ("pip install boto3", "pass"),
]
STRICT_CASES = [
    ("aws s3 cp s3://bucket/result.csv /tmp/x.csv --profile live", "ask"),
    ("aws s3api get-object --bucket b --key k out.bin --profile sandbox", "ask"),
    ('aws athena start-query-execution --profile live --query-string "SELECT count(*) FROM db.orders"', "ask"),
    ("aws athena get-query-results --profile live --query-execution-id abc", "ask"),
    ("aws logs filter-log-events --profile live --log-group-name /ecs/x", "ask"),
    ("aws dynamodb scan --table-name t --profile sandbox", "ask"),
    ("aws mwaa invoke-rest-api --name env --method GET --path /dags/d/dagRuns/r/taskInstances/t/logs/1", "ask"),
    ("AWS_PROFILE=sandbox uv run python script.py", "ask"),
    ("python -c 'import boto3'", "ask"),
    ("python -c 'print(1)'", "pass"),
]
DATA_ALLOWED_CASES = [
    ("aws s3 cp s3://bucket/result.csv /tmp/x.csv --profile live", "pass"),
    ('aws athena start-query-execution --profile live --query-string "SELECT count(*) FROM db.orders"', "pass"),
    ('aws athena start-query-execution --profile live --query-string "-- note\nWITH a AS (select 1) select * from a"', "pass"),
    ("aws athena get-query-results --profile live --query-execution-id abc", "pass"),
    ("aws logs filter-log-events --profile live --log-group-name /ecs/x", "pass"),
    ('aws athena start-query-execution --profile sandbox --query-string "CREATE TABLE x AS SELECT 1"', "ask"),
    ('aws athena start-query-execution --profile live --query-string "DROP TABLE x"', "deny"),
    ('aws athena start-query-execution --profile live --query-string "/* select */ insert into x values (1)"', "deny"),
    ("AWS_PROFILE=sandbox uv run python script.py", "pass"),
    ("AWS_PROFILE=live uv run python script.py", "ask"),
    ("python -c 'import boto3'", "pass"),
]


class CommandTests(unittest.TestCase):
    def test_strict_policy(self) -> None:
        use_config(GUARDS, aws=PROFILES)
        assert_cases(self, COMMON_CASES)
        assert_cases(self, STRICT_CASES)

    def test_data_allowed_policy(self) -> None:
        use_config(GUARDS, aws=PROFILES, policies=DATA_ALLOWED)
        assert_cases(self, COMMON_CASES)
        assert_cases(self, DATA_ALLOWED_CASES)

    def test_changes_denied_policy(self) -> None:
        use_config(GUARDS, aws=PROFILES, policies={"changes": "deny"})
        self.assertEqual(shell_outcome("aws ecs run-task --profile sandbox --cluster c --task-definition t"), "deny")
        self.assertEqual(shell_outcome("aws ecs list-tasks --profile sandbox --cluster c"), "pass")


class McpTests(unittest.TestCase):
    def setUp(self) -> None:
        use_config(GUARDS, aws=PROFILES, policies=DATA_ALLOWED)

    def test_cli_commands_follow_the_cli_rules(self) -> None:
        tool = "mcp__aws-mcp__call_aws"
        self.assertEqual(tool_outcome(tool, {"cli_command": "aws s3 ls --profile live"}), "pass")
        self.assertEqual(tool_outcome(tool, {"cli_command": "aws s3 rm s3://x/y"}), "deny")
        secret = {"cli_command": "aws secretsmanager get-secret-value --secret-id x"}
        self.assertEqual(tool_outcome(tool, secret), "deny")

    def test_scripts_ask_and_docs_pass(self) -> None:
        self.assertEqual(tool_outcome("mcp__aws-mcp__run_script", {"script": "import boto3"}), "ask")
        self.assertEqual(tool_outcome("mcp__aws-mcp__search_documentation", {"search_phrase": "athena"}), "pass")


if __name__ == "__main__":
    unittest.main()
