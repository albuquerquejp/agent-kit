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
    shell_command_of,
    split_segments,
    strip_prefix,
)

TAG = "snowflake-guard"

DATA_NOTE = (
    "Its output can contain data rows and would be sent to the model. "
    "Approve only if you are sure it cannot; otherwise have the agent write the query for you to run yourself."
)

# Flags that would swap credentials, identity or session settings away from the named connection.
OVERRIDE_FLAGS = {
    "--account",
    "--accountname",
    "--user",
    "--username",
    "--password",
    "--authenticator",
    "--token",
    "--token-file-path",
    "--private-key-file",
    "--private-key-path",
    "--private-key-file-pwd",
    "--role",
    "--rolename",
    "--config-file",
    "--temporary-connection",
    "-x",
    "--mfa-passcode",
    "--host",
    "--port",
    "--oauth-client-secret",
    "--secondary-roles",
    "--workload-identity-provider",
    "--client-store-temporary-credential",
}
READ_ONLY_BLOCKED_FLAGS = {
    "--warehouse",
    "--dbname",
    "--database",
    "--schema",
    "--schemaname",
}
SECRET_PATTERNS = [
    (
        re.compile(r"(?:~|\$HOME|\$\{HOME\}|/home/[^/\s'\"]+|/root)/\.snowflake(?:/|\b|$)"),
        "the ~/.snowflake credentials folder",
    ),
    (
        re.compile(r"\bSNOWFLAKE_(?:PASSWORD|PRIVATE_KEY\w*|TOKEN\w*|PAT\w*|OAUTH\w*)\b"),
        "a Snowflake secret environment variable",
    ),
    (
        re.compile(r"\.p8\b"),
        "a private key file",
    ),
]
READ_ONLY_KEYWORDS = {
    "select",
    "with",
    "show",
    "describe",
    "desc",
    "explain",
    "list",
    "ls",
}
ROW_KEYWORDS = {"select", "with"}
# Schemas that hold metadata and usage history, not business data.
METADATA_SOURCE_PATTERN = re.compile(
    r"information_schema|^snowflake\.(account_usage|organization_usage|reader_account_usage)\.", re.I
)
SOURCE_PATTERN = re.compile(r"\b(?:from|join)\s+(table\s*\(\s*)?([A-Za-z_0-9.$\"]+)", re.I)
FROM_END_PATTERN = re.compile(
    r"\b(?:where|group|order|limit|join|inner|left|right|full|cross|natural|on|qualify|having|union|except"
    r"|intersect|minus|sample|tablesample|pivot|unpivot|match_recognize)\b|[()]",
    re.I,
)
CTE_PATTERN = re.compile(r"(?:\bwith|,)\s+([A-Za-z_][A-Za-z_0-9]*)\s+as\s*\(", re.I)
ALLOWED_SYSTEM_FUNCTIONS = r"typeof|explain|get_tag|clustering_information|allowlist"
CONNECT_PATTERN = re.compile(r"snowflake\.connector|snowflake\.snowpark|snowflake\.sqlalchemy|snowflake://|\bsnowpark\b")
OTHER_CLIENTS = {"snowsql"}


def scope_of(connection: str | None) -> str:
    """
    Classify a connection name as ``dev``, ``read_only`` or ``unknown``.
    """
    settings = guard_config.section("snowflake")
    if connection in settings["dev_connections"]:
        return "dev"
    if connection in settings["read_only_connections"]:
        return "read_only"
    return "unknown"


def known_connections() -> str:
    settings = guard_config.section("snowflake")
    names = sorted(settings["dev_connections"] + settings["read_only_connections"])
    return ", ".join(names)


def statements(sql: str) -> list[str]:
    """
    Split SQL into statements after removing comments and string literals (enough to read keywords and sources).
    """
    sql = re.sub(r"--[^\n]*|/\*.*?\*/", " ", sql, flags=re.S)
    sql = re.sub(r"'(?:[^']|'')*'|\$\$.*?\$\$", "''", sql, flags=re.S)
    return [part.strip() for part in sql.split(";") if part.strip()]


