from __future__ import annotations

import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from guard_testing import assert_cases, shell_outcome, use_config, write_file  # noqa: E402

GUARDS = ["files_guard", "snowflake_guard"]
CONNECTIONS = {"dev_connections": ["dev_agent"], "read_only_connections": ["prod_agent"]}

AUDIT_QUERY = (
    "select start_time, query_text from table(DB.information_schema.query_history_by_user("
    "user_name => 'ME', result_limit => 200)) where query_tag = 'agent' order by start_time desc"
)
STRICT_CASES = [
    # Metadata statements pass.
    ('snow sql -c dev_agent -q "show tables in schema DB.S"', "pass"),
    ('snow sql -c prod_agent --format json -q "describe table DB.S.ORDERS"', "pass"),
    ('snow sql -c prod_agent -q "select current_role(), current_warehouse()"', "pass"),
    ('snow sql -c prod_agent -q "select table_name, row_count from DB.information_schema.tables"', "pass"),
    ('snow sql -c prod_agent -q "select * from snowflake.account_usage.warehouse_metering_history limit 5"', "pass"),
    (f'snow sql -c prod_agent -q "{AUDIT_QUERY}"', "pass"),
    (
        'snow sql -c prod_agent -q "with t as (select table_name from DB.information_schema.tables) select * from t"',
        "pass",
    ),
    ('snow sql -c prod_agent -q "explain using text select * from DB.S.ORDERS"', "pass"),
    ("snow connection test -c dev_agent", "pass"),
    ("snow connection list", "pass"),
    ("snow --version", "pass"),
    ("snow sql --help", "pass"),
    # Selecting rows asks.
    ('snow sql -c dev_agent -q "select * from DB.S.ORDERS limit 5"', "ask"),
    ('snow sql -c prod_agent -q "select count(*) from DB.S.ORDERS"', "ask"),
    ('snow sql -c prod_agent -q "select 1 from DB.information_schema.tables, DB.S.ORDERS"', "ask"),
    (
        'snow sql -c prod_agent -q "select t.table_name from DB.information_schema.tables t join DB.S.ORDERS o on 1=1"',
        "ask",
    ),
    ('snow sql -c prod_agent -q "select * from table(result_scan(last_query_id()))"', "ask"),
    ('snow sql -c prod_agent -q "show tables; select * from DB.S.ORDERS"', "ask"),
    # Writes: ask in dev, denied on the read-only connection.
    ('snow sql -c dev_agent -q "create table DB.S.T (id int)"', "ask"),
    ('snow sql -c dev_agent -q "insert into DB.S.T values (1)"', "ask"),
    ('snow sql -c prod_agent -q "create table DB.S.T (id int)"', "deny"),
    ('snow sql -c prod_agent -q "/* select */ delete from DB.S.T"', "deny"),
    ('snow sql -c prod_agent -q "show tables; drop table DB.S.T"', "deny"),
    ('snow sql -c prod_agent -q "select system$cancel_all_queries(1)"', "deny"),
    ('snow sql -c prod_agent --warehouse BIG_WH -q "show tables"', "deny"),
    # Connection and credential rules.
    ('snow sql -q "show tables"', "deny"),
    ('snow sql -c other -q "show tables"', "deny"),
    ('snow sql -c dev_agent --role ACCOUNTADMIN -q "show tables"', "deny"),
    ('snow sql -c dev_agent --password x -q "show tables"', "deny"),
    ("snow sql -c dev_agent", "deny"),
    ("snow connection add --connection-name x", "deny"),
    ("snow object list table -c dev_agent", "deny"),
    ("cat ~/.snowflake/config.toml", "deny"),
    ("SNOWFLAKE_PASSWORD=x python job.py", "deny"),
    ("openssl rsa -in rsa_key.p8 -pubout", "deny"),
    ("snowsql -a acc -u me", "deny"),
    ("bash -c 'snow sql -c prod_agent -q \"drop table x\"'", "deny"),
    ("echo x | xargs snow sql -c prod_agent -q", "deny"),
    # Programs.
    ("SNOWFLAKE_DEFAULT_CONNECTION_NAME=dev_agent python job.py", "ask"),
    ("SNOWFLAKE_DEFAULT_CONNECTION_NAME=other python job.py", "deny"),
    ("python -c 'import snowflake.connector'", "ask"),
    ("python -c 'print(1)'", "pass"),
    ("pip install snowflake-connector-python", "pass"),
]
DATA_ALLOWED_CASES = [
    ('snow sql -c dev_agent -q "select * from DB.S.ORDERS limit 5"', "pass"),
    ('snow sql -c prod_agent -q "select count(*) from DB.S.ORDERS"', "pass"),
    ('snow sql -c dev_agent -q "create table DB.S.T (id int)"', "ask"),
    ('snow sql -c prod_agent -q "create table DB.S.T (id int)"', "deny"),
    ("SNOWFLAKE_DEFAULT_CONNECTION_NAME=dev_agent python job.py", "pass"),
    ("SNOWFLAKE_DEFAULT_CONNECTION_NAME=prod_agent python job.py", "ask"),
    ("python -c 'import snowflake.connector'", "pass"),
    ("cat ~/.snowflake/config.toml", "deny"),
]


class CommandTests(unittest.TestCase):
    def test_strict_policy(self) -> None:
        use_config(GUARDS, snowflake=CONNECTIONS)
        assert_cases(self, STRICT_CASES)

    def test_data_allowed_policy(self) -> None:
        use_config(GUARDS, snowflake=CONNECTIONS, policies={"data_access": "allowed"})
        assert_cases(self, DATA_ALLOWED_CASES)

    def test_changes_denied_policy(self) -> None:
        use_config(GUARDS, snowflake=CONNECTIONS, policies={"changes": "deny"})
        self.assertEqual(shell_outcome('snow sql -c dev_agent -q "create table DB.S.T (id int)"'), "deny")
        self.assertEqual(shell_outcome('snow sql -c dev_agent -q "show tables"'), "pass")


class SqlFileTests(unittest.TestCase):
    def setUp(self) -> None:
        use_config(GUARDS, snowflake=CONNECTIONS)
        self.folder = tempfile.TemporaryDirectory()
        self.read_file = os.path.join(self.folder.name, "read.sql")
        self.write_file = os.path.join(self.folder.name, "write.sql")
        write_file(self.read_file, "-- sizes\nshow tables in schema DB.S;\ndescribe table DB.S.ORDERS;\n")
        write_file(self.write_file, "show tables;\ntruncate table DB.S.ORDERS;\n")

    def tearDown(self) -> None:
        self.folder.cleanup()

    def test_file_is_read_before_running(self) -> None:
        self.assertEqual(shell_outcome(f"snow sql -c prod_agent -f {self.read_file}"), "pass")
        self.assertEqual(shell_outcome(f"snow sql -c prod_agent -f {self.write_file}"), "deny")
        self.assertEqual(shell_outcome(f"snow sql -c dev_agent -f {self.write_file}"), "ask")

    def test_missing_file_is_denied(self) -> None:
        self.assertEqual(shell_outcome("snow sql -c prod_agent -f /nonexistent/query.sql"), "deny")


if __name__ == "__main__":
    unittest.main()
