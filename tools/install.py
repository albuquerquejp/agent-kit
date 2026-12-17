#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time

KIT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CORE = os.path.join(KIT_ROOT, "core")
sys.path.insert(0, os.path.join(CORE, "guards"))

import guard_config  # noqa: E402

MODULES = os.path.join(KIT_ROOT, "modules")
LOCAL = os.path.join(KIT_ROOT, "local")
NOTES_TEMPLATE = os.path.join(KIT_ROOT, "profiles", "project-notes.template.md")
MANIFEST_NAME = ".agent-kit-manifest.json"
GUARDS_FOLDER = "hooks/agent_guards"
CORE_GUARDS = ["files_guard", "github_guard"]
TARGETS = ("copilot", "claude")
RENDERED_EXTENSIONS = (".md", ".py")
CONDITION_KEYS = ("target", "data_access", "changes", "commits", "push")

IF_PATTERN = re.compile(r"^\s*<!-- if (\w+)=([\w-]+(?:\|[\w-]+)*) -->\s*$")
ELSE_PATTERN = re.compile(r"^\s*<!-- else -->\s*$")
END_PATTERN = re.compile(r"^\s*<!-- end -->\s*$")
PLACEHOLDER_PATTERN = re.compile(r"\{\{(\w+)\}\}")
FRONTMATTER_PATTERN = re.compile(r"\A---\n(.*?)\n---\n", re.S)


class InstallError(Exception):
    """
    Raised for a problem the user has to fix: a bad profile, an unknown module, a broken template.
    """


def read_text(path: str) -> str:
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def read_json(path: str) -> dict:
    """
    Read a JSON object from a file.

    :raises InstallError: When the file is missing or is not a JSON object.
    """
    try:
        text = read_text(path)
        value = json.loads(text)
    except (OSError, ValueError) as error:
        raise InstallError(f"cannot read {path}: {error}")
    if not isinstance(value, dict):
        raise InstallError(f"{path} is not a JSON object")
    return value


def target_root(target: str) -> str:
    """
    Return the configuration folder of an agent harness, honouring its environment override.
    """
    if target == "copilot":
        override = os.environ.get("COPILOT_HOME")
        default = "~/.copilot"
    else:
        override = os.environ.get("CLAUDE_CONFIG_DIR")
        default = "~/.claude"
    if override:
        return os.path.abspath(override)
    return os.path.expanduser(default)


def shown_path(path: str) -> str:
    """
    Shorten a path under the home folder to ``~/...`` for messages and instructions.
    """
    home = os.path.expanduser("~")
    if path == home or path.startswith(home + os.sep):
        remainder = path[len(home) :]
        return f"~{remainder}"
    return path


def notes_relative_path(target: str) -> str:
    if target == "copilot":
        return "instructions/project-notes.instructions.md"
    return "rules/project-notes.md"


def first_or(values: list, fallback: str) -> str:
    if values:
        return values[0]
    return fallback


def render_variables(profile: dict, target: str) -> dict[str, str]:
    """
    Build the values that templates can test in ``<!-- if key=value -->`` and insert with ``{{key}}``.
    """
    root = target_root(target)
    policies = profile.get("policies", {})
    git = profile.get("git", {})
    databricks = profile.get("databricks", {})
    aws = profile.get("aws", {})
    snowflake = profile.get("snowflake", {})
    dbt = profile.get("dbt", {})
    aws_profiles = aws.get("dev_profiles", []) + aws.get("read_only_profiles", [])
    snowflake_connections = snowflake.get("dev_connections", []) + snowflake.get("read_only_connections", [])
    guards_dir = os.path.join(root, GUARDS_FOLDER)
    notes_file = os.path.join(root, notes_relative_path(target))
    return {
        "target": target,
        "data_access": policies.get("data_access", "never"),
        "changes": policies.get("changes", "ask"),
        "commits": git.get("commits", "deny"),
        "push": git.get("push", "deny"),
        "guards_dir": shown_path(guards_dir),
        "notes_file": shown_path(notes_file),
        "databricks_profile": first_or(databricks.get("dev_profiles", []), "<profile>"),
        "databricks_target": first_or(databricks.get("dev_targets", []), "<target>"),
        "aws_profile": first_or(aws_profiles, "<profile>"),
        "dbt_target": first_or(dbt.get("dev_targets", []), "<target>"),
        "snowflake_connection": first_or(snowflake_connections, "<connection>"),
    }