def first_keyword(statement: str) -> str:
    match = re.match(r"\(*\s*([A-Za-z_]+)", statement)
    if match:
        return match.group(1).lower()
    return ""


def reads_only_metadata(statement: str) -> bool:
    """
    Tell whether a SELECT reads only metadata: every source is INFORMATION_SCHEMA, a SNOWFLAKE usage
    schema or a CTE of the same statement. A SELECT with no source (``select current_role()``) counts.
    """
    cte_names = [name.lower() for name in CTE_PATTERN.findall(statement)]
    for match in SOURCE_PATTERN.finditer(statement):
        sources = [match.group(2)]
        if match.group(1) is None:
            rest = statement[match.end() :]
            more = comma_joined_sources(rest)
            sources.extend(more)
        for source in sources:
            cleaned = source.replace('"', "")
            if cleaned.lower() in cte_names:
                continue
            if not METADATA_SOURCE_PATTERN.search(cleaned):
                return False
    return True


def comma_joined_sources(rest: str) -> list[str]:
    """
    Return the further sources of an old-style ``from a, b, c`` list.

    :param rest: Statement text right after the first source of a FROM clause.
    :returns: The first word of each comma-separated item up to the next clause.
    """
    clause = FROM_END_PATTERN.split(rest, maxsplit=1)[0]
    items = clause.split(",")[1:]
    sources: list[str] = []
    for item in items:
        tokens = item.split()
        if tokens:
            sources.append(tokens[0])
        else:
            sources.append("")
    return sources


def check_statements(sql: str, scope: str, connection: str) -> None:
    """
    Apply the data and changes policies to the SQL of one ``snow sql`` call.
    """
    writes: list[str] = []
    row_reads = 0
    for statement in statements(sql):
        keyword = first_keyword(statement)
        if keyword not in READ_ONLY_KEYWORDS:
            writes.append(keyword)
        elif keyword in ROW_KEYWORDS and not reads_only_metadata(statement):
            row_reads += 1
    found = ", ".join(sorted(set(writes)))
    if scope == "read_only":
        if writes:
            raise Decision(
                "deny",
                f"[{TAG}] `{connection}` is read-only for agents (SELECT/WITH/SHOW/DESCRIBE/EXPLAIN); found: {found}.",
            )
        if re.search(rf"\bsystem\$(?!{ALLOWED_SYSTEM_FUNCTIONS})", sql, re.I):
            raise Decision("deny", f"[{TAG}] SYSTEM$ functions are not allowed on `{connection}`.")
    if row_reads and guard_config.data_is_off_limits():
        raise Decision("ask", f"[{TAG}] The SQL selects from tables or views. {DATA_NOTE}")
    if writes:
        raise Decision(
            guard_config.change_decision(),
            f"[{TAG}] Non-read statement(s) on `{connection}`: {found}. The user decides this, one action at a time.",
        )


