from __future__ import annotations

import json
import os
import re
import shlex

SHELL_WRAPPERS = {
    "env",
    "time",
    "nice",
    "nohup",
    "timeout",
    "command",
    "builtin",
    "exec",
}
# Programs that run another command from their arguments; a guarded tool behind them would skip the checks.
LAUNCHERS = {
    "xargs",
    "sudo",
    "watch",
    "parallel",
    "find",
    "script",
    "su",
    "doas",
}
# Programs that commonly run a project tool inside an environment or a container.
ENVIRONMENT_WRAPPERS = {"uv", "uvx", "poetry", "pipenv", "hatch", "pdm", "docker", "docker-compose", "podman", "astro"}
SEVERITY = {"deny": 2, "ask": 1}


class Decision(Exception):
    """
    Raised by a check to stop and report a preToolUse decision.

    :param decision: ``deny`` or ``ask``.
    :param reason: Message shown to the user and the agent.
    """

    def __init__(self, decision: str, reason: str) -> None:
        super().__init__(reason)
        self.decision = decision
        self.reason = reason


def tool_name_of(payload: dict) -> str:
    """
    Return the tool name from a Copilot (``toolName``) or Claude-style (``tool_name``) payload.
    """
    name = payload.get("toolName")
    if name is None:
        name = payload.get("tool_name")
    if name is None:
        return ""
    return str(name)


def tool_args_of(payload: dict) -> dict:
    """
    Return the tool arguments as a dict.

    Copilot sends ``toolArgs`` as an object or as a JSON string, and the Claude-style payload sends
    ``tool_input``. Anything that is not a JSON object becomes an empty dict.
    """
    raw = payload.get("toolArgs")
    if raw is None:
        raw = payload.get("tool_input")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return {}
    if isinstance(raw, dict):
        return raw
    return {}


def shell_command_of(payload: dict) -> str:
    """
    Return the shell command of a tool call, or an empty string when the tool does not run one.

    The check looks at the arguments and not at the tool name, because the shell tool is named
    differently in each Copilot surface.
    """
    arguments = tool_args_of(payload)
    command = arguments.get("command")
    if isinstance(command, str):
        return command
    return ""


def format_decision(payload: dict, decision: str, reason: str) -> str:
    """
    Build the JSON text of a decision in the shape the calling harness expects.

    :param payload: Hook payload, used to tell the Copilot shape from the Claude-style shape.
    :param decision: ``deny`` or ``ask``.
    :param reason: Message shown to the user and the agent.
    """
    if "tool_name" in payload and "toolName" not in payload:
        output = {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": decision,
                "permissionDecisionReason": reason,
            }
        }
    else:
        output = {"permissionDecision": decision, "permissionDecisionReason": reason}
    return json.dumps(output)


def most_restrictive(decisions: list[Decision]) -> Decision | None:
    """
    Pick the decision to report when several checks raised one: ``deny`` wins over ``ask``.
    """
    chosen = None
    for decision in decisions:
        if chosen is None:
            chosen = decision
        elif SEVERITY.get(decision.decision, 0) > SEVERITY.get(chosen.decision, 0):
            chosen = decision
    return chosen


def newlines_to_separators(command: str) -> str:
    """
    Replace newlines outside quotes with `` ; `` so each line is checked as its own command.
    """
    characters: list[str] = []
    quote = ""
    escaped = False
    for character in command:
        if escaped:
            escaped = False
        elif character == "\\" and quote != "'":
            escaped = True
        elif quote and character == quote:
            quote = ""
        elif not quote and character in {"'", '"'}:
            quote = character
        elif not quote and character == "\n":
            characters.append(" ; ")
            continue
        characters.append(character)
    return "".join(characters)


def split_segments(command: str) -> list[list[str]]:
    """
    Split a shell command into simple-command argv lists on ``&&``, ``||``, ``;``, ``|`` and newlines.

    :param command: Raw shell command.
    :returns: One argv list per simple command.
    :raises Decision: When the command cannot be parsed.
    """
    separated = newlines_to_separators(command)
    lexer = shlex.shlex(separated, posix=True, punctuation_chars=";&|")
    lexer.whitespace_split = True
    segments: list[list[str]] = [[]]
    try:
        for token in lexer:
            if token and set(token) <= set(";&|"):
                segments.append([])
            else:
                segments[-1].append(token)
    except ValueError:
        raise Decision("ask", "Could not parse the command; simplify it so it can be checked.")
    return [segment for segment in segments if segment]


