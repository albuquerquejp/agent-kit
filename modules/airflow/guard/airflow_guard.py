from __future__ import annotations

import os
import re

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
    tool_arguments,
)

TAG = "airflow-guard"

DATA_NOTE = (
    "Task logs and XCom values can contain data rows and would be sent to the model. "
    "Approve only if you are sure they do not; otherwise read them yourself."
)

# Read-only subcommands per group. An empty set means the group itself is the command.
READ_COMMANDS = {
    "version": set(),
    "info": set(),
    "cheat-sheet": set(),
    "plugins": set(),
    "providers": {"list", "get", "links", "widgets", "hooks", "triggers", "behaviours", "logging", "secrets", "auth"},
    "dags": {
        "list",
        "list-runs",
        "list-jobs",
        "list-import-errors",
        "show",
        "show-dependencies",
        "details",
        "next-execution",
        "report",
        "state",
    },
    "tasks": {"list", "state", "states-for-dag-run", "failed-deps", "render"},
    "variables": {"list"},
    "pools": {"list", "get", "export"},
    "roles": {"list"},
    "users": {"list"},
    "jobs": {"check"},
    "db": {"check", "check-migrations"},
}
# Commands that print stored secrets: connection passwords, variable values, the configuration.
SECRET_COMMANDS = {
    ("connections", "list"),
    ("connections", "get"),
    ("connections", "export"),
    ("variables", "get"),
    ("variables", "export"),
    ("config", "list"),
    ("config", "get-value"),
}
TEST_COMMANDS = {("dags", "test"), ("tasks", "test")}
SECRET_ENV_PATTERN = re.compile(r"^AIRFLOW_CONN_|^AIRFLOW__.*(FERNET_KEY|SQL_ALCHEMY_CONN|SECRET|PASSWORD)")

# REST API: paths whose GET responses can hold secrets, and paths that return task output.
API_PATTERN = re.compile(r"/api/v[12](/[^\s?#]*)?")
API_SECRET_PATHS = ("/variables", "/connections", "/config")
API_DATA_PATTERN = re.compile(r"/logs\b|/xcomEntries\b")
HTTP_CLIENTS = {"curl", "wget", "http", "https"}
HTTP_DATA_FLAGS = ("-d", "--data", "--data-raw", "--data-binary", "--data-urlencode", "--json", "-F", "--form", "-T")
HTTP_METHODS = {"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE"}
DEFAULT_API_HOSTS = ["localhost:8080", "127.0.0.1:8080"]

ASTRO_LOCAL_READS = {"parse", "pytest", "ps", "upgrade-test"}


def change_decision(description: str, detail: str) -> Decision:
    """
    Build the decision for a command that changes Airflow state or runs task code.
    """
    return Decision(
        guard_config.change_decision(),
        f"[{TAG}] {description} {detail} The user decides this, one action at a time.",
    )


def check_airflow(args: list[str]) -> None:
    """
    Validate one ``airflow`` CLI call; raise ``Decision`` to deny or ask.

    :param args: argv after the ``airflow`` executable.
    """
    positional = [token for token in args if not token.startswith("-")]
    if not positional or has_flag(args, "--help", "-h"):
        return
    group = positional[0]
    if len(positional) > 1:
        action = positional[1]
    else:
        action = ""
    description = f"`airflow {group} {action}`".replace(" `", "`")
    if (group, action) in SECRET_COMMANDS:
        raise Decision(
            "deny", f"[{TAG}] {description} prints stored secrets (connection passwords, variable values, config)."
        )
    if group in READ_COMMANDS:
        actions = READ_COMMANDS[group]
        if not actions or action in actions:
            return
    if (group, action) in TEST_COMMANDS:
        raise change_decision(description, "runs task code for real, against whatever connections are configured.")
    raise change_decision(description, "changes Airflow state, starts a service or runs tasks.")


