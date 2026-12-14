from __future__ import annotations

import os
import re

import code_scan
import guard_config
from guard_common import (
    Decision,
    check_indirect,
    check_launcher,
    flag_value,
    has_flag,
    shell_command_of,
    split_segments,
    strip_prefix,
    tool_args_of,
    tool_name_of,
    words,
)

TAG = "aws-guard"

DATA_NOTE = (
    "Its output can contain data rows or log lines with data and would be sent to the model. "
    "Approve only if you are sure it cannot; otherwise run it yourself."
)

# Global CLI options that take a value, so the service and operation can be found after them.
GLOBAL_VALUE_FLAGS = {
    "--profile",
    "--region",
    "--output",
    "--query",
    "--endpoint-url",
    "--color",
    "--ca-bundle",
    "--cli-read-timeout",
    "--cli-connect-timeout",
    "--cli-binary-format",
    "--cli-input-json",
    "--cli-input-yaml",
    "--query-string",
    "--work-group",
    "--bucket",
    "--key",
    "--secret-id",
    "--name",
    "--names",
    "--path",
    "--log-group-name",
    "--start-time",
    "--end-time",
    "--max-items",
    "--page-size",
    "--starting-token",
    "--method",
}

# Operations that return or mint credentials, or open a shell in a running workload: always denied.
CREDENTIAL_OPERATIONS = {
    ("secretsmanager", "get-secret-value"),
    ("secretsmanager", "batch-get-secret-value"),
    ("kms", "decrypt"),
    ("kms", "generate-data-key"),
    ("kms", "generate-data-key-pair"),
    ("sts", "assume-role"),
    ("sts", "assume-role-with-saml"),
    ("sts", "assume-role-with-web-identity"),
    ("sts", "assume-root"),
    ("sts", "get-session-token"),
    ("sts", "get-federation-token"),
    ("iam", "create-access-key"),
    ("iam", "create-login-profile"),
    ("iam", "update-login-profile"),
    ("iam", "create-service-specific-credential"),
    ("iam", "reset-service-specific-credential"),
    ("ecr", "get-login-password"),
    ("ecr", "get-authorization-token"),
    ("ecr-public", "get-login-password"),
    ("codeartifact", "get-authorization-token"),
    ("rds", "generate-db-auth-token"),
    ("redshift", "get-cluster-credentials"),
    ("redshift", "get-cluster-credentials-with-iam"),
    ("redshift-serverless", "get-credentials"),
    ("eks", "get-token"),
    ("sso", "get-role-credentials"),
    ("cognito-identity", "get-credentials-for-identity"),
    ("ecs", "execute-command"),
    ("ssm", "start-session"),
    ("mwaa", "create-cli-token"),
    ("mwaa", "create-web-login-token"),
    ("s3", "presign"),
    ("configure", "export-credentials"),
    ("configure", "get"),
    ("configure", "set"),
    ("configure", "import"),
}
SSM_PARAMETER_READS = {"get-parameter", "get-parameters", "get-parameters-by-path", "get-parameter-history"}
LOGIN_COMMANDS = {("login", ""), ("sso", "login"), ("sso", "logout"), ("logout", ""), ("configure", "sso")}
CONFIGURE_READS = {"list", "list-profiles"}

READ_PREFIXES = (
    "describe-",
    "get-",
    "list-",
    "head-",
    "lookup-",
    "search-",
    "batch-get-",
    "batch-describe-",
    "validate-",
    "simulate-",
)
READ_OPERATIONS = {
    "query",
    "scan",
    "filter-log-events",
    "tail",
    "wait",
    "start-query",
    "stop-query",
    "help",
}
# Reads that return stored rows, objects or log lines instead of metadata.
DATA_OPERATIONS = {
    ("s3api", "get-object"),
    ("s3api", "select-object-content"),
    ("athena", "get-query-results"),
    ("logs", "filter-log-events"),
    ("logs", "get-log-events"),
    ("logs", "tail"),
    ("logs", "start-live-tail"),
    ("logs", "start-query"),
    ("logs", "get-query-results"),
    ("dynamodb", "query"),
    ("dynamodb", "scan"),
    ("dynamodb", "get-item"),
    ("dynamodb", "batch-get-item"),
    ("sqs", "receive-message"),
    ("kinesis", "get-records"),
    ("redshift-data", "get-statement-result"),
    ("timestream-query", "query"),
}
ATHENA_READ_KEYWORDS = {"select", "with", "show", "describe", "desc", "explain", "values"}
# Airflow REST paths (through MWAA) whose GET responses can hold secrets or task output.
MWAA_SECRET_PATHS = ("/variables", "/connections", "/config")
MWAA_DATA_PATTERN = re.compile(r"/logs\b|/xcomEntries\b")

