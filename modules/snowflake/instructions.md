## Snowflake

- Use the `snowflake` skill. The only way in is `snow sql -c {{snowflake_connection}}` with a named
  connection from the project notes; never pass a role, user, account, token or config file.
- On a read-only connection only `SELECT`, `WITH`, `SHOW`, `DESCRIBE`, `EXPLAIN` and `LIST` run.
<!-- if data_access=never|ask -->
- You may query metadata (`SHOW`, `DESCRIBE`, `INFORMATION_SCHEMA`, `SNOWFLAKE.ACCOUNT_USAGE`). A
  `SELECT` from any other table or view is data: write the query for the user to run.
<!-- end -->
- Every query runs on a warehouse and costs credits. Look before you scan.
