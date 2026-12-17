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
    words,
)

TAG = "databricks-guard"

DATA_NOTE = (
    "Its output can contain data rows and would be sent to the model. "
    "Approve only if you are sure it cannot; otherwise have the agent write a notebook or script that you run yourself."
)

VALUE_FLAGS = {
    "-p",
    "--profile",
    "-o",
    "--output",
    "-t",
    "--target",
    "--log-level",
    "--log-file",
    "--log-format",
    "--progress-format",
    "--format",
    "--file",
    "--json",
    "--var",
    "--host",
}
NO_WORKSPACE_GROUPS = {"version", "help", "completion"}
READ_VERBS = {
    "get",
    "list",
    "ls",
    "me",
    "events",
    "exists",
    "summary",
    "validate",
    "schema",
    "profiles",
    "describe",
    "installed",
    "get-status",
    "spark-versions",
    "read",
}
CREDENTIAL_COMMANDS = {
    ("auth", "token"),
    ("auth", "env"),
    ("secrets", "get-secret"),
    ("tokens", "create"),
    ("token-management", "create-obo-token"),
}
# Commands that return stored data without running anything.
DATA_READ_COMMANDS = {
    ("fs", "cat"),
    ("fs", "cp"),
    ("files", "download"),
    ("jobs", "get-run-output"),
    ("jobs", "export-run"),
}
# Commands and groups that run a query or a model to return data.
DATA_QUERY_COMMANDS = {
    ("serving-endpoints", "query"),
    ("vector-search-indexes", "query-index"),
}
DATA_QUERY_GROUPS = {"genie", "psql", "experimental"}
API_SECRET_PATTERN = re.compile(r"/secrets/get|/token/create|/tokens/create", re.I)
API_DATA_PATTERN = re.compile(
    r"/sql/statements|/fs/files|/dbfs/read|/workspace/export|/jobs/runs/get-output|/jobs/runs/export"
    r"|/invocations|/genie|/vector-search/indexes/[^/]+/query|/sql/history/queries",
    re.I,
)
SECRET_ENV_PATTERN = re.compile(
    r"\b(DATABRICKS_(?:TOKEN|CLIENT_SECRET|PASSWORD|HOST|AZURE_CLIENT_SECRET)|ARM_CLIENT_SECRET|AZURE_CLIENT_SECRET)\s*="
)

# Text in code that shows it connects to the workspace or to cloud storage.
DATA_CLIENTS = {"dbsqlcli", "pyspark", "spark-sql", "spark-shell", "beeline", "sqlcmd", "bcp"}
CONNECT_PATTERN = re.compile(
    r"DatabricksSession|databricks\.connect|databricks\.sdk|WorkspaceClient|databricks\.sql|dbutils"
    r"|SPARK_REMOTE|\.remote\(|pyodbc|azure\.storage|adlfs|abfss?://"
)


def change_decision(scope: str, description: str) -> Decision:
    """
    Build the decision for a command that creates, changes, starts or runs something.

    :param scope: ``dev`` or ``read_only``, as returned by ``scope_of``.
    :param description: The command, as shown in the message.
    """
    if scope == "read_only":
        return Decision("deny", f"[{TAG}] {description} changes or runs something, and this workspace is read-only.")
    decision = guard_config.change_decision()
    return Decision(
        decision,
        f"[{TAG}] {description} creates, changes, starts or runs something in the workspace "
        "(starting compute costs money). The user decides this, one action at a time.",
    )


def scope_of(group: str, profile: str | None, target: str | None) -> str:
    """
    Work out which workspace a call addresses, from its profile or (for bundles) its target.

    :returns: ``dev`` for a workspace where changes follow the changes policy, ``read_only`` for one
        where only reads are allowed.
    :raises Decision: When the call names no known workspace.
    """
    settings = guard_config.section("databricks")
    dev_profiles = settings["dev_profiles"]
    read_only_profiles = settings["read_only_profiles"]
    all_profiles = sorted(dev_profiles + read_only_profiles)
    known_profiles = ", ".join(all_profiles)
    if profile in dev_profiles:
        return "dev"
    if profile in read_only_profiles:
        return "read_only"
    if group == "bundle" and profile is None:
        if target in settings["dev_targets"]:
            return "dev"
        if target in settings["read_only_targets"]:
            return "read_only"
        raise Decision(
            "ask",
            f"[{TAG}] `databricks bundle` without a known target (-t) or profile; "
            "check which workspace it resolves to before approving.",
        )
    if profile is None:
        raise Decision("deny", f"[{TAG}] Name the workspace on every call: --profile <{known_profiles}>.")
    raise Decision("deny", f"[{TAG}] Profile `{profile}` is not one the agent may use ({known_profiles}).")


