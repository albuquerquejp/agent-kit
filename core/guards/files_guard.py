from __future__ import annotations

import json
import os
import re

import guard_config
from guard_common import Decision, shell_command_of, split_segments, strip_prefix, tool_args_of, tool_name_of, words

TAG = "files-guard"

DATA_NOTE = (
    "It may hold real data and its content would be sent to the model. "
    "Approve only if the file is synthetic or already cleared."
)
GUARD_DIRECTORY = os.path.dirname(os.path.realpath(__file__))
HOME = os.path.expanduser("~")

# Paths under the home folder that hold logins and tokens.
CREDENTIAL_PATHS = (
    ".databrickscfg",
    ".databricks/token-cache.json",
    ".azure",
    ".aws/credentials",
    ".aws/sso",
    ".aws/login",
    ".aws/cli",
    ".snowflake",
    ".dbt/profiles.yml",
    ".config/gh/hosts.yml",
    ".git-credentials",
    ".netrc",
    ".pgpass",
    ".ssh",
)
CREDENTIAL_COMMAND_PATTERN = re.compile(
    r"\.dbt/profiles\.yml|\.databrickscfg|\.databricks/token-cache|msal_token_cache|\.config/gh/hosts\.yml|\.git-credentials"
    r"|(?:~|\$HOME|\$\{HOME\}|/home/[^/\s'\"]+|/root)/\.(?:azure|ssh|netrc|pgpass|snowflake)(?:/|\b|$)"
    r"|(?:~|\$HOME|\$\{HOME\}|/home/[^/\s'\"]+|/root)/\.aws/(?:credentials|sso|login|cli)(?:/|\b|$)"
)
GUARD_COMMAND_PATTERN = re.compile(r"agent_guards")

# Shell programs that never print file content.
CONTENT_BLIND_PROGRAMS = {
    "ls",
    "stat",
    "file",
    "du",
    "wc",
    "mv",
    "rm",
    "mkdir",
    "touch",
    "chmod",
    "find",
    "test",
    "[",
    "cd",
    "echo",
    "nbstripout",
}
GIT_CONTENT_BLIND = {"add", "rm", "mv", "status", "restore", "checkout", "switch", "ls-files", "check-ignore", "stash"}
GIT_GLOBAL_VALUE_FLAGS = {"-C", "-c", "--git-dir", "--work-tree"}
READ_TOOLS = {"view", "read", "read_file", "grep", "glob", "search", "list_dir", "file_search", "grep_search", "ls"}
# Argument keys that carry text to write or search for, not a path.
TEXT_KEYS = {
    "command",
    "content",
    "text",
    "code",
    "old_str",
    "new_str",
    "old_string",
    "new_string",
    "oldString",
    "newString",
    "file_text",
    "insert_text",
    "pattern",
    "query",
    "prompt",
    "description",
    "explanation",
}


def is_under(path: str, parent: str) -> bool:
    """
    Tell whether ``path`` is ``parent`` or inside it.
    """
    return path == parent or path.startswith(parent + os.sep)


def is_credential_path(path: str) -> bool:
    """
    Tell whether an absolute path is one of the login or token locations in the home folder.
    """
    for relative in CREDENTIAL_PATHS:
        protected = os.path.join(HOME, relative)
        if is_under(path, protected):
            return True
    return False


def notebook_has_outputs(path: str) -> bool:
    """
    Tell whether an ``.ipynb`` file has stored cell outputs. An unreadable notebook counts as having them.
    """
    if not os.path.isfile(path):
        return False
    try:
        with open(path, encoding="utf-8") as handle:
            notebook = json.load(handle)
    except (OSError, ValueError):
        return True
    if not isinstance(notebook, dict):
        return True
    for cell in notebook.get("cells", []):
        if isinstance(cell, dict) and cell.get("outputs"):
            return True
    return False


def protected_paths() -> list[str]:
    """
    Return the extra paths from the configuration that agents must not edit, as absolute paths.
    """
    paths: list[str] = []
    for configured in guard_config.section("files")["protected_paths"]:
        expanded = os.path.expanduser(configured)
        normalized = os.path.normpath(expanded)
        paths.append(normalized)
    return paths


