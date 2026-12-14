from __future__ import annotations

import copy
import json
import os

CONFIG_FILE = os.path.join(os.path.dirname(os.path.realpath(__file__)), "guard_config.json")

# The strictest settings. A profile only has to list what it changes.
DEFAULTS = {
    "guards": [],
    "policies": {
        "data_access": "never",
        "changes": "ask",
    },
    "git": {
        "commits": "deny",
        "push": "deny",
        "scratch_roots": ["/tmp/"],
        "protected_roots": [],
    },
    "files": {
        "data_extensions": [".csv", ".tsv", ".parquet", ".avro", ".orc", ".xlsx", ".xls", ".jsonl", ".ndjson", ".dbc"],
        "protected_paths": [],
    },
    "databricks": {
        "dev_profiles": [],
        "dev_targets": [],
        "read_only_profiles": [],
        "read_only_targets": [],
    },
    "aws": {
        "dev_profiles": [],
        "read_only_profiles": [],
    },
    "snowflake": {
        "dev_connections": [],
        "read_only_connections": [],
    },
    "dbt": {
        "dev_targets": [],
        "read_only_targets": [],
    },
}
ALLOWED_VALUES = {
    ("policies", "data_access"): {"never", "allowed"},
    ("policies", "changes"): {"ask", "deny"},
    ("git", "commits"): {"deny", "ask", "allow"},
    ("git", "push"): {"deny", "ask", "allow"},
}

_active: dict | None = None


class ConfigError(Exception):
    """
    Raised when the guard configuration is missing or has a value the guards do not understand.
    """


def merged_with_defaults(config: dict) -> dict:
    """
    Return the defaults with the given configuration laid over them, one section at a time.

    :param config: Configuration as written in a profile.
    :raises ConfigError: When a setting has a value outside its allowed set.
    """
    merged = copy.deepcopy(DEFAULTS)
    for key, value in config.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key].update(value)
        else:
            merged[key] = value
    for (section_name, setting), allowed in ALLOWED_VALUES.items():
        value = merged[section_name][setting]
        if value not in allowed:
            allowed_text = ", ".join(sorted(allowed))
            raise ConfigError(f"{section_name}.{setting} is {value!r}; allowed: {allowed_text}")
    return merged


def load(path: str | None = None) -> dict:
    """
    Read the configuration file and make it the active configuration.

    :param path: File to read; the ``guard_config.json`` next to the guards when omitted.
    :raises ConfigError: When the file is missing, is not a JSON object or has an invalid setting.
    """
    global _active
    if path is None:
        path = CONFIG_FILE
    try:
        with open(path, encoding="utf-8") as handle:
            config = json.load(handle)
    except (OSError, ValueError) as error:
        raise ConfigError(f"cannot read {path}: {error}")
    if not isinstance(config, dict):
        raise ConfigError(f"{path} is not a JSON object")
    _active = merged_with_defaults(config)
    return _active


def use(config: dict) -> None:
    """
    Make a configuration dict the active one. Used by the tests.
    """
    global _active
    _active = merged_with_defaults(config)


def active() -> dict:
    """
    Return the active configuration, loading the file on first use.
    """
    if _active is None:
        return load()
    return _active


def section(name: str) -> dict:
    """
    Return one section of the active configuration, or an empty dict when the profile has none.
    """
    value = active().get(name)
    if isinstance(value, dict):
        return value
    return {}


def data_is_off_limits() -> bool:
    """
    Tell whether the agent must not read data (the ``data_access: never`` policy).
    """
    return section("policies")["data_access"] == "never"


def change_decision() -> str:
    """
    Return the decision for a command that creates or changes something: ``ask`` or ``deny``.
    """
    return section("policies")["changes"]
