---
name: databricks-local-debug
description: How to troubleshoot and develop Databricks code locally with PySpark or Spark SQL - Databricks Connect from VS Code, diagnostic notebooks, numbers-only summaries, local Spark tests on synthetic data, within the project's data-access rules. Use whenever understanding a problem needs a look at real data or a run on the workspace (wrong counts, duplicates, nulls, schema drift, a failing transformation, a slow query), or when writing or testing a notebook, PySpark job or SQL for Databricks.
---

# Local debugging with PySpark

<!-- if data_access=never -->
Two kinds of code, with different rules:

| Code | Touches real data? | Who runs it | Who sees the output |
|---|---|---|---|
| Diagnostic notebook (Databricks Connect) | yes | **the user** | the user only |
| Unit test on local Spark with synthetic rows | no | you may run it | you |

You write both. You run only the second.

## The handoff, step by step

1. **State the question** in one line ("are there duplicate `order_id` per `load_date`?").
2. **Get the shape from metadata** yourself:
   `databricks tables get <full-name> --profile {{databricks_profile}} -o json` (see `databricks-dev`).
   Know the columns, types, partition columns and size before writing a query.
3. **Write the notebook** from `templates/troubleshoot_notebook.py` into the repository's scratch or
   notebooks folder (ask where, the first time). Rules for it:
   - Cells meant for the user's eyes may use `display()`, `show()`, `LIMIT` samples. That is fine:
     the user runs them.
   - End with one **paste-back cell** that prints only numbers and names, using `safe_summary()` from
     `templates/safe_summary.py` or a plain aggregate. No row values, no min/max, no distinct values,
     no group-by keys that are identifiers or dates of a person.
   - Filter on partition columns and keep the scan small. Say in the first markdown cell what compute
     it needs and roughly what it scans.
   - Read-only. No `write`, `saveAsTable`, `CREATE`, `INSERT`, `MERGE`, `OPTIMIZE`, temp tables in a
     schema, or `dbutils.fs` writes. `createOrReplaceTempView` is session-local and allowed.
4. **Hand it over**: tell the user the file, which cells answer the question, and what to paste back.
5. **The user runs it outside this chat** and replies with the conclusion or the paste-back block.
6. Continue from that answer. If it is not enough, repeat from step 1 with a sharper question; do not
   ask for rows.

Small counts can identify people. If a paste-back would show a group of fewer than about 10 rows for a
person-level attribute, print `"<10"` instead. The user decides what is safe to paste; never push.

### Where the output must not go

The user's output must stay out of your context. Tell the user this once per session:

- Run notebooks as `.py` files with `# COMMAND ----------` or `# %%` cells (Interactive Window or the
  Databricks extension). Nothing is saved to disk.
- If the notebook is an `.ipynb`, outputs are saved inside the file. Clear them before asking you to
  touch it: `jupyter nbconvert --clear-output --inplace <file>`. The guard asks when a notebook still
  has outputs.
- Run scripts in a **separate terminal**, not through the agent, not with the chat's `!` shell
  shortcut, and without attaching the terminal output or selection to the chat.
- Do not keep a data file or an output cell open and attached as chat context.
<!-- end -->
<!-- if data_access=ask -->
For exploratory reads, follow the Databricks CLI statement approval instructions in the working rules. Prepare other data-access code for the user to run.
<!-- end -->
<!-- if data_access=allowed -->
Data reads are allowed in this project, so you may run diagnostic code yourself through Databricks
Connect. Keep to these rules:

1. **State the question** in one line before running anything.
2. **Get the shape from metadata** first:
   `databricks tables get <full-name> --profile {{databricks_profile}} -o json` (see `databricks-dev`).
3. **Say what compute it uses.** A session on a stopped cluster starts it, and serverless bills per
   use: that is a cost, so it follows the rule for changes.
