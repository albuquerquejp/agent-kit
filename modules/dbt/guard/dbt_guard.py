from __future__ import annotations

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
    words,
)

TAG = "dbt-guard"

DATA_NOTE = (
    "Its output can contain data rows and would be sent to the model. "
    "Approve only if you are sure it cannot; otherwise run it yourself."
)

VALUE_FLAGS = {
    "-t",
    "--target",
    "--profile",
    "--profiles-dir",
    "--project-dir",
    "-s",
    "--select",
    "-m",
    "--models",
    "--exclude",
    "--selector",
    "--vars",
    "--threads",
    "--state",
    "--defer-state",
    "--favor-state",
    "--args",
    "--output",
    "--output-keys",
    "--resource-type",
    "--resource-types",
    "--log-level",
    "--log-format",
    "--log-path",
    "--target-path",
    "--inline",
    "--limit",
    "--indirect-selection",
    "--event-time-start",
    "--event-time-end",
}
# Commands that never open a warehouse connection, or only test it.
LOCAL_COMMANDS = {"parse", "ls", "list", "deps", "clean", "debug"}
# Commands that connect to resolve the project: introspection and catalog queries, nothing is built.
METADATA_COMMANDS = {"compile", "docs generate"}
# Commands that run queries on the warehouse and report results without building models.
QUERY_COMMANDS = {"test", "source freshness"}
# Commands that create or replace objects, load data or run arbitrary macros.
CHANGE_COMMANDS = {"run", "build", "seed", "snapshot", "run-operation", "clone", "retry"}
TWO_WORD_GROUPS = {"docs", "source"}
SECRET_ENV_PATTERN = re.compile(r"\bDBT_ENV_SECRET_\w*\s*=")


def command_of(positional: list[str]) -> str:
    """
    Return the dbt command as one string, joining the two-word forms (``docs generate``, ``source freshness``).
    """
    first = positional[0]
    if first in TWO_WORD_GROUPS and len(positional) > 1:
        return f"{first} {positional[1]}"
    return first


def scope_of(target: str | None) -> str:
    """
    Classify a dbt target as ``dev``, ``read_only``, ``unknown`` or ``missing`` (none was passed).
    """
    settings = guard_config.section("dbt")
    if target is None:
        return "missing"
    if target in settings["dev_targets"]:
        return "dev"
    if target in settings["read_only_targets"]:
        return "read_only"
    return "unknown"


def known_targets() -> str:
    settings = guard_config.section("dbt")
    names = sorted(settings["dev_targets"] + settings["read_only_targets"])
    return ", ".join(names)


def check_dbt(args: list[str], assignments: dict[str, str]) -> None:
    """
    Validate one ``dbt`` call; raise ``Decision`` to deny or ask.

    :param args: argv after the ``dbt`` executable.
    :param assignments: ``VAR=value`` pairs written before the command.
    """
    positional = words(args, VALUE_FLAGS)
    if not positional or has_flag(args, "--help", "-h", "--version", "-V"):
        return
    command = command_of(positional)
    if command in LOCAL_COMMANDS:
        return
    target = flag_value(args, "-t", "--target")
    if target is None:
        target = assignments.get("DBT_TARGET")
    scope = scope_of(target)
    names = known_targets()
    if target is None:
        shown_target = "the default target"
    else:
        shown_target = f"target `{target}`"
    if scope in {"missing", "unknown"}:
        which = f"[{TAG}] `dbt {command}` on {shown_target}: name a known target with --target <{names}>"
    else:
        which = ""

    if command in METADATA_COMMANDS:
        if which:
            raise Decision("ask", f"{which}, or approve if you know which warehouse this resolves to.")
        return
    if command == "show":
        if guard_config.data_is_off_limits():
            raise Decision("ask", f"[{TAG}] `dbt show` prints rows. {DATA_NOTE}")
        if which:
            raise Decision("ask", f"{which}, or approve if you know which warehouse this resolves to.")
        return
    if command in QUERY_COMMANDS:
        if which:
            raise Decision("ask", f"{which}, or approve if you know which warehouse this resolves to.")
        if guard_config.data_is_off_limits():
            raise Decision(
                "ask",
                f"[{TAG}] `dbt {command}` runs queries on the data and can store or print failing rows. {DATA_NOTE}",
            )
        if scope == "read_only":
            raise Decision(
                "ask",
                f"[{TAG}] `dbt {command}` runs queries on {shown_target} and can store failures there. "
                "Approve only if that is intended.",
            )
        return
    if command in CHANGE_COMMANDS:
        if which:
            raise Decision("deny", f"{which}. It builds or changes objects, so the target must be explicit.")
        if scope == "read_only":
            raise Decision("deny", f"[{TAG}] `dbt {command}` builds or changes objects, and {shown_target} is read-only.")
        if has_flag(args, "--full-refresh", "-f"):
            extra = " With --full-refresh it rebuilds incremental models from scratch."
        else:
            extra = ""
        raise Decision(
            guard_config.change_decision(),
            f"[{TAG}] `dbt {command}` builds or changes objects on {shown_target} and uses warehouse compute.{extra} "
            "The user decides this, one action at a time.",
        )
    raise Decision("ask", f"[{TAG}] `dbt {command}` is not on the list of known commands; approve only if intended.")


def check(payload: dict) -> None:
    command = shell_command_of(payload)
    if not command:
        return
    if not re.search(r"\bdbt\b|DBT_", command):
        return
    if SECRET_ENV_PATTERN.search(command):
        raise Decision("deny", f"[{TAG}] Command sets a DBT_ENV_SECRET variable; agents must not pass credentials.")
    check_indirect(command, "dbt", TAG)
    segments = split_segments(command)
    for segment in segments:
        assignments, argv = strip_prefix(segment)
        check_launcher(argv, "dbt", TAG)
        arguments = tool_arguments(argv, "dbt")
        if arguments is not None:
            check_dbt(arguments, assignments)
