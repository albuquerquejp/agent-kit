from __future__ import annotations

import unittest

import guard_config
import run_guards

DEFAULT_CWD = "/home/someone/repo"


def use_config(guards: list[str], **sections: dict) -> None:
    """
    Activate a test configuration: the strict defaults, the given guards and any section overrides.

    :param guards: Guard module names to run, for example ``["files_guard", "github_guard"]``.
    :param sections: Sections to override, for example ``policies={"data_access": "allowed"}``.
    """
    config = dict(sections)
    config["guards"] = guards
    guard_config.use(config)


def outcome_of(payload: dict) -> str:
    """
    Run the configured guards on a payload and return ``pass``, ``ask`` or ``deny``.
    """
    decision = run_guards.run_checks(payload)
    if decision is None:
        return "pass"
    return decision.decision


def shell_outcome(command: str, cwd: str = DEFAULT_CWD) -> str:
    """
    Return the guards' outcome for a shell command, using the Copilot payload shape.
    """
    payload = {"toolName": "bash", "toolArgs": {"command": command}, "cwd": cwd}
    return outcome_of(payload)


def tool_outcome(name: str, arguments: dict, cwd: str = DEFAULT_CWD) -> str:
    """
    Return the guards' outcome for a non-shell tool call.
    """
    payload = {"toolName": name, "toolArgs": arguments, "cwd": cwd}
    return outcome_of(payload)


def assert_cases(test: unittest.TestCase, cases: list[tuple[str, str]]) -> None:
    """
    Check a list of ``(shell command, expected outcome)`` pairs, reporting each failure separately.
    """
    for command, expected in cases:
        with test.subTest(command=command):
            test.assertEqual(shell_outcome(command), expected)


def write_file(path: str, text: str) -> None:
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)