4. **Read-only.** No `write`, `saveAsTable`, `CREATE`, `INSERT`, `MERGE`, `OPTIMIZE` or `dbutils.fs`
   writes without asking. `createOrReplaceTempView` is session-local and allowed.
5. **Small.** Filter on partitions, keep `LIMIT`, prefer counts and aggregates (`safe_summary()` from
   `templates/safe_summary.py`) over samples.
6. Never copy row values into commits, tickets, fixtures or the notes file.

`templates/troubleshoot_notebook.py` is the starting point when the user wants a notebook to keep.
<!-- end -->

## Session setup (Databricks Connect)

`templates/spark_session.py` builds the session from the named CLI profile. It never takes a host or
a token.

```python
from spark_session import get_spark

spark = get_spark()                      # serverless, profile "{{databricks_profile}}"
spark = get_spark(cluster_id="0123-...") # a cluster the user can attach to
```

Facts to respect:

- The `databricks-connect` version must match the compute: same major.minor as the cluster's
  Databricks Runtime, or a version serverless supports. Check `clusters get <id>` → `spark_version`.
- Do not install `pyspark` in the same environment as `databricks-connect`; they conflict. Use a
  second virtual environment for local Spark tests (below).
- Python UDFs need the local Python minor version to match the runtime's.
- A cluster must be running to answer; starting it costs money. Serverless bills per use.
- Installing packages (`pip install`, `uv add`) changes the user's environment: ask first.

## Spark SQL instead of PySpark

When the question is easier in SQL, write `spark.sql("""...""")` cells or `%sql` cells in the same
notebook. Same rules: read-only, partition filters, a numbers-only summary at the end. Use
`EXPLAIN FORMATTED` for plan questions; a plan can hold literal values from predicates.

## Diagnostics that need no row values

Most pipeline bugs can be settled with numbers alone:

| Question | Numbers-only check |
|---|---|
| Duplicates on a key | `count(*)` vs `count(distinct key)`; count of keys with more than one row |
| Lost or extra rows across a step | row counts before and after, per partition |
| Join fan-out or drop | counts of left, right, inner, left-anti; max rows per key as a number |
| Null problems | null count per column (`safe_summary`) |
| Schema drift | `df.schema` diff between source and target (names and types) |
| Type or parse failures | count where `try_cast(col as type) is null and col is not null` |
| Skew, slow stage | row count per partition id; number of files and bytes from `DESCRIBE DETAIL` |
| Late or missing loads | row count per load date (dates of loads, not of people) |

## Local Spark tests on synthetic data (you may run these)

For transformation logic, write a unit test with rows you invent, on a local session:

```python
spark = SparkSession.builder.master("local[2]").appName("unit").getOrCreate()
```

- Keep these tests in their own folder and their own virtual environment with plain `pyspark` (needs
  a Java runtime; check `java -version`).
- Invent values that look nothing like real people. Never copy a real row into a fixture, a test, a
  comment or a ticket.
<!-- if data_access=never -->
- The guard scans what you run: a file that imports Databricks Connect or the SDK makes it ask.
  Keeping local tests free of those imports lets you run them without interrupting the user.
<!-- end -->
- Structure pipeline code so the transformation is a function from DataFrame to DataFrame; then the
  same function runs under the local test and against the workspace.

## WSL notes

- Keep repositories on the Linux filesystem (`~/...`), not under `/mnt/c`: Spark and git are far
  slower there.
- `databricks auth login` opens a browser. If none opens from WSL, the user copies the printed URL.
  You never run logins yourself.
- If tokens fail right after the laptop wakes up, the WSL clock has drifted: the user runs
  `sudo hwclock -s`.
- On a corporate network with TLS inspection, Python may need the company CA bundle
  (`REQUESTS_CA_BUNDLE`, `SSL_CERT_FILE`). Report the certificate error; do not disable verification.

## Reporting

End with: the notebook or test file you wrote, what you ran yourself and its result, and what is
waiting on the user.