def apply_conditions(text: str, variables: dict[str, str], source: str) -> str:
    """
    Keep or drop the blocks between ``<!-- if key=value -->``, ``<!-- else -->`` and ``<!-- end -->``.

    Blocks do not nest.

    :raises InstallError: On an unknown key or an unbalanced block.
    """
    kept: list[str] = []
    inside = False
    keeping = True
    for number, line in enumerate(text.split("\n"), start=1):
        if_match = IF_PATTERN.match(line)
        if if_match:
            key = if_match.group(1)
            if inside or key not in CONDITION_KEYS:
                raise InstallError(f"{source}:{number}: nested block or unknown condition key `{key}`")
            inside = True
            keeping = variables[key] in if_match.group(2).split("|")
        elif ELSE_PATTERN.match(line):
            if not inside:
                raise InstallError(f"{source}:{number}: `else` outside a block")
            keeping = not keeping
        elif END_PATTERN.match(line):
            if not inside:
                raise InstallError(f"{source}:{number}: `end` outside a block")
            inside = False
            keeping = True
        elif keeping:
            kept.append(line)
    if inside:
        raise InstallError(f"{source}: a block is not closed with `<!-- end -->`")
    return "\n".join(kept)


def render(text: str, variables: dict[str, str], source: str) -> str:
    """
    Resolve conditional blocks and ``{{placeholders}}`` in a template.

    :raises InstallError: On an unknown placeholder.
    """
    resolved = apply_conditions(text, variables, source)
    names = PLACEHOLDER_PATTERN.findall(resolved)
    for name in names:
        if name not in variables:
            raise InstallError(f"{source}: unknown placeholder {{{{{name}}}}}")
        resolved = resolved.replace(f"{{{{{name}}}}}", variables[name])
    return re.sub(r"\n{3,}", "\n\n", resolved)


def context_section(profile: dict) -> str:
    """
    Build the ``## Context`` section from the profile's ``context`` lines.
    """
    lines = profile.get("context", [])
    if not lines:
        return ""
    bullets = [f"- {line}" for line in lines]
    body = "\n".join(bullets)
    return f"## Context\n\n{body}"


def module_sections(profile: dict, variables: dict[str, str]) -> str:
    """
    Render and join the ``instructions.md`` of every enabled module.
    """
    sections: list[str] = []
    for module in profile.get("modules", []):
        path = os.path.join(MODULES, module, "instructions.md")
        if os.path.isfile(path):
            text = read_text(path)
            rendered = render(text, variables, path)
            sections.append(rendered.strip())
    return "\n\n".join(sections)


def rules_text(profile: dict, variables: dict[str, str]) -> str:
    """
    Assemble the main rules file: the core rules with the profile's context and module sections.
    """
    path = os.path.join(CORE, "instructions", "rules.md")
    text = read_text(path)
    context = context_section(profile)
    modules = module_sections(profile, variables)
    text = text.replace("<!-- context -->", context)
    text = text.replace("<!-- modules -->", modules)
    rendered = render(text, variables, path)
    return rendered.strip() + "\n"


def scoped_rule(text: str, target: str) -> str:
    """
    Adapt a path-scoped rule file to the target: Copilot reads ``applyTo``, Claude Code reads ``paths``.
    """
    if target == "copilot":
        return text
    match = FRONTMATTER_PATTERN.match(text)
    if not match:
        return text
    globs: list[str] = []
    for line in match.group(1).split("\n"):
        if line.startswith("applyTo:"):
            value = line.split(":", 1)[1]
            value = value.strip().strip('"')
            globs = [part.strip() for part in value.split(",")]
    body = text[match.end() :]
    if not globs:
        return body
    path_lines = [f'  - "{glob}"' for glob in globs]
    joined = "\n".join(path_lines)
    return f"---\npaths:\n{joined}\n---\n{body}"


def notes_text(target: str) -> str:
    template = read_text(NOTES_TEMPLATE)
    if target == "copilot":
        header = '---\nname: project-notes\ndescription: Facts about the environment and settled decisions.\napplyTo: "**"\n---\n\n'
        return header + template
    return template


def files_under(folder: str) -> list[str]:
    """
    List the files under a folder as paths relative to it, skipping caches.
    """
    found: list[str] = []
    for root, directories, files in os.walk(folder):
        directories[:] = [name for name in directories if name != "__pycache__"]
        for name in sorted(files):
            full = os.path.join(root, name)
            found.append(os.path.relpath(full, folder))
    return sorted(found)


