# Databricks notebook source
# MAGIC %md
# MAGIC # Troubleshooting: <one-line question>
# MAGIC
# MAGIC - Cells marked "for your eyes" show data. Do not paste their output into a chat.
# MAGIC - Compute: <serverless | cluster id>. Scans: <table>, partition <filter>, about <size>.
# MAGIC - Read-only: nothing is written or created.
# MAGIC - The last cell prints a numbers-only block that is safe to share after you check it.

# COMMAND ----------

from pyspark.sql import functions as F

from safe_summary import safe_summary
from spark_session import get_spark

spark = get_spark()

TABLE = "<catalog>.<schema>.<table>"
PARTITION_FILTER = "<partition_column> = '<value>'"

# COMMAND ----------

# MAGIC %md
# MAGIC ## Load (partition-filtered)

# COMMAND ----------

source = spark.table(TABLE)
df = source.where(PARTITION_FILTER)

# COMMAND ----------

# MAGIC %md
# MAGIC ## For your eyes only: sample rows

# COMMAND ----------

sample = df.limit(20)
sample.show(truncate=False)

# COMMAND ----------

# MAGIC %md
# MAGIC ## The check
# MAGIC <what this cell tests and what result would confirm the suspicion>

# COMMAND ----------

# <diagnostic written for this question>

# COMMAND ----------

# MAGIC %md
# MAGIC ## Paste-back: numbers only

# COMMAND ----------

safe_summary(df, TABLE, keys=["<key_column>"])