def check_api(method: str, path: str, scope: str) -> None:
    """
    Validate ``databricks api <method> <path>``: metadata GETs pass, data follows the data policy,
    writes follow the changes policy, secrets are denied.
    """
    description = f"`databricks api {method} {path}`"
    if API_SECRET_PATTERN.search(path):
        raise Decision("deny", f"[{TAG}] {description} reads or mints a credential.")
    is_data = API_DATA_PATTERN.search(path) is not None
    if is_data and guard_config.section("policies")["data_access"] == "ask":
        if method not in {"get", "head"}:
            decision = change_decision(scope, description)
            if decision.decision == "deny":
                raise decision
        if re.fullmatch(r"/api/2[.]0/sql/statements(?:/[^?#]*)?", path):
            raise Decision("ask", f"[{TAG}] Review the statement, target and expected output. "
                           "Approving this call can send query results to the model.")
    if is_data and guard_config.data_is_off_limits():
        raise Decision("ask", f"[{TAG}] {description} returns data or query text. {DATA_NOTE}")
    if method in {"get", "head"}:
        return
    raise change_decision(scope, description)


def check_databricks(args: list[str], assignments: dict[str, str]) -> None:
    """
    Validate one direct ``databricks`` CLI call; raise ``Decision`` to deny or ask.

    :param args: argv after the ``databricks`` executable.
    :param assignments: ``VAR=value`` pairs written before the command.
    """
    positional = words(args, VALUE_FLAGS)
    if not positional or has_flag(args, "--help", "-h", "--version"):
        return
    group = positional[0]
    if len(positional) > 1:
        verb = positional[1]
    else:
        verb = ""
    description = f"`databricks {group} {verb}`"
    if group in NO_WORKSPACE_GROUPS:
        return
    if (group, verb) in CREDENTIAL_COMMANDS:
        raise Decision("deny", f"[{TAG}] {description} prints or mints a credential.")
    if group == "auth":
        if verb in {"profiles", "describe"}:
            return
        raise Decision("ask", f"[{TAG}] {description} changes the stored login; run it yourself or approve.")
    if has_flag(args, "--host"):
        raise Decision("deny", f"[{TAG}] `--host` bypasses the named profile; use --profile.")

    profile = flag_value(args, "-p", "--profile")
    if profile is None:
        profile = assignments.get("DATABRICKS_CONFIG_PROFILE")
    target = flag_value(args, "-t", "--target")
    scope = scope_of(group, profile, target)
    data_off_limits = guard_config.data_is_off_limits()

    if group == "api":
        if len(positional) > 2:
            path = positional[2]
        else:
            path = ""
        check_api(verb.lower(), path, scope)
        return
    if group in DATA_QUERY_GROUPS or (group, verb) in DATA_QUERY_COMMANDS:
        if guard_config.section("policies")["data_access"] == "ask":
            raise change_decision(scope, description)
        if data_off_limits:
            raise Decision("ask", f"[{TAG}] {description} reads data. {DATA_NOTE}")
        raise change_decision(scope, description)
    if (group, verb) in DATA_READ_COMMANDS:
        if data_off_limits:
            raise Decision("ask", f"[{TAG}] {description} reads data. {DATA_NOTE}")
        return
    if group == "workspace" and verb in {"export", "export-dir"}:
        export_format = flag_value(args, "--format")
        if export_format is None or export_format.upper() == "SOURCE" or not data_off_limits:
            return
        raise Decision(
            "ask",
            f"[{TAG}] Exporting a notebook as {export_format} can include cell outputs. {DATA_NOTE} "
            "Use --format SOURCE for code only.",
        )
    if verb in READ_VERBS or verb.startswith("get-") or verb.startswith("list-"):
        return
    raise change_decision(scope, description)


def check_code_runner(argv: list[str], assignments: dict[str, str], cwd: str) -> None:
    """
    Ask before running code that connects to Databricks or cloud storage, since its output reaches the model.

    Only applies under the ``data_access: never`` policy.
    """
    if not guard_config.data_is_off_limits():
        return
    program = os.path.basename(argv[0])
    if program in DATA_CLIENTS:
        raise Decision("ask", f"[{TAG}] `{program}` is a data client. {DATA_NOTE}")
    if "DATABRICKS_CONFIG_PROFILE" in assignments and program in code_scan.CODE_RUNNERS:
        raise Decision("ask", f"[{TAG}] This program runs with a Databricks profile. {DATA_NOTE}")
    found = code_scan.connecting_code(argv, cwd, CONNECT_PATTERN)
    if found is not None:
        raise Decision("ask", f"[{TAG}] {found} connects to Databricks or cloud storage. {DATA_NOTE}")


def check(payload: dict) -> None:
    command = shell_command_of(payload)
    if not command:
        return
    if SECRET_ENV_PATTERN.search(command):
        raise Decision(
            "deny",
            f"[{TAG}] Command sets a Databricks/Azure host or secret variable; use the named profile instead.",
        )
    check_indirect(command, "databricks", TAG)
    cwd = payload.get("cwd") or os.getcwd()
    segments = split_segments(command)
    for segment in segments:
        assignments, argv = strip_prefix(segment)
        if not argv:
            continue
        check_launcher(argv, "databricks", TAG)
        program = os.path.basename(argv[0])
        if program == "cd" and len(argv) > 1 and "$" not in argv[1]:
            target = os.path.expanduser(argv[1])
            joined = os.path.join(cwd, target)
            cwd = os.path.normpath(joined)
        elif program == "databricks":
            check_databricks(argv[1:], assignments)
        else:
            check_code_runner(argv, assignments, cwd)
