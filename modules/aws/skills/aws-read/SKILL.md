---
name: aws-read
description: How to inspect AWS accounts with the AWS CLI without touching credentials - Glue catalog lookups, S3 listings, Athena query history, CloudTrail, CloudWatch metrics and log groups, ECS and Lambda status, IAM policies, managed Airflow (MWAA) DAG and run state. Use whenever a task needs to know what exists in AWS, how it is configured, who used it or whether something ran, even if the user does not say "AWS" (for example "how big is that table", "did the loader task fail", "who reads this bucket").
---

# AWS access for agents

Always pass a named profile and the region; never rely on `default`:

```bash
AWS_PROFILE={{aws_profile}} AWS_REGION=<region> aws sts get-caller-identity
```

The profiles you may use are in the project notes. The guard classifies them:

| Profile | Rules |
|---|---|
| listed as a dev profile | reads pass; anything that changes resources follows the rule for changes |
| any other, `default` included | read-only: anything that changes resources is denied |

## What you may run yourself (metadata)

`describe-*`, `get-*`, `list-*`, `head-*`, `lookup-*`, `search-*`, `batch-get-*`, and `aws s3 ls`:

```bash
aws glue get-table --database-name <db> --name <table>            # columns, types, location, partitions keys
aws glue get-partitions --database-name <db> --table-name <table> --max-items 20
aws s3 ls s3://<bucket>/<prefix>/ --summarize --human-readable
aws athena list-query-executions --work-group <wg> --max-items 20
aws athena batch-get-query-execution --query-execution-ids <ids>  # query text, bytes scanned, state
aws cloudtrail lookup-events --lookup-attributes AttributeKey=EventName,AttributeValue=<name> --max-results 20
aws logs describe-log-groups --log-group-name-prefix <prefix>
aws ecs describe-tasks --cluster <cluster> --tasks <task-arn>     # stop reason, exit codes
aws lambda get-function-configuration --function-name <name>
aws iam get-role --role-name <name>
aws mwaa invoke-rest-api --name <environment> --method GET --path /dags/<dag_id>/dagRuns
```

- Call `aws` directly, not through `bash -c`, `eval`, `$(...)`, `xargs` or `sudo`.
- Use `--query` (JMESPath) and `--output json` to keep output small; add `--max-items`.
- Some read calls return configuration that holds secrets (Lambda and ECS environment variables).
  Do not echo those values into answers or files.

<!-- if data_access=never|ask -->
## What asks the user first (data)

- `aws s3 cp` / `sync` from a bucket to a local path, `s3api get-object`, `select-object-content`
- `aws athena start-query-execution` (any SQL) and `get-query-results`
- `aws logs filter-log-events`, `get-log-events`, `tail`, `start-query`: applications log row values
- `aws dynamodb query|scan|get-item`, `sqs receive-message`, `kinesis get-records`,
  `redshift-data` and `rds-data` statements
- Airflow task logs and XCom through `mwaa invoke-rest-api`
- any script that imports `boto3`, `awswrangler`, `s3fs` or `pyathena`

If you need what one of these would show, write the command, query or script for the user to run in
their own terminal, and say what answer you need back (a count, a yes or no), not rows.

Query **history** is metadata and yours to read: `athena batch-get-query-execution` gives the SQL text,
state, runtime and bytes scanned without the results.
<!-- else -->
## Reading data

Allowed in this project, with care:

- **S3**: `aws s3 cp` / `sync` into a scratch folder outside the repository.
- **Athena**: start the query (`SELECT`, `WITH`, `SHOW`, `DESCRIBE`, `EXPLAIN` only), poll
  `get-query-execution`, then read `get-query-results` or copy the result file from the workgroup's
  output location. Athena bills by bytes scanned: read `glue get-table` and `get-partitions` first, and
  always filter on partitions and use `LIMIT`.
- **Logs**: `logs filter-log-events` with a time window and a filter pattern; prefer
  `logs start-query` (Logs Insights) for anything broad.

Never copy data values into commits, tickets or the notes file.
<!-- end -->

## Creating, changing, running

Everything that is not a read: `create-*`, `put-*`, `update-*`, `delete-*`, `run-*`, `start-*` (except
the queries above), `stop-*`, uploads to S3, `s3 rm`, non-GET Airflow calls, Athena DDL or DML.

<!-- if changes=ask -->
On a dev profile the guard asks the user before each of these. Ask in plain words first: the exact
command, the resource, the account, and the cost when it starts compute.
<!-- else -->
You do not run these. Give the user the exact command, what it creates or changes, and its cost.
<!-- end -->

On every other profile they are denied.

## Never

`secretsmanager get-secret-value`, `ssm get-parameter --with-decryption`, `kms decrypt`,
`sts assume-role` / `get-session-token`, `iam create-access-key`, `ecr get-login-password`,
`s3 presign`, `ecs execute-command`, `ssm start-session`, `configure get|set|export-credentials`,
Airflow `/variables`, `/connections` and `/config`, raw `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY`,
and the files under `~/.aws` that hold logins. `aws login` and `aws sso login` are the user's to run.

## Who uses a table or bucket

1. Athena: `list-query-executions` per workgroup, then `batch-get-query-execution` and search the SQL
   text for the table name.
2. CloudTrail `lookup-events` (90 days) for `StartQueryExecution`, Glue `GetTable` and S3 data events
   if they are enabled; the caller identity is in each event.
3. S3 access logs or storage lens, if the project notes say they exist.

## Missing access

On `AccessDenied` or `UnauthorizedOperation`: stop and report the action, the resource and the caller
from `sts get-caller-identity`. Do not try another profile, role or credential.

## Reporting

End every answer that used AWS with the profile and region, the commands run, and Athena query
execution ids if any.