def check_astro(args: list[str]) -> None:
    """
    Validate one ``astro`` CLI call: local parse and tests pass, ``dev run`` follows the Airflow rules.
    """
    positional = [token for token in args if not token.startswith("-")]
    if not positional or has_flag(args, "--help", "-h") or positional[0] == "version":
        return
    if positional[0] == "dev" and len(positional) > 1:
        action = positional[1]
        if action in ASTRO_LOCAL_READS:
            return
        if action == "run":
            position = args.index("run")
            check_airflow(args[position + 1 :])
            return
        if action == "logs":
            if guard_config.data_is_off_limits():
                raise Decision("ask", f"[{TAG}] `astro dev logs` prints scheduler and task logs. {DATA_NOTE}")
            return
    joined = " ".join(positional[:2])
    raise change_decision(f"`astro {joined}`", "starts, stops or deploys an Airflow environment.")


def api_hosts() -> list[str]:
    settings = guard_config.section("airflow")
    hosts = settings.get("api_hosts")
    if isinstance(hosts, list):
        return hosts
    return DEFAULT_API_HOSTS


def http_method(program: str, args: list[str]) -> str:
    """
    Work out the HTTP method of a ``curl``, ``wget`` or HTTPie call.
    """
    explicit = flag_value(args, "-X", "--request", "--method")
    if explicit is not None:
        return explicit.upper()
    if program in {"http", "https"}:
        for token in args:
            if token.upper() in HTTP_METHODS:
                return token.upper()
        has_fields = False
        for token in args:
            if not token.startswith("-") and "://" not in token and ("=" in token or ":=" in token):
                has_fields = True
        if has_fields:
            return "POST"
        return "GET"
    if has_flag(args, *HTTP_DATA_FLAGS) or has_flag(args, "--post-data", "--post-file"):
        return "POST"
    return "GET"


def check_api_call(program: str, args: list[str]) -> None:
    """
    Validate an HTTP call to an Airflow REST API on one of the configured hosts.
    """
    url = ""
    hosts = api_hosts()
    for token in args:
        is_api = API_PATTERN.search(token) is not None
        on_host = False
        for host in hosts:
            if host in token:
                on_host = True
        if is_api and on_host:
            url = token
    if not url:
        return
    match = API_PATTERN.search(url)
    path = match.group(1)
    if path is None:
        path = ""
    method = http_method(program, args)
    if path.startswith(API_SECRET_PATHS):
        raise Decision("deny", f"[{TAG}] Airflow `{path}` can return secrets (variables, connections, config).")
    if method in {"GET", "HEAD"}:
        if API_DATA_PATTERN.search(path) and guard_config.data_is_off_limits():
            raise Decision("ask", f"[{TAG}] Airflow `{path}` returns task output. {DATA_NOTE}")
        return
    raise change_decision(f"`{method} {path}` on the Airflow API", "changes Airflow state or triggers runs.")


def check(payload: dict) -> None:
    command = shell_command_of(payload)
    if not command:
        return
    if not re.search(r"airflow|\bastro\b|/api/v[12]\b", command, re.I):
        return
    check_indirect(command, "airflow", TAG)
    check_indirect(command, "astro", TAG)
    segments = split_segments(command)
    for segment in segments:
        assignments, argv = strip_prefix(segment)
        for name in assignments:
            if SECRET_ENV_PATTERN.search(name):
                raise Decision(
                    "ask",
                    f"[{TAG}] `{name}` sets a connection or secret inline. Approve only if it is a test value.",
                )
        check_launcher(argv, "airflow", TAG)
        check_launcher(argv, "astro", TAG)
        if not argv:
            continue
        program = os.path.basename(argv[0])
        airflow_arguments = tool_arguments(argv, "airflow")
        if program == "astro":
            check_astro(argv[1:])
        elif airflow_arguments is not None:
            check_airflow(airflow_arguments)
        elif program in HTTP_CLIENTS:
            check_api_call(program, argv[1:])