def add_skills(plan: dict[str, str], skills_folder: str, variables: dict[str, str]) -> None:
    """
    Add every file of every skill in a folder to the plan, rendering the text files.
    """
    if not os.path.isdir(skills_folder):
        return
    for relative in files_under(skills_folder):
        source = os.path.join(skills_folder, relative)
        text = read_text(source)
        if relative.endswith(RENDERED_EXTENSIONS):
            text = render(text, variables, source)
        plan[f"skills/{relative}"] = text


def guard_files(folder: str) -> list[str]:
    if not os.path.isdir(folder):
        return []
    return [name for name in sorted(os.listdir(folder)) if name.endswith(".py")]


def guard_config_text(profile: dict, guards: list[str]) -> str:
    """
    Build ``guard_config.json``: the profile's settings plus the list of guards to run.
    """
    config = {}
    for key, value in profile.items():
        if key not in {"name", "targets", "modules", "context"}:
            config[key] = value
    config["profile"] = profile.get("name", "")
    config["guards"] = guards
    files = dict(config.get("files", {}))
    protected = list(files.get("protected_paths", []))
    if LOCAL not in protected:
        protected.append(LOCAL)
    files["protected_paths"] = protected
    config["files"] = files
    try:
        guard_config.merged_with_defaults(config)
    except guard_config.ConfigError as error:
        raise InstallError(f"profile setting not valid: {error}")
    return json.dumps(config, indent=2) + "\n"


def hook_command(target: str) -> str:
    root = target_root(target)
    script = os.path.join(root, GUARDS_FOLDER, "run_guards.py")
    return f'python3 "{script}"'


def build_plan(profile: dict, target: str) -> dict[str, str]:
    """
    Work out every file to install for one target.

    :returns: Text content keyed by path relative to the target's configuration folder.
    :raises InstallError: When the profile names a module that does not exist.
    """
    variables = render_variables(profile, target)
    plan: dict[str, str] = {}
    rules = rules_text(profile, variables)
    style_source = os.path.join(CORE, "rules", "python-style.md")
    style_text = read_text(style_source)
    style = scoped_rule(style_text, target)
    if target == "copilot":
        plan["copilot-instructions.md"] = rules
        plan["instructions/python-style.instructions.md"] = style
        agents_folder = os.path.join(CORE, "copilot", "agents")
        for relative in files_under(agents_folder):
            agent_source = os.path.join(agents_folder, relative)
            plan[f"agents/{relative}"] = read_text(agent_source)
        hook = {"type": "command", "bash": hook_command(target), "timeoutSec": 10}
        registration = {"version": 1, "hooks": {"preToolUse": [hook]}}
        plan["hooks/agent-kit.json"] = json.dumps(registration, indent=2) + "\n"
    else:
        plan["rules/agent-kit.md"] = rules
        plan["rules/python-style.md"] = style

    add_skills(plan, os.path.join(CORE, "skills"), variables)
    guards = list(CORE_GUARDS)
    core_guards_folder = os.path.join(CORE, "guards")
    for name in guard_files(core_guards_folder):
        guard_source = os.path.join(core_guards_folder, name)
        plan[f"{GUARDS_FOLDER}/{name}"] = read_text(guard_source)
    for module in profile.get("modules", []):
        module_folder = os.path.join(MODULES, module)
        if not os.path.isdir(module_folder):
            available = ", ".join(sorted(os.listdir(MODULES)))
            raise InstallError(f"unknown module `{module}`; available: {available}")
        add_skills(plan, os.path.join(module_folder, "skills"), variables)
        module_guards_folder = os.path.join(module_folder, "guard")
        for name in guard_files(module_guards_folder):
            guard_source = os.path.join(module_guards_folder, name)
            plan[f"{GUARDS_FOLDER}/{name}"] = read_text(guard_source)
            if name.endswith("_guard.py") and not name.startswith("test_"):
                guards.append(name[: -len(".py")])
    plan[f"{GUARDS_FOLDER}/guard_config.json"] = guard_config_text(profile, guards)
    return plan


def write_plan(plan: dict[str, str], root: str, stamp: str) -> None:
    """
    Write the planned files, keeping a ``.bak-<stamp>`` copy of any existing file that differs.
    """
    for relative in sorted(plan):
        path = os.path.join(root, relative)
        content = plan[relative]
        if os.path.isfile(path):
            if read_text(path) == content:
                continue
            os.replace(path, f"{path}.bak-{stamp}")
            print(f"  backup   {relative} -> {relative}.bak-{stamp}")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(content)
        print(f"  install  {relative}")


