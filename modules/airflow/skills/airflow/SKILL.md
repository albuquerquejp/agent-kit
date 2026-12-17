---
name: airflow
description: How to write, test and troubleshoot Apache Airflow DAGs and inspect an Airflow environment - checking that a DAG parses, reading DAG, run and task state, finding why a task failed, testing callbacks and operators locally, the airflow and astro CLIs and the REST API. Use whenever a task touches a DAG file, an operator, sensor or hook, a schedule, a retry or alerting callback, or the state of a pipeline run, even if the user does not say "Airflow" (for example "did last night's load run", "why is this task stuck", "add a Slack alert when the job fails").
---

# Airflow for agents

## Reading state

Yours to run, on the local environment or through the project's wrapper
(`docker compose exec <service> airflow ...`, `astro dev run ...`):

```bash
airflow dags list
airflow dags list-import-errors                  # the first thing to check after editing a DAG
airflow dags list-runs -d <dag_id> --state failed
airflow dags next-execution <dag_id>
airflow tasks list <dag_id> --tree
airflow tasks states-for-dag-run <dag_id> <run_id>
airflow tasks render <dag_id> <task_id> <logical_date>   # templated fields after rendering
airflow variables list                           # names only
airflow pools list
```

REST API on a host from the project notes (GET only):

```bash
curl -s http://localhost:8080/api/v1/dags/<dag_id>/dagRuns?limit=5&order_by=-execution_date
curl -s http://localhost:8080/api/v1/dags/<dag_id>/dagRuns/<run_id>/taskInstances
```

For a managed service, use the cloud provider's own read commands (see that module's skill). The
guard only recognises API calls to the hosts configured for this project.

## Never

`airflow connections list|get|export`, `airflow variables get|export`, `airflow config list|get-value`
and the API paths `/connections`, `/variables` and `/config`: they return passwords, tokens and keys.
Rendered templates can show a variable's value too; do not copy it.

<!-- if data_access=never|ask -->
## Task logs and XCom are data

Operators log row values, and XCom carries results between tasks. The guard asks the user before
`/logs` and `/xcomEntries` API calls and `astro dev logs`. To find why a task failed:

1. Read the task's state, try number, duration and the operator class from the commands above.
2. Read the task's code.
3. If that is not enough, ask the user for the exception type and the last stack frames from the log,
   with any quoted values removed.
<!-- else -->
## Task logs and XCom

Readable in this project: `GET .../taskInstances/<task_id>/logs/<try_number>` and `.../xcomEntries`.
Logs can quote row values; never copy those into commits, tickets or the notes file.
<!-- end -->

## Changing state and running tasks

`dags trigger|pause|unpause|delete|backfill`, `tasks run|clear`, `variables set`, `connections add`,
`pools set`, `db migrate|reset`, starting a scheduler or webserver, `astro dev start|stop`,
`astro deploy`, and any non-GET API call.

`airflow dags test` and `airflow tasks test` are in this group: they skip the scheduler but **run the
task code for real**, against whatever connections the environment has.

<!-- if changes=ask -->
The guard asks the user before each of these. Ask in plain words first: the command, the DAG and
date, which connections the tasks will use, and what they write.
<!-- else -->
You do not run these. Give the user the exact command and say what the tasks will touch.
<!-- end -->

## Testing a DAG change

1. **Parse**: `python <dag_file>.py` must exit cleanly, then `airflow dags list-import-errors`.
   Both are yours to run. A DAG file is imported on every scheduler loop, so parsing must not open
   connections or read variables.
2. **Structure**: `airflow tasks list <dag_id> --tree`, and `airflow tasks render` for templated
   fields.
3. **Unit tests**: test callables and helpers as plain Python with mocked hooks; keep operators thin.
   A test that builds the `DagBag` and asserts there are no import errors catches most breakage.
4. **Local run**: `dags test` with the external systems mocked or pointed at a sandbox. Say which
   connections it will use before asking to run it. Passing a connection inline
   (`AIRFLOW_CONN_<ID>=...`) is asked too: only ever with a test value the user gave for that purpose.

## Writing DAGs

- No work at module level: no database calls, API calls, `Variable.get()` or heavy imports outside
  task callables. Use templates (`{{ var.value.name }}`) or read inside the task.
- Tasks are idempotent: a retry or a re-run of the same interval gives the same result. Write to a
  partition or key derived from the data interval, not from `now()`.
- Use the data interval (`data_interval_start`, `ds`) for what to process; never the wall clock.
- Set `catchup`, `max_active_runs`, `retries` and `retry_delay` on purpose, and say what you chose.
- Pass references between tasks (a path, a table name, a partition), not data. XCom is for small
  metadata.
- Callbacks (`on_failure_callback`, SLA or alert messages) must not raise and must not include row
  values or secrets in the message.
- Dynamic task mapping: keep the mapped list small and deterministic, and give mapped tasks a readable
  name (`map_index_template`).
- Credentials come from connections or a secrets backend, never from DAG code, variables in plain
  text, or the repository.
- Follow the project's Python style rules; DAG files are read by many people.

## Why a run failed or is stuck: order of work

1. `dags list-runs` and `tasks states-for-dag-run`: which task, which state (`failed`,
   `upstream_failed`, `up_for_retry`, `queued`, `deferred`).
2. `queued` or `scheduled` for long: pools (`pools list`), `max_active_runs`, concurrency limits, or
   no worker capacity. `deferred`: the trigger it waits on.
3. `failed`: the task's code and its rendered fields; then the log, within this project's data rule.
4. `upstream_failed` or skipped: walk up the tree to the first real failure.
5. Nothing scheduled at all: the DAG is paused, has import errors, or its schedule and start date do
   not produce a run yet (`dags next-execution`).

## Reporting

End with the environment you looked at, the commands run, the DAG and run ids, and anything waiting on
the user (a trigger, a clear, a local test run).