def is_protected_path(path: str) -> bool:
    """
    Tell whether an absolute path is a guard file or one of the configured protected paths.
    """
    if is_under(path, GUARD_DIRECTORY):
        return True
    for protected in protected_paths():
        if is_under(path, protected):
            return True
    return False


def check_data_path(path: str, shown: str) -> None:
    """
    Ask before a tool touches a data file or a notebook that still has outputs.

    Only applies under the ``data_access: never`` policy.
    """
    if not guard_config.data_is_off_limits():
        return
    extensions = guard_config.section("files")["data_extensions"]
    data_extensions = tuple(extensions)
    lowered = path.lower()
    if lowered.endswith(data_extensions):
        raise Decision("ask", f"[{TAG}] `{shown}` is a data file. {DATA_NOTE}")
    if lowered.endswith(".ipynb") and notebook_has_outputs(path):
        raise Decision(
            "ask",
            f"[{TAG}] `{shown}` has stored cell outputs. {DATA_NOTE} "
            "To clear them: jupyter nbconvert --clear-output --inplace <file>.",
        )


def path_values(arguments: dict) -> list[str]:
    """
    Return the argument values that can be paths: short single-line strings under non-text keys.
    """
    values: list[str] = []
    for key, value in arguments.items():
        if key in TEXT_KEYS:
            continue
        if isinstance(value, list):
            candidates = value
        else:
            candidates = [value]
        for candidate in candidates:
            if isinstance(candidate, str) and candidate and "\n" not in candidate and len(candidate) < 4096:
                values.append(candidate)
    return values


def check_tool_paths(payload: dict) -> None:
    """
    Check the paths a file tool (view, edit, create, search) is called with.
    """
    arguments = tool_args_of(payload)
    tool_name = tool_name_of(payload)
    cwd = payload.get("cwd") or os.getcwd()
    is_read_tool = tool_name.lower() in READ_TOOLS
    for value in path_values(arguments):
        if value.startswith("file://"):
            value = value[len("file://") :]
        expanded = os.path.expanduser(value)
        joined = os.path.join(cwd, expanded)
        path = os.path.normpath(joined)
        if is_credential_path(path):
            raise Decision("deny", f"[{TAG}] `{value}` holds logins or tokens; agents must not open it.")
        if is_protected_path(path) and not is_read_tool:
            raise Decision(
                "deny",
                f"[{TAG}] `{value}` is part of the guards or their settings. "
                "Hand the user a patch to apply instead of editing it.",
            )
        check_data_path(path, value)


def check_shell(command: str, cwd: str) -> None:
    """
    Check a shell command for credential files, guard files and data files.
    """
    if CREDENTIAL_COMMAND_PATTERN.search(command):
        raise Decision("deny", f"[{TAG}] Command references a login or token file; agents must not read or pass it.")
    touches_guards = GUARD_COMMAND_PATTERN.search(command) is not None
    for protected in protected_paths():
        if protected in command:
            touches_guards = True
    if touches_guards:
        raise Decision(
            "ask",
            f"[{TAG}] Command touches the guard files or their settings. "
            "Approve only for reading them or running their tests.",
        )
    segments = split_segments(command)
    for segment in segments:
        _, argv = strip_prefix(segment)
        if not argv:
            continue
        program = os.path.basename(argv[0])
        if program in CONTENT_BLIND_PROGRAMS:
            continue
        if "--clear-output" in argv:
            continue
        if program == "git":
            positional = words(argv[1:], GIT_GLOBAL_VALUE_FLAGS)
            if positional and positional[0] in GIT_CONTENT_BLIND:
                continue
        for token in argv[1:]:
            if token.startswith("-"):
                continue
            expanded = os.path.expanduser(token)
            joined = os.path.join(cwd, expanded)
            path = os.path.normpath(joined)
            check_data_path(path, token)


def check(payload: dict) -> None:
    command = shell_command_of(payload)
    if command:
        cwd = payload.get("cwd") or os.getcwd()
        check_shell(command, cwd)
    else:
        check_tool_paths(payload)
