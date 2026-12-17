## dbt

- Use the `dbt` skill. `parse`, `ls`, `deps` and `debug` are yours to run. Anything that connects
  names its target: `--target {{dbt_target}}`.
- `run`, `build`, `seed`, `snapshot` and `run-operation` build or change objects and use warehouse
  compute: they follow the rule for changes, and are denied on a read-only target or with no target.
<!-- if data_access=never|ask -->
- `dbt show` prints rows, and `dbt test` can store or print failing rows: both are data. Validate with
  `parse` and `compile`, and let the user run the rest.
<!-- end -->
- Never run `--full-refresh` on your own initiative; say what it would rebuild and what it costs.
