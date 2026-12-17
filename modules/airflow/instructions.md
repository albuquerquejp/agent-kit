## Airflow

- Use the `airflow` skill. Listing DAGs, runs, tasks and import errors is yours to do.
- Triggering, pausing, clearing, backfilling, and `dags test` / `tasks test` (which run task code for
  real) follow the rule for changes.
- Connections, variable values and the configuration hold secrets: reading them is denied. Never put a
  credential in DAG code or on a command line.
<!-- if data_access=never|ask -->
- Task logs and XCom values are data.
<!-- end -->
