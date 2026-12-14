from __future__ import annotations

import os
import re

import guard_config
from guard_common import (
    Decision,
    check_indirect,
    check_launcher,
    has_flag,
    shell_command_of,
    split_segments,
    strip_prefix,
    words,
)

TAG = "terraform-guard"

PROGRAMS = {"terraform", "tofu", "terragrunt"}
VALUE_FLAGS = {"-chdir", "-var", "-var-file", "-target", "-out", "-state", "-backend-config"}
READ_COMMANDS = {"version", "validate", "providers", "graph", "help"}
READ_STATE_ACTIONS = {"list"}
READ_WORKSPACE_ACTIONS = {"list", "show"}
CHANGE_COMMANDS = {"apply", "destroy", "import", "taint", "untaint", "refresh", "force-unlock"}


def check_terraform(program: str, args: list[str]) -> None:
    """
    Validate one ``terraform``/``tofu`` call: local checks pass, everything that uses cloud credentials asks.
    """
    positional = words(args, VALUE_FLAGS)
    if not positional or has_flag(args, "-help", "--help", "-h", "-version", "--version"):
        return
    subcommand = positional[0]
    if len(positional) > 1:
        action = positional[1]
    else:
        action = ""
    if has_flag(args, "-auto-approve", "--auto-approve"):
        raise Decision("deny", f"[{TAG}] `-auto-approve` skips the review of the plan; the user applies changes.")
    if subcommand in READ_COMMANDS:
        return
    if subcommand == "fmt" and has_flag(args, "-check", "--check"):
        return
    if subcommand == "state" and action in READ_STATE_ACTIONS:
        return
    if subcommand == "workspace" and action in READ_WORKSPACE_ACTIONS:
        return
    if subcommand in CHANGE_COMMANDS or subcommand == "state":
        raise Decision(
            guard_config.change_decision(),
            f"[{TAG}] `{program} {subcommand} {action}` changes real infrastructure or its state. "
            "The user decides this, one action at a time.",
        )
    raise Decision(
        "ask",
        f"[{TAG}] `{program} {subcommand}` runs with your cloud login, can print secret values, or rewrites files. "
        "Approve only if intended.",
    )


def check(payload: dict) -> None:
    command = shell_command_of(payload)
    if not command:
        return
    if not re.search(r"\b(terraform|tofu|terragrunt)\b", command):
        return
    for program in sorted(PROGRAMS):
        check_indirect(command, program, TAG)
    segments = split_segments(command)
    for segment in segments:
        _, argv = strip_prefix(segment)
        if not argv:
            continue
        for program in sorted(PROGRAMS):
            check_launcher(argv, program, TAG)
        program = os.path.basename(argv[0])
        if program in PROGRAMS:
            check_terraform(program, argv[1:])
