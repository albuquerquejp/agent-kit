## Databricks

- Use the `databricks-dev` skill for anything in the workspace, and `databricks-local-debug` when a
  problem needs a run or a look at the data.
- Name the workspace on every CLI call: `--profile {{databricks_profile}}`. Other profiles, `--host`
  and host or token variables are denied.
<!-- if data_access=never -->
- There is no agent-run SQL and no agent-run Databricks Connect, SDK or `dbutils` code: their output
  is data. Table shapes come from `databricks tables get`.
<!-- end -->
<!-- if data_access=ask -->
- For exploratory reads, show the exact read-only SQL, the target profile, warehouse and expected
  output before submission. Prefer bounded aggregates. Explain that results will reach the model.
- Use the CLI Statement Execution API with the named dev profile. Request approval for each
  statement and for any separate result fetch. If declined, stop. Prepare other data reads for
  the user to run. In Copilot CLI use Interactive mode for these approvals.
<!-- end -->
- A bundle deploy, a job run and a cluster or warehouse start are changes that cost money.
