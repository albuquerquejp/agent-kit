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
)

TAG = "azure-guard"

DATA_NOTE = (
    "Its output can contain data rows or log lines with data and would be sent to the model. "
    "Approve only if you are sure it cannot; otherwise run it yourself."
)

LOCAL_ONLY_GROUPS = {"version", "find", "help"}
READ_VERBS = {"list", "show", "exists", "check-name", "check-name-availability", "check-existence"}
READ_VERB_PREFIXES = ("list-", "show-", "get-", "query-by-")
READ_COMMANDS = {"graph query", "bicep build", "bicep lint", "bicep version", "bicep list-versions"}
CREDENTIAL_FLAGS = ("--account-key", "--sas-token", "--connection-string", "--password", "--client-secret")
CREDENTIAL_PATTERN = re.compile(
    r"\bget-access-token\b"
    r"|\bkeys (list|renew|regenerate)\b"
    r"|\blist-keys\b|\blist-admin-keys\b|\blist-query-keys\b"
    r"|\bconnection-string"
    r"|\bgenerate-sas\b|\bgenerate-user-delegation-sas\b"
    r"|\b(sp|app|acr|appconfig) credential\b"
    r"|\bget-credentials\b|\blist-credentials\b"
    r"|\bpublishing-(credentials|profiles?)\b"
    r"|\bcreate-for-rbac\b"
    r"|^keyvault secret (show|download|backup)\b"
    r"|^keyvault (key|certificate) (download|backup)\b"
    r"|^acr login\b"
)
DATA_PATTERN = re.compile(
    r"^storage (blob|file|fs file|fs directory) (download|download-batch|query)\b"
    r"|^storage azcopy\b"
    r"|^storage message (get|peek)\b"
    r"|^storage entity (query|show)\b"
    r"|^monitor log-analytics query\b"
    r"|^monitor app-insights (query|events)\b"
    r"|^kusto query\b"
    r"|^cosmosdb\b.*\bquery\b"
    r"|^sql db export\b"
    r"|^synapse\b.*\b(query|export)\b"
    r"|^webapp log (tail|download)\b"
    r"|^container logs\b"
    r"|^appconfig kv (list|show|export)\b"
    r"|^(webapp|functionapp|containerapp) config appsettings list\b"
)
STORAGE_DATA_PLANE = {"blob", "container", "fs", "file", "share", "queue", "table", "directory", "message", "entity"}
MANAGEMENT_URL_PATTERN = re.compile(
    r"^(https://management\.azure\.com/|https://graph\.microsoft\.com/|/subscriptions\b|/providers\b|/tenants\b)", re.I
)


def command_path(args: list[str]) -> list[str]:
    """
    Return the ``az`` command words: every token before the first flag.
    """
    path: list[str] = []
    for token in args:
        if token.startswith("-"):
            break
        path.append(token)
    return path


def check_rest(args: list[str]) -> None:
    """
    Validate ``az rest``: a GET on the management or Graph API passes, anything else asks.
    """
    method = flag_value(args, "--method", "-m")
    if method is None:
        method = "get"
    url = flag_value(args, "--url", "--uri", "-u")
    if url is None:
        url = ""
    if method.lower() == "get" and MANAGEMENT_URL_PATTERN.search(url):
        return
    shown_method = method.upper()
    raise Decision(
        guard_config.change_decision(),
        f"[{TAG}] `az rest {shown_method} {url}` is not a plain management GET; it can change resources or "
        "return keys. The user decides this, one action at a time.",
    )


def check_az(args: list[str]) -> None:
    """
    Validate one direct ``az`` call; raise ``Decision`` to deny or ask.

    :param args: argv after the ``az`` executable.
    """
    path = command_path(args)
    if not path or has_flag(args, "--help", "-h"):
        return
    if path[0] in LOCAL_ONLY_GROUPS:
        return
    joined = " ".join(path)
    verb = path[-1]
    for flag in CREDENTIAL_FLAGS:
        if has_flag(args, flag):
            raise Decision("deny", f"[{TAG}] `{flag}` passes a raw credential; use your `az login` session.")
    if CREDENTIAL_PATTERN.search(joined):
        raise Decision("deny", f"[{TAG}] `az {joined}` reads or mints a credential (key, secret, token or SAS).")
    if DATA_PATTERN.search(joined):
        if guard_config.data_is_off_limits():
            raise Decision("ask", f"[{TAG}] `az {joined}` reads data or logs. {DATA_NOTE}")
        return
    if path[0] == "rest":
        check_rest(args)
        return
    is_read = verb in READ_VERBS or verb.startswith(READ_VERB_PREFIXES) or joined in READ_COMMANDS
    if not is_read:
        raise Decision(
            guard_config.change_decision(),
            f"[{TAG}] `az {joined}` creates, changes, deletes or starts something in Azure, or changes the login. "
            "The user decides this, one action at a time.",
        )
    if path[0] == "storage" and len(path) > 1 and path[1] in STORAGE_DATA_PLANE:
        auth_mode = flag_value(args, "--auth-mode")
        if auth_mode != "login":
            raise Decision(
                "deny",
                f"[{TAG}] Add `--auth-mode login` to `az {joined}`; without it the CLI fetches the storage "
                "account key.",
            )


def check(payload: dict) -> None:
    command = shell_command_of(payload)
    if not command:
        return
    if not re.search(r"\baz\b|\bazcopy\b", command):
        return
    check_indirect(command, "az", TAG)
    segments = split_segments(command)
    for segment in segments:
        _, argv = strip_prefix(segment)
        if not argv:
            continue
        check_launcher(argv, "az", TAG)
        program = os.path.basename(argv[0])
        if program == "az":
            check_az(argv[1:])
        elif program == "azcopy":
            raise Decision("ask", f"[{TAG}] `azcopy` moves data to or from storage. {DATA_NOTE}")