def check_snow(args: list[str]) -> None:
    """
    Validate one direct ``snow`` call; raise ``Decision`` to deny or ask.

    :param args: argv after the ``snow`` executable.
    """
    if not args or args[0] in {"--help", "-h", "--version"}:
        return
    positional = [token for token in args if not token.startswith("-")]
    if positional:
        subcommand = positional[0]
    else:
        subcommand = ""
    connection = flag_value(args, "-c", "--connection", "--environment")
    scope = scope_of(connection)
    names = known_connections()
    if "--help" in args:
        return
    if subcommand == "connection" and positional[1:2] == ["list"]:
        return
    if subcommand == "connection" and positional[1:2] == ["test"]:
        if scope == "unknown":
            raise Decision("deny", f"[{TAG}] snow connection test is only allowed with -c <{names}>.")
        return
    if subcommand != "sql":
        raise Decision(
            "deny",
            f"[{TAG}] Only `snow sql -c <{names}>` is allowed for agents; other snow commands can change "
            "config or objects.",
        )
    for token in args:
        name = token.split("=", 1)[0]
        if name in OVERRIDE_FLAGS:
            raise Decision(
                "deny",
                f"[{TAG}] `{name}` overrides the named connection's credentials or session; use the connection as configured.",
            )
    if scope == "unknown":
        raise Decision("deny", f"[{TAG}] snow sql must name a connection the agent may use: -c <{names}>.")

    query = flag_value(args, "-q", "--query")
    filename = flag_value(args, "-f", "--filename")
    if query is None and filename is None:
        raise Decision(
            "deny", f"[{TAG}] Pass the SQL with -q or -f; interactive or stdin snow sql sessions are not allowed."
        )
    sql = ""
    if query is not None:
        sql = query
    if filename:
        expanded = os.path.expanduser(filename)
        try:
            with open(expanded, encoding="utf-8") as handle:
                file_sql = handle.read()
        except OSError:
            raise Decision("deny", f"[{TAG}] Cannot read SQL file {filename} to check it.")
        sql = f"{sql}\n;{file_sql}"
    if scope == "read_only":
        for token in args:
            name = token.split("=", 1)[0]
            if name in READ_ONLY_BLOCKED_FLAGS:
                raise Decision(
                    "deny", f"[{TAG}] `{name}` is not allowed on `{connection}`; qualify object names in the SQL instead."
                )
    check_statements(sql, scope, connection)


def check_program(argv: list[str], assignments: dict[str, str], cwd: str) -> None:
    """
    Check a program other than ``snow`` that will connect to Snowflake.
    """
    program = os.path.basename(argv[0])
    names = known_connections()
    if program in OTHER_CLIENTS:
        raise Decision("deny", f"[{TAG}] Use `snow sql -c <{names}>`; `{program}` takes credentials the guard cannot check.")
    connection = assignments.get("SNOWFLAKE_DEFAULT_CONNECTION_NAME")
    data_off_limits = guard_config.data_is_off_limits()
    if connection is not None:
        scope = scope_of(connection)
        if scope == "unknown":
            raise Decision("deny", f"[{TAG}] SNOWFLAKE_DEFAULT_CONNECTION_NAME must be one of: {names}.")
        if data_off_limits:
            raise Decision("ask", f"[{TAG}] `{program}` runs with the Snowflake connection `{connection}`. {DATA_NOTE}")
        if scope == "read_only":
            raise Decision(
                "ask",
                f"[{TAG}] `{program}` will run against the read-only connection `{connection}`. "
                "Approve only if it only reads.",
            )
        return
    if data_off_limits:
        found = code_scan.connecting_code(argv, cwd, CONNECT_PATTERN)
        if found is not None:
            raise Decision("ask", f"[{TAG}] {found} connects to Snowflake. {DATA_NOTE}")


def check(payload: dict) -> None:
    command = shell_command_of(payload)
    if not command:
        return
    for pattern, label in SECRET_PATTERNS:
        if pattern.search(command):
            raise Decision(
                "deny",
                f"[{TAG}] Command references {label}; agents must not read or pass Snowflake credentials. "
                "Use the named connections instead.",
            )
    check_indirect(command, "snow", TAG)
    cwd = payload.get("cwd") or os.getcwd()
    segments = split_segments(command)
    for segment in segments:
        assignments, argv = strip_prefix(segment)
        if not argv:
            continue
        check_launcher(argv, "snow", TAG)
        program = os.path.basename(argv[0])
        if program == "cd" and len(argv) > 1 and "$" not in argv[1]:
            target = os.path.expanduser(argv[1])
            joined = os.path.join(cwd, target)
            cwd = os.path.normpath(joined)
        elif program == "snow":
            check_snow(argv[1:])
        else:
            check_program(argv, assignments, cwd)
