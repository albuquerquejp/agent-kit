---
name: snowflake
description: How to query or inspect Snowflake with the snow CLI through named connections - table and schema lookups, row counts and sizes from metadata, validating SQL, query history, cost and credit usage (warehouses, Snowpipe, storage), or running a Python script that connects to Snowflake. Use whenever a task needs Snowflake data or metadata, even if the user does not say "Snowflake" (for example "how much does that pipe cost", "how many rows landed yesterday", "what columns does that view have").
---

# Snowflake access for agents

Named connections exist in the snow CLI configuration. Each already carries its account, user, role,
warehouse, database, token and query tag. Which ones you may use, and which are read-only, is in the
project notes. Never pass credentials, never read anything under `~/.snowflake/`, and never add
`--role`, `--user`, `--account`, `--authenticator`, `--token*`, `--password`, `--config-file` or
`--temporary-connection`. The guard refuses those, and refuses any `snow` command other than the ones
below.

| Connection | Rules |
|---|---|
| listed as a dev connection | any statement; anything that is not a read follows the rule for changes |
| listed as read-only | `SELECT`, `WITH`, `SHOW`, `DESCRIBE`, `EXPLAIN`, `LIST` only; no `--warehouse/--database/--schema` |

If the request does not make clear which environment it means, ask.

## Running SQL

```bash
snow sql -c {{snowflake_connection}} --format json -q "select current_role(), current_warehouse()"
snow sql -c {{snowflake_connection}} --format json -f /path/to/query.sql
snow connection test -c {{snowflake_connection}}
```

- Call `snow` directly: not through `bash -c`, `eval`, `$(...)`, `xargs` or `sudo`.
- Qualify names fully (`DATABASE.SCHEMA.OBJECT`).
- The guard reads a `-f` file before the command runs, so create the file in an earlier step.
- `--format json` gives parseable output; pipe it to `jq` or `python3 -c` to post-process.
- Each call opens a new session (a few seconds). Batch related statements into one `-f` file.
- An `&` in the SQL is treated as a template variable by the CLI; add `--enable-templating NONE`.
- To check that SQL compiles without running it: `EXPLAIN USING TEXT <query>`.

<!-- if data_access=never|ask -->
## Metadata only

You may run statements that return metadata:

- `SHOW ...`, `DESCRIBE ...`, `EXPLAIN ...`, `LIST @stage` (file names and sizes)
- `SELECT` from `<DB>.INFORMATION_SCHEMA` views and table functions, and from
  `SNOWFLAKE.ACCOUNT_USAGE` / `ORGANIZATION_USAGE`
- `SELECT` with no table (`select current_role()`)

Row counts and sizes come from metadata, not from scanning:
`select table_name, row_count, bytes from <DB>.information_schema.tables where table_schema = '<S>'`.

A `SELECT` from any other table or view returns data, and the guard asks the user before it runs.
Do not use it to "take a quick look". Instead:

1. Say what you need to know and why.
2. Write the query into a `.sql` file. It may return rows; add a final query that returns only numbers
   (counts, null counts, distinct counts).
3. The user runs it in a worksheet or their own terminal and tells you the conclusion or the numbers.

Query history shows SQL text, which can hold literal values from predicates. Use it to reason; do not
paste those values anywhere.
<!-- else -->
## Reading data

Allowed in this project. Look before you scan: `SHOW` / `DESCRIBE` / `INFORMATION_SCHEMA` first, then
`count(*)` or a small `LIMIT` sample. Avoid full scans of large tables unless asked. Never copy data
values into commits, tickets or the notes file.
<!-- end -->

## Creating and changing

DDL, DML, `COPY`, `PUT`/`GET`, `CALL`, `GRANT`, `ALTER`, `USE` and anything else that is not a read.

<!-- if changes=ask -->
On a dev connection the guard asks the user before each of these. Ask in plain words first: the exact
statement, the object, and the warehouse it runs on.
<!-- else -->
You do not run these. Give the user the exact statement, what it creates or changes, and its cost.
<!-- end -->

On a read-only connection they are denied, temporary objects and UDFs included. When a check needs
them there, write a worksheet script for the user.

Grants and objects that are managed as code (Terraform or similar) are changed in that code, never by
hand.

## Running a Python script

Scripts take the connection by name, never from credentials or secret variables:

```bash
SNOWFLAKE_DEFAULT_CONNECTION_NAME={{snowflake_connection}} uv run python my_script.py
```

Inside the script, `snowflake.connector.connect()` or `Session.builder.create()` with **no**
arguments picks up that connection. Passing any argument, even `session_parameters`, drops the named
connection. Such sessions may not carry the connection's query tag, so report their query ids.

<!-- if data_access=never|ask -->
The guard asks the user before any script that connects to Snowflake, because its output comes back
to you. Write the script; the user runs it.
<!-- else -->
The guard asks the user before a script runs against a read-only connection; such a script must only
read.
<!-- end -->

## Cost

Every statement except `SHOW`/`DESCRIBE` uses a warehouse.

- Warehouse credits per hour by size: XS 1, S 2, M 4, L 8, XL 16, 2XL 32, 3XL 64, 4XL 128. Newer
  warehouse generations bill a multiple of that; check `SHOW WAREHOUSES` before estimating.
- Cloud services are billed only above 10% of the day's warehouse credits.
- The price of a credit and of storage depends on edition, cloud and region and on the contract. Take
  the rates from the project notes; if they are missing, ask, and do not guess.

For cost questions, try in this order and say which source you used:

1. `<DB>.INFORMATION_SCHEMA` table functions such as `WAREHOUSE_METERING_HISTORY`,
   `PIPE_USAGE_HISTORY`, `COPY_HISTORY` (recent, short window; need MONITOR or ownership).
2. `SNOWFLAKE.ACCOUNT_USAGE` views of the same names (a year of history, a few hours behind; need a
   SNOWFLAKE database role).

Give every cost in credits **and** currency, state the rate, and show the arithmetic (rate × hours or
GB) and what it assumes.

## Missing access

If a statement fails for lack of privilege, stop and report the exact object and privilege. Do not try
other roles, connections or credentials.

## Reporting

End every Snowflake answer with the connection used, the statements run (or the `-f` file), and how to
audit them:

```sql
select start_time, query_type, execution_status, total_elapsed_time, bytes_scanned, query_text
from table(<DB>.information_schema.query_history_by_user(user_name => '<USER>', result_limit => 200))
where query_tag = '<the connection''s query tag>'
order by start_time desc;
```