SECRET_PATH = re.compile(
    r"(?:~|\$HOME|\$\{HOME\}|/home/[^/\s'\"]+|/root)/\.aws/(?:credentials|sso|login|cli)(?:/|\b|$)"
)
SECRET_ENV = {"AWS_SECRET_ACCESS_KEY", "AWS_ACCESS_KEY_ID", "AWS_SESSION_TOKEN", "AWS_SECURITY_TOKEN"}
CONNECT_PATTERN = re.compile(r"\bboto3\b|\bbotocore\b|\baioboto3\b|awswrangler|\bs3fs\b|pyathena|redshift_connector|s3a?://")
MCP_TOOL_PATTERN = re.compile(r"mcp.*aws|aws.*mcp", re.I)


def scope_of(profile: str) -> str:
    """
    Classify a profile as ``dev`` or ``read_only``.

    A profile the configuration does not list, ``default`` included, gets the read-only rules.
    """
    settings = guard_config.section("aws")
    if profile in settings["dev_profiles"]:
        return "dev"
    return "read_only"


def first_sql_keyword(sql: str) -> str:
    """
    Return the leading keyword of an Athena query after removing comments.
    """
    cleaned = re.sub(r"--[^\n]*|/\*.*?\*/", " ", sql, flags=re.S)
    match = re.match(r"\s*\(*\s*([A-Za-z_]+)", cleaned)
    if match:
        return match.group(1).lower()
    return ""


def is_s3_download(operation: str, positional: list[str]) -> bool:
    """
    Tell whether an ``aws s3`` command copies objects into a local path.
    """
    if operation in {"cp", "sync"} and len(positional) >= 4:
        source = positional[2]
        destination = positional[3]
        return source.startswith("s3://") and not destination.startswith("s3://")
    return False


def mwaa_request(args: list[str]) -> tuple[str, str]:
    """
    Return the HTTP method and path of an ``aws mwaa invoke-rest-api`` call.
    """
    method = flag_value(args, "--method")
    if method is None:
        method = ""
    path = flag_value(args, "--path")
    if path is None:
        path = ""
    return method.upper(), path


def is_read_operation(service: str, operation: str, args: list[str], positional: list[str]) -> bool:
    """
    Tell whether an AWS CLI call only reads.
    """
    if service == "s3":
        return operation == "ls" or is_s3_download(operation, positional)
    if service == "mwaa" and operation == "invoke-rest-api":
        method, _ = mwaa_request(args)
        return method == "GET"
    if service == "athena" and operation == "start-query-execution":
        sql = flag_value(args, "--query-string")
        if sql is None:
            sql = ""
        return first_sql_keyword(sql) in ATHENA_READ_KEYWORDS
    if operation in READ_OPERATIONS:
        return True
    return operation.startswith(READ_PREFIXES)


def is_data_read(service: str, operation: str, args: list[str], positional: list[str]) -> bool:
    """
    Tell whether a call returns stored data, runs a query on it, or downloads it.
    """
    if (service, operation) in DATA_OPERATIONS:
        return True
    if service == "s3" and is_s3_download(operation, positional):
        return True
    if service == "athena" and operation == "start-query-execution":
        return True
    if service in {"redshift-data", "rds-data"} and operation in {"execute-statement", "batch-execute-statement"}:
        return True
    if service == "mwaa" and operation == "invoke-rest-api":
        _, path = mwaa_request(args)
        return MWAA_DATA_PATTERN.search(path) is not None
    return False