def strip_prefix(argv: list[str]) -> tuple[dict[str, str], list[str]]:
    """
    Remove leading ``VAR=value`` assignments and wrapper commands such as ``env`` or ``time``.

    :param argv: One simple command.
    :returns: The assignments found and the remaining argv.
    """
    assignments: dict[str, str] = {}
    index = 0
    while index < len(argv):
        token = argv[index]
        if index > 0:
            previous = os.path.basename(argv[index - 1])
        else:
            previous = ""
        if re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", token):
            name, _, value = token.partition("=")
            assignments[name] = value
        elif os.path.basename(token) in SHELL_WRAPPERS:
            pass
        elif token.startswith("-") and previous in SHELL_WRAPPERS:
            pass
        else:
            break
        index += 1
    return assignments, argv[index:]


def flag_value(args: list[str], *names: str) -> str | None:
    """
    Return the value of the last occurrence of a flag, supporting ``--flag value`` and ``--flag=value``.
    """
    value = None
    for index, token in enumerate(args):
        for name in names:
            if token == name and index + 1 < len(args):
                value = args[index + 1]
            elif token.startswith(name + "="):
                value = token.split("=", 1)[1]
    return value


def has_flag(args: list[str], *names: str) -> bool:
    """
    Tell whether any of the flags appears, alone or as ``--flag=value``.
    """
    for token in args:
        name = token.split("=", 1)[0]
        if name in names:
            return True
    return False


def words(args: list[str], value_flags: set[str]) -> list[str]:
    """
    Return the positional words of a command, skipping flags and the values of flags that take one.

    :param args: argv after the executable.
    :param value_flags: Flags whose next token is their value (when not written as ``--flag=value``).
    """
    result: list[str] = []
    skip_next = False
    for token in args:
        if skip_next:
            skip_next = False
        elif token.startswith("-"):
            skip_next = token in value_flags
        else:
            result.append(token)
    return result


def tool_arguments(argv: list[str], tool: str) -> list[str] | None:
    """
    Find a call to ``tool`` in one simple command, directly or behind an environment wrapper such as
    ``uv run``, ``poetry run`` or ``docker compose exec <service>``.

    :param argv: One simple command, after ``strip_prefix``.
    :param tool: Executable name, such as ``dbt``.
    :returns: The arguments after the tool, or ``None`` when the command does not call it.
    """
    if not argv:
        return None
    program = os.path.basename(argv[0])
    if program == tool:
        return argv[1:]
    if program in ENVIRONMENT_WRAPPERS and tool in argv[1:]:
        position = argv.index(tool, 1)
        return argv[position + 1 :]
    return None


def check_indirect(command: str, tool: str, tag: str) -> None:
    """
    Deny commands that run ``tool`` through a shell wrapper, ``eval``, a subshell or a launcher.

    :param command: Raw shell command.
    :param tool: Executable name the guard checks, such as ``az``.
    :param tag: Guard name used in messages.
    """
    escaped = re.escape(tool)
    message = f"[{tag}] Call `{tool}` directly, not through bash -c, eval or a subshell, so it can be checked."
    wrapped = rf"(bash|sh|zsh)\s+-c[^|;&]*\b{escaped}\s|\beval\b[^|;&]*\b{escaped}\s"
    if re.search(wrapped, command):
        raise Decision("deny", message)
    # Inside single quotes, backticks and $( are literal text (a JMESPath literal, for example), so drop those parts.
    unquoted = re.sub(r"'[^']*'", "''", command)
    substituted = rf"\$\([^)]*\b{escaped}\s|`[^`]*\b{escaped}\s"
    if re.search(substituted, unquoted):
        raise Decision("deny", message)


def check_launcher(argv: list[str], tool: str, tag: str) -> None:
    """
    Deny ``tool`` behind a launcher such as ``xargs`` or ``sudo`` in one simple command.
    """
    if not argv:
        return
    program = os.path.basename(argv[0])
    if program in LAUNCHERS and tool in argv[1:]:
        raise Decision("deny", f"[{tag}] Call `{tool}` directly, not through {program}, so it can be checked.")
