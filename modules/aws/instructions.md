## AWS

- Use the `aws-read` skill. Pass a named profile and a region on every call:
  `AWS_PROFILE={{aws_profile}} AWS_REGION=<region> aws ...`. A profile that is not listed as a dev
  profile, `default` included, is read-only for you.
- Secrets Manager values, decrypted parameters, role assumption, access keys, login tokens and shells
  into workloads are denied.
<!-- if data_access=never|ask -->
- S3 downloads, Athena queries and their results, log events and DynamoDB reads are data. So is any
  `boto3` script: its output comes back to you.
<!-- end -->
- Values that read calls return can hold secrets (function environment variables, task definitions).
  Do not copy them into answers or files.