def check_aws(args: list[str], profile: str) -> None:
    """
    Validate one ``aws`` CLI call; raise ``Decision`` to deny or ask.

    :param args: argv after the ``aws`` executable.
    :param profile: Profile the call runs with, before looking at ``--profile``.
    """
    positional = words(args, GLOBAL_VALUE_FLAGS)
    if not positional or args[0] in {"--version", "--help", "help"}:
        return
    service = positional[0]
    if len(positional) > 1:
        operation = positional[1]
    else:
        operation = ""
    if "help" in positional[1:]:
        return
    action = f"aws {service} {operation}".strip()

    if (service, operation) in LOGIN_COMMANDS:
        raise Decision("ask", f"[{TAG}] Signing in changes your local AWS credentials; approve only if you asked for it.")
    if service == "configure" and operation in CONFIGURE_READS:
        return
    if (service, operation) in CREDENTIAL_OPERATIONS:
        raise Decision(
            "deny", f"[{TAG}] `{action}` returns or mints credentials (or opens a shell); agents must not run it."
        )
    if service == "ssm" and operation in SSM_PARAMETER_READS and has_flag(args, "--with-decryption"):
        raise Decision("deny", f"[{TAG}] Decrypting SSM SecureString parameters exposes secrets.")
    if service == "mwaa" and operation == "invoke-rest-api":
        _, path = mwaa_request(args)
        if path.startswith(MWAA_SECRET_PATHS):
            raise Decision("deny", f"[{TAG}] Airflow `{path}` can return secrets (variables, connections, config).")
    if service == "sts" and operation == "get-caller-identity":
        return

    chosen = flag_value(args, "--profile")
    if chosen is None:
        chosen = profile
    scope = scope_of(chosen)
    if guard_config.data_is_off_limits() and is_data_read(service, operation, args, positional):
        raise Decision("ask", f"[{TAG}] `{action}` reads data or logs. {DATA_NOTE}")
    if is_read_operation(service, operation, args, positional):
        return
    if scope == "read_only":
        raise Decision(
            "deny",
            f"[{TAG}] Profile `{chosen}` is read-only for agents (describe/get/list, s3 ls or download, "
            f"Athena SELECT); `{action}` is not a read.",
        )
    raise Decision(
        guard_config.change_decision(),
        f"[{TAG}] `{action}` changes resources in the account of profile `{chosen}`. "
        "The user decides this, one action at a time.",
    )


def check_program(argv: list[str], assignments: dict[str, str], cwd: str) -> None:
    """
    Check a program other than the ``aws`` CLI that will use AWS credentials.
    """
    program = os.path.basename(argv[0])
    assigned_profile = assignments.get("AWS_PROFILE")
    if guard_config.data_is_off_limits():
        if assigned_profile is not None and program in code_scan.CODE_RUNNERS:
            raise Decision("ask", f"[{TAG}] `{program}` runs with an AWS profile. {DATA_NOTE}")
        found = code_scan.connecting_code(argv, cwd, CONNECT_PATTERN)
        if found is not None:
            raise Decision("ask", f"[{TAG}] {found} connects to AWS. {DATA_NOTE}")
        return
    if assigned_profile is not None and scope_of(assigned_profile) == "read_only":
        raise Decision(
            "ask",
            f"[{TAG}] `{program}` will run with the read-only AWS profile `{assigned_profile}`. "
            "Approve only if it only reads.",
        )


def check_command(command: str, inherited_profile: str, cwd: str) -> None:
    """
    Validate a shell command that may touch AWS.

    :param command: Raw shell command.
    :param inherited_profile: ``AWS_PROFILE`` of the agent process, or ``default``.
    :param cwd: Directory the command runs in.
    """
    if SECRET_PATH.search(command):
        raise Decision("deny", f"[{TAG}] Command references AWS credential files under ~/.aws.")
    check_indirect(command, "aws", TAG)
    segments = split_segments(command)
    for segment in segments:
        assignments, argv = strip_prefix(segment)
        for name in assignments:
            if name in SECRET_ENV:
                raise Decision("deny", f"[{TAG}] `{name}` passes raw AWS credentials; use a named profile instead.")
        profile = assignments.get("AWS_PROFILE", inherited_profile)
        check_launcher(argv, "aws", TAG)
        if not argv:
            continue
        program = os.path.basename(argv[0])
        if program == "cd" and len(argv) > 1 and "$" not in argv[1]:
            target = os.path.expanduser(argv[1])
            joined = os.path.join(cwd, target)
            cwd = os.path.normpath(joined)
        elif program == "aws":
            check_aws(argv[1:], profile)
        else:
            check_program(argv, assignments, cwd)


def check_mcp(tool_name: str, arguments: dict, inherited_profile: str, cwd: str) -> None:
    """
    Apply the CLI rules to the tools of an AWS MCP server: CLI commands are checked, scripts ask.
    """
    if "script" in tool_name.lower():
        raise Decision("ask", f"[{TAG}] `{tool_name}` runs a script with AWS credentials; approve only if it only reads.")
    for value in arguments.values():
        if isinstance(value, str) and re.match(r"\s*aws\s", value):
            check_command(value, inherited_profile, cwd)


def check(payload: dict) -> None:
    inherited_profile = os.environ.get("AWS_PROFILE", "default")
    cwd = payload.get("cwd") or os.getcwd()
    command = shell_command_of(payload)
    if command:
        check_command(command, inherited_profile, cwd)
        return
    tool_name = tool_name_of(payload)
    if MCP_TOOL_PATTERN.search(tool_name):
        arguments = tool_args_of(payload)
        check_mcp(tool_name, arguments, inherited_profile, cwd)
