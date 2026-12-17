---
name: dbt
description: How to develop, validate and troubleshoot a dbt project - writing and changing models, tests, sources, seeds, snapshots and macros, checking that a change parses and compiles, finding what depends on a model, reading run results and failures, choosing what to build and what it costs. Use whenever a task touches a dbt project (a models/ folder, dbt_project.yml, .sql models with ref() or source(), schema .yml files), even if the user does not say "dbt" (for example "add a column to the orders model", "why did the nightly build fail", "what uses this table").
---

# dbt for agents

## Targets

Every command that connects to the warehouse names its target: `--target {{dbt_target}}`. The targets
you may use, and which are read-only, are in the project notes. The guard:

| Command | No target or unknown target | Dev target | Read-only target |
|---|---|---|---|
| `parse`, `ls`, `deps`, `clean`, `debug` | runs | runs | runs |
| `compile`, `docs generate` | asks | runs | runs |
| `run`, `build`, `seed`, `snapshot`, `run-operation`, `clone`, `retry` | denied | follows the rule for changes | denied |

Never read `~/.dbt/profiles.yml` (it holds credentials) and never set `DBT_ENV_SECRET_*` variables.
Call `dbt` directly or through the project's runner (`uv run dbt`, `poetry run dbt`), not through
`bash -c`, `eval`, `$(...)` or `xargs`.

## Checking a change without building anything

Do these yourself, in this order, before telling the user a change is ready:

```bash
dbt parse                                              # Jinja, YAML and ref()/source() errors; no connection
dbt ls --select state:modified+ --state <prod-artifacts-dir> --resource-type model   # what the change touches
dbt ls --select +<model> --resource-type model         # upstream of a model
dbt ls --select <model>+ --resource-type model         # downstream: what breaks if this changes
dbt compile --select <model> --target {{dbt_target}}   # the SQL that would run, in target/compiled/
```

- Read the compiled SQL in `target/compiled/` and check it says what you meant: join keys, filters,
  the incremental predicate.
- `target/manifest.json` has the full graph (`nodes`, `parent_map`, `child_map`); `target/run_results.json`
  has status, timing and the error message of each node from the last run. Read them with `jq`.
- A macro that runs a query at compile time (`run_query`, `dbt_utils.get_column_values`) puts values
  from the warehouse into the compiled SQL. Treat that SQL like data.

<!-- if data_access=never|ask -->
## Tests, previews and results are the user's to run

`dbt show` prints rows. `dbt test` and `dbt source freshness` run queries on the data and can store or
print failing rows. The guard asks the user before each. Instead of running them:

1. Validate with `parse` and `compile` as above.
2. Give the user the exact command (`dbt build --select <model>+ --target {{dbt_target}}`) and say
   what it builds and what it costs.
3. Ask for the outcome as counts: how many nodes passed, failed or were skipped, and the error
   message of a failing node with any quoted values removed.

`target/run_results.json` holds counts and error text, not rows; you may read it after the user's run.
Error messages can quote values: use them to reason, and do not copy quoted values anywhere.
<!-- else -->
## Tests and previews

```bash
dbt show --select <model> --limit 10 --target {{dbt_target}}   # a small sample
dbt test --select <model> --target {{dbt_target}}              # runs queries, builds nothing
dbt source freshness --target {{dbt_target}}
```

These use warehouse compute. Keep `--select` narrow. On a read-only target the guard asks first,
because a project can be configured to store test failures as tables.
<!-- end -->

## Building

`run`, `build`, `seed`, `snapshot` and `run-operation` create or replace objects and use compute.

<!-- if changes=ask -->
The guard asks the user before each one on a dev target. Ask in plain words first: the exact command,
the models it builds (from `dbt ls` with the same selector), and the warehouse it runs on.
<!-- else -->
You do not run these. Give the user the exact command, what it builds and what it costs.
<!-- end -->

Rules that keep builds cheap and safe:

- Select narrowly: `--select <model>+` or `state:modified+`, never the whole project to test one model.
- Use `--defer --state <artifacts-dir>` so unchanged upstream models are read from the existing
  environment instead of rebuilt.
- `--full-refresh` rebuilds incremental models from scratch. Never add it on your own initiative: say
  which models it rebuilds, how large they are and why it is needed, and let the user decide.
- `run-operation` runs an arbitrary macro. Read the macro first and say what it does.

## Writing models

- Match the project: its layer names, file layout, naming, materializations and SQL style. Read two
  or three neighbouring models before writing one. Do not reformat existing models.
- One model, one purpose. Use `ref()` and `source()`; never hard-code a database, schema or table.
- Every new model gets a description and tests on its key (`unique`, `not_null`) in the `.yml` next
  to it; relationships to its parents where they matter.
- Incremental models: state the unique key, the incremental predicate and what happens on late or
  changed rows. Make a re-run of the same period produce the same result.
- A column rename or removal breaks downstream models and consumers outside dbt. List them with
  `dbt ls --select <model>+` and say so before changing it.
- Keep logic readable: CTEs named after what they hold, one transformation step per CTE, no dense
  regular expressions where a clearer expression or a macro exists.
- Seeds are for small reference data only, never for real records about people.

## Why a build failed

1. Read `target/run_results.json` for the failing node, its status and message (or the orchestrator's
   log, if the project notes say where it is).
2. `dbt compile --select <node> --target {{dbt_target}}` and read the compiled SQL.
3. Check the inputs from metadata: did an upstream column change type or disappear, did a source stop
   loading.
4. Classify: code (wrong SQL, bad ref), contract (schema drift upstream), data (duplicates, nulls,
   unexpected values) or platform (timeout, permissions, warehouse size).
5. If the cause is in the data, write the diagnostic query for the user, unless reading data is allowed
   in this project.

## Reporting

End with the commands you ran and the target, what you validated (`parse`, `compile`, selectors), what
you did not run, and the exact build command that is waiting on the user.
