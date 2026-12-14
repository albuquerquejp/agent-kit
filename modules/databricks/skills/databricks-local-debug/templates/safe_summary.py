from __future__ import annotations

from pyspark.sql import DataFrame
from pyspark.sql import functions as F

SMALL_COUNT = 10


def masked(count: int | None) -> str:
    """
    Format a count for pasting: small non-zero counts are shown as ``<10`` so they cannot single out people.
    """
    if count is None:
        return "0"
    if 0 < count < SMALL_COUNT:
        return f"<{SMALL_COUNT}"
    return str(count)


def safe_summary(df: DataFrame, name: str, keys: list[str] | None = None) -> None:
    """
    Print a numbers-only profile of a DataFrame: row count, type and null count per column and, for the
    given key columns, how many keys have more than one row. No column values are printed.

    :param df: DataFrame to profile. Filter it on partitions first; this scans it once, twice with keys.
    :param name: Label printed in the header (use the table name).
    :param keys: Columns that should identify a row, to check for duplicates.
    """
    one = F.lit(1)
    aggregates = [F.count(one).alias("__rows")]
    for field in df.schema.fields:
        column = F.col(f"`{field.name}`")
        is_null = column.isNull()
        null_flag = is_null.cast("long")
        null_count = F.sum(null_flag)
        aggregates.append(null_count.alias(f"nulls__{field.name}"))
    totals = df.agg(*aggregates)
    row = totals.first()
    rows_text = masked(row["__rows"])

    print(f"=== PASTE-BACK: {name} ===")
    print(f"rows: {rows_text}")
    print("column | type | nulls")
    for field in df.schema.fields:
        type_name = field.dataType.simpleString()
        nulls_text = masked(row[f"nulls__{field.name}"])
        print(f"{field.name} | {type_name} | {nulls_text}")

    if keys:
        key_names = ", ".join(keys)
        per_key = df.groupBy(*keys).count()
        duplicated = per_key.filter(F.col("count") > 1)
        distinct_keys = per_key.count()
        duplicated_keys = duplicated.count()
        distinct_text = masked(distinct_keys)
        duplicated_text = masked(duplicated_keys)
        print(f"key ({key_names}): distinct {distinct_text}, with more than one row {duplicated_text}")
    print("=== END ===")
