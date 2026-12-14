---
name: python-style
description: Python style for pipeline, job and notebook code. Readability for the reviewer over compactness.
applyTo: "**/*.py,**/*.ipynb"
---

# Python style

Write new code this way from the start. In existing files, match the file and change only what the
task needs.

## Plain `if`/`else`, not expression tricks

```python
# no
(late if is_late else on_time).setdefault(key, []).append(row_id)

# yes
if is_late:
    bucket = late
else:
    bucket = on_time
bucket.setdefault(key, []).append(row_id)
```

## Helpers at module level

No functions defined inside other functions. A helper is a module-level function with a docstring.

## At most one comprehension per expression

When two would be joined or nested, use a normal `for` loop around one comprehension.

```python
# no
pairs = [(table, column) for table in tables for column in columns_of(table)]

# yes
pairs = []
for table in tables:
    columns = columns_of(table)
    table_pairs = [(table, column) for column in columns]
    pairs.extend(table_pairs)
```

## No call nested inside another call

Do not pass a function call as an argument or use one as a loop iterable. Give the inner result a name
first. The name documents what the value is, and the line shows up cleanly in a traceback.

```python
# no
results.append(build_row(parse(line)))
for day in resolve_days(start, end):
    ...

# yes
parsed = parse(line)
row = build_row(parsed)
results.append(row)

days = resolve_days(start, end)
for day in days:
    ...
```

## f-strings

Use f-strings, including in logging calls. No `%s`/`%d` placeholders and no `.format()`. Compute call
results into a variable before the f-string.

```python
# no
log.info("Loaded %d tables: %s", len(tables), ", ".join(tables))

# yes
table_count = len(tables)
table_names = ", ".join(tables)
log.info(f"Loaded {table_count} tables: {table_names}")
```

## Docstrings and comments

- No module docstring and no header comment at the top of a file.
- Functions and classes get a docstring that says what the function does and documents parameters
  in the style the file already uses.
- Comments explain why, not what. No comments that narrate the change ("added", "new", "fixed").

## PySpark

- Chain DataFrame steps one per line, and name intermediate DataFrames after what they hold.
- Use `F.col("name")` and explicit `select` lists; no `select("*")` in pipeline code.
- Never log, print or put into an exception message a column value. Log counts and column names.
- No `collect()`, `toPandas()` or `show()` in pipeline code paths.