def remove_empty_parents(path: str, root: str) -> None:
    """
    Remove the folders left empty above a deleted file, stopping at the configuration folder.
    """
    folder = os.path.dirname(path)
    while folder != root and folder.startswith(root + os.sep):
        if os.listdir(folder):
            return
        os.rmdir(folder)
        folder = os.path.dirname(folder)


def remove_stale(plan: dict[str, str], root: str) -> None:
    """
    Remove files a previous install wrote that are no longer part of the plan, then save the new manifest.
    """
    manifest_path = os.path.join(root, MANIFEST_NAME)
    previous: list[str] = []
    if os.path.isfile(manifest_path):
        previous = read_json(manifest_path).get("files", [])
    for relative in previous:
        path = os.path.join(root, relative)
        if relative not in plan and os.path.isfile(path):
            os.remove(path)
            print(f"  remove   {relative}")
            remove_empty_parents(path, root)
    manifest = {"files": sorted(plan)}
    with open(manifest_path, "w", encoding="utf-8") as handle:
        json.dump(manifest, handle, indent=2)


def install_notes(target: str, root: str) -> None:
    """
    Create the project notes file from the template when it does not exist yet. It is never overwritten.
    """
    relative = notes_relative_path(target)
    path = os.path.join(root, relative)
    if os.path.isfile(path):
        print(f"  kept     {relative} (yours)")
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(notes_text(target))
    print(f"  install  {relative} (fill it in)")


def run_tests(root: str) -> bool:
    """
    Run the guard tests in the installed folder.
    """
    guards_dir = os.path.join(root, GUARDS_FOLDER)
    command = [sys.executable, "-m", "unittest", "discover", "-s", guards_dir, "-p", "test_*.py"]
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode != 0:
        print(result.stderr)
        return False
    counts = re.findall(r"^Ran \d+ tests?", result.stderr, flags=re.M)
    ran = first_or(counts, "Ran the tests")
    print(f"  tests    {ran}: OK")
    return True


def claude_settings_note(root: str) -> None:
    """
    Print the hook registration for Claude Code. The installer never edits ``settings.json``.
    """
    hook = {"type": "command", "command": hook_command("claude"), "timeout": 10}
    snippet = {"hooks": {"PreToolUse": [{"matcher": "*", "hooks": [hook]}]}}
    settings_path = os.path.join(root, "settings.json")
    print(f"\n  To activate the guards in Claude Code, merge this into {shown_path(settings_path)}:")
    print(json.dumps(snippet, indent=2))


def install_target(profile: dict, target: str, with_tests: bool, stamp: str) -> bool:
    root = target_root(target)
    print(f"\n[{target}] {shown_path(root)}")
    plan = build_plan(profile, target)
    write_plan(plan, root, stamp)
    remove_stale(plan, root)
    install_notes(target, root)
    passed = True
    if with_tests:
        passed = run_tests(root)
    if target == "claude":
        claude_settings_note(root)
    return passed


def parse_arguments(arguments: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Install the agent kit for one profile.")
    default_profile = os.path.join(LOCAL, "profile.json")
    parser.add_argument("--profile", default=default_profile, help="profile JSON (default: local/profile.json)")
    parser.add_argument("--target", action="append", choices=TARGETS, help="override the profile's targets")
    parser.add_argument("--no-tests", action="store_true", help="skip the guard tests")
    return parser.parse_args(arguments)


def main(arguments: list[str]) -> int:
    options = parse_arguments(arguments)
    try:
        if not os.path.isfile(options.profile):
            raise InstallError(
                f"no profile at {options.profile}. Copy one from profiles/ to local/profile.json and edit it."
            )
        profile = read_json(options.profile)
        targets = options.target
        if not targets:
            targets = profile.get("targets", ["copilot"])
        for target in targets:
            if target not in TARGETS:
                raise InstallError(f"unknown target `{target}`")
        profile_name = profile.get("name", "")
        print(f"profile: {profile_name} ({options.profile})")
        stamp = time.strftime("%Y%m%d-%H%M%S")
        all_passed = True
        for target in targets:
            passed = install_target(profile, target, not options.no_tests, stamp)
            if not passed:
                all_passed = False
    except InstallError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    if not all_passed:
        print("\nGuard tests FAILED. Do not rely on this install until they pass.", file=sys.stderr)
        return 1
    print("\nDone. Start a new agent session, then run the smoke test in the README.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
