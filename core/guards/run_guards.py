#!/usr/bin/env python3
from __future__ import annotations

import importlib
import json
import os
import re
import sys

import guard_config
from guard_common import Decision, format_decision, most_restrictive, tool_args_of, tool_name_of

GUARD_NAME_PATTERN = re.compile(r"^[a-z][a-z0-9_]*_guard$")


def load_checks() -> list[tuple[str, object]]:
    """
    Import the guards listed under ``guards`` in the configuration and return their ``check`` functions.

    :returns: Pairs of guard name and check function, in configuration order.
    :raises guard_config.ConfigError: When the configuration cannot be read or names an unknown guard.
    """
    names = guard_config.active()["guards"]
    checks: list[tuple[str, object]] = []
    for name in names:
        if not isinstance(name, str) or not GUARD_NAME_PATTERN.match(name):
            raise guard_config.ConfigError(f"invalid guard name {name!r}")
        try:
            module = importlib.import_module(name)
        except ImportError as error:
            raise guard_config.ConfigError(f"cannot import guard {name}: {error}")
        checks.append((name, module.check))
    return checks


def run_checks(payload: dict) -> Decision | None:
    """
    Run every configured guard on one tool call and return the most restrictive decision, or ``None``
    for no opinion.

    A guard that fails with an unexpected error counts as ``ask``, and so does a configuration that
    cannot be read, so a bug never lets a call through silently.
    """
    try:
        checks = load_checks()
    except guard_config.ConfigError as error:
        return Decision("ask", f"[agent-guards] configuration problem ({error}); review this call manually.")
    decisions: list[Decision] = []
    for name, check in checks:
        try:
            check(payload)
        except Decision as decision:
            decisions.append(decision)
        except Exception as exc:  # noqa: BLE001  # fail towards asking, never towards allowing
            reason = f"[{name}] guard error ({type(exc).__name__}: {exc}); review this call manually."
            decisions.append(Decision("ask", reason))
    return most_restrictive(decisions)


def log_call(payload: dict, decision: Decision | None) -> None:
    """
    Append the tool name, argument keys and decision to the file named by ``AGENT_GUARD_LOG``.

    Argument values are left out on purpose. Use it once after installing, to see what each agent
    harness calls its tools.
    """
    log_path = os.environ.get("AGENT_GUARD_LOG")
    if not log_path:
        return
    arguments = tool_args_of(payload)
    if decision is None:
        outcome = "pass"
    else:
        outcome = decision.decision
    record = {
        "tool": tool_name_of(payload),
        "argument_keys": sorted(arguments),
        "payload_keys": sorted(payload),
        "decision": outcome,
    }
    line = json.dumps(record)
    with open(log_path, "a", encoding="utf-8") as handle:
        handle.write(f"{line}\n")


def main(arguments: list[str]) -> None:
    if len(arguments) == 2 and arguments[0] == "--config":
        try:
            guard_config.load(arguments[1])
        except guard_config.ConfigError as error:
            reason = f"[agent-guards] configuration problem ({error}); review this call manually."
            print(format_decision({}, "ask", reason))
            return
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        payload = None
    if not isinstance(payload, dict):
        print(format_decision({}, "ask", "[agent-guards] could not read the hook payload; review this call manually."))
        return
    decision = run_checks(payload)
    try:
        log_call(payload, decision)
    except OSError:
        pass
    if decision is None:
        print("{}")
    else:
        print(format_decision(payload, decision.decision, decision.reason))


if __name__ == "__main__":
    main(sys.argv[1:])
