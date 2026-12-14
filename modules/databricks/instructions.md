## Databricks

- Use the `databricks-dev` skill for anything in the workspace, and `databricks-local-debug` when a
  problem needs a run or a look at the data.
- Name the workspace on every CLI call: `--profile {{databricks_profile}}`. Other profiles, `--host`
  and host or token variables are denied.
<!-- if data_access=never -->
- There is no agent-run SQL and no agent-run Databricks Connect, SDK or `dbutils` code: their output
  is data. Table shapes come from `databricks tables get`.
<!-- end -->
- A bundle deploy, a job run and a cluster or warehouse start are changes that cost money.
