---
name: databricks-dev
description: How to inspect a Databricks workspace with the databricks CLI - table and column lookups in Unity Catalog, job and pipeline definitions and run states, cluster and warehouse status, notebook source, bundle validation, and why a run failed. Use whenever a task needs Databricks metadata or state, even if the user does not say "Databricks" (for example "what columns does that table have", "did last night's job fail", "which cluster does the job use", "is the bundle valid").
---

# Databricks access for agents

Use the named CLI profile on **every** call: `--profile {{databricks_profile}}`. The guard denies
calls without a known profile, `--host`, and `DATABRICKS_HOST`/`DATABRICKS_TOKEN` variables. The
profiles you may use, and which are read-only, are in the project notes. Do not look for others.

## What you may run yourself (metadata, free)

```bash
databricks current-user me --profile {{databricks_profile}}
databricks catalogs list --profile {{databricks_profile}}
databricks schemas list <catalog> --profile {{databricks_profile}}
databricks tables list <catalog> <schema> --profile {{databricks_profile}}
databricks tables get <catalog>.<schema>.<table> --profile {{databricks_profile}} -o json   # columns, types, properties, owner
databricks volumes list <catalog> <schema> --profile {{databricks_profile}}
databricks grants get table <catalog>.<schema>.<table> --profile {{databricks_profile}}     # who can read it

databricks jobs list --profile {{databricks_profile}}
databricks jobs get <job-id> --profile {{databricks_profile}} -o json
databricks jobs list-runs --job-id <job-id> --limit 10 --profile {{databricks_profile}}
databricks jobs get-run <run-id> --profile {{databricks_profile}} -o json                   # state, task states, error summary
databricks pipelines get <pipeline-id> --profile {{databricks_profile}}
databricks pipelines list-pipeline-events <pipeline-id> --profile {{databricks_profile}}

databricks clusters list --profile {{databricks_profile}}
databricks clusters get <cluster-id> --profile {{databricks_profile}}
databricks clusters events <cluster-id> --profile {{databricks_profile}}
databricks warehouses list --profile {{databricks_profile}}

databricks workspace list /Workspace/Users/<me> --profile {{databricks_profile}}
databricks workspace export <notebook-path> --format SOURCE --profile {{databricks_profile}}   # code only, no outputs
databricks fs ls dbfs:/<path> --profile {{databricks_profile}}                              # names and sizes only

databricks bundle validate -t {{databricks_target}}
databricks bundle summary -t {{databricks_target}}
databricks api get /api/2.1/unity-catalog/tables/<full-name> --profile {{databricks_profile}}
```

Use `-o json` and post-process with `jq` when you need one field. Call `databricks` directly, not
through `bash -c`, `eval`, `$(...)`, `xargs` or `sudo`; the guard cannot check those and denies them.

If a subcommand is not what you expect, run `databricks <group> --help`. The CLI changes between
versions; do not guess flags.

<!-- if data_access=never -->
## What asks the user first (data)

These return rows, file content, query results or cell outputs. Do not run them to "take a quick
look". If you need what they would show, follow the handoff in the `databricks-local-debug` skill.

- `databricks fs cat`, `fs cp`, `files download`
- `databricks jobs get-run-output`, `jobs export-run`
- `databricks workspace export --format JUPYTER|HTML|DBC` (these carry cell outputs)
- `databricks api ...` on `/sql/statements`, `/fs/files`, `/dbfs/read`, `/jobs/runs/get-output`,
  serving endpoint invocations, Genie
- any SQL: there is no agent-run SQL here, not even `DESCRIBE HISTORY` (its operation parameters can
  quote predicate values). Table metadata comes from `tables get`.
<!-- end -->
<!-- if data_access=ask -->
For exploratory reads, follow the Databricks CLI statement approval instructions in the working rules. Prepare other data-access code for the user to run.
<!-- end -->
<!-- if data_access=allowed -->
## Reading data

Data reads are allowed in this project: `fs cat`, `files download`, `jobs get-run-output`, notebook
exports with outputs. Keep them small, and never copy values into commits, tickets or the notes file.
Running a query (statement execution, serving endpoints, Genie) uses billed compute, so it follows the
rule for changes below.
<!-- end -->

## Creating, changing, running

Everything that is not a `get`/`list`: `jobs create|reset|update|delete|run-now|submit|cancel-run`,
`clusters create|edit|start|restart|delete`, `warehouses start|stop|edit`, `pipelines start-update`,
`workspace import|delete|mkdirs`, `fs mkdirs|rm`, `secrets put-secret`, `grants update`,
`bundle deploy|run|destroy`, `sync`, `repos update`, and any `api post|put|patch|delete`.

<!-- if changes=ask -->
The guard asks the user before each of these. Ask in plain words first: the exact command, the object
it creates or changes, and the cost when it starts compute. A bundle deploy creates jobs, pipelines
and files in the workspace, so it is a create.
<!-- else -->
You do not run these. Give the user the exact command, what it creates or changes, and its cost.
<!-- end -->

On a read-only profile these are always denied.

## Never

`databricks auth token`, `auth env`, `secrets get-secret`, `tokens create`, reading
`~/.databrickscfg`. The guard denies them.

## Why a run failed: order of work

1. `jobs get-run <run-id>`: which task failed, its `state.result_state` and `state_message`, the
   cluster id, the notebook path and parameters.
2. `clusters events <cluster-id>`: driver restarts, out-of-memory, spot loss, init script failures.
3. `workspace export <notebook-path> --format SOURCE`: read the code the task ran.
4. Reason about the cause from code + error type + metadata (`tables get` for schema drift,
   missing columns, type changes).
5. If the cause depends on what the data looks like, continue with `databricks-local-debug`.

The error text in step 1 can quote row values. Use it to reason; do not paste quoted values anywhere.

## Cost and discipline

- The reads above use the control plane and are free.
- Compute is the cost: a cluster or warehouse that starts bills until it auto-stops. Before anything
  runs, check `clusters get` / `warehouses list` for state and size, and say whether it will start
  compute.
- For notebooks and queries: read table size and partition columns from `tables get` first, filter on
  partitions, and keep `LIMIT` on exploratory cells.

## Missing access

`PERMISSION_DENIED`, `403`, "does not have USE CATALOG/SELECT on ..." mean: stop and report the exact
securable and privilege. Do not try other profiles, tokens or paths.

## Reporting

End every answer that used the workspace with: the profile, the commands run, the ids looked at (job,
run, cluster), and whether anything is still waiting on the user (a notebook to run, an approval).
