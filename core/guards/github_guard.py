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
    words,
)

TAG = "github-guard"

GH_VALUE_FLAGS = {
    "-R",
    "--repo",
    "-X",
    "--method",
    "-f",
    "-F",
    "--field",
    "--raw-field",
    "--input",
    "-H",
    "--header",
    "-q",
    "--jq",
    "-t",
    "--template",
    "-b",
    "--body",
    "--body-file",
    "-B",
    "--base",
    "--head",
    "--title",
    "-L",
    "--limit",
    "--json",
    "-s",
    "--state",
    "-l",
    "--label",
    "-a",
    "--assignee",
    "-w",
    "--workflow",
    "-j",
    "--job",
    "--author",
    "--search",
}
GH_READ_ACTIONS = {"view", "list", "status", "diff", "checks", "download", "verify", "watch", "search"}
GH_TOP_LEVEL_READS = {"status", "search", "browse", "help", "version", "--version", "completion"}
GH_ASK = {
    "pr": {"create", "edit", "comment", "ready"},
    "issue": {"create", "comment", "edit", "close", "reopen", "develop", "pin", "unpin"},
    "run": {"rerun", "cancel"},
    "workflow": {"run", "enable", "disable"},
    "label": {"create", "edit", "clone"},
    "extension": {"install", "upgrade", "remove", "exec"},
    "repo": {"fork"},
    "auth": {"login", "logout", "refresh", "setup-git", "switch"},
}
GH_LOCAL_ONLY = {
    "pr": {"checkout"},
    "repo": {"clone", "set-default"},
}
GH_DENY_GROUPS = {"secret", "variable", "ssh-key", "gpg-key", "release", "ruleset", "cache", "codespace", "gist", "org"}
GH_API_DENY_PATTERNS = (
    (re.compile(r"/pulls/\d+/merge\b"), "merges a pull request"),
    (re.compile(r"\bAPPROVE\b"), "approves a pull request"),
)

GIT_GLOBAL_VALUE_FLAGS = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path"}
GIT_COMMIT_COMMANDS = {
    "commit",
    "merge",
    "rebase",
    "reset",
    "revert",
    "cherry-pick",
    "am",
    "commit-tree",
    "update-ref",
    "filter-branch",
    "filter-repo",
    "replace",
}
GIT_ABORT_FLAGS = ("--abort", "--quit")


def check_gh_api(args: list[str]) -> None:
    """
    Validate ``gh api``: GET and GraphQL queries pass, writes ask, merges and approvals are denied.
    """
    joined = " ".join(args)
    body = joined
    input_file = flag_value(args, "--input")
    if input_file and input_file != "-":
        expanded = os.path.expanduser(input_file)
        try:
            with open(expanded) as handle:
                file_text = handle.read()
        except OSError:
            raise Decision(
                "ask", f"[{TAG}] Could not read --input file {input_file} to check it; review the request manually."
            )
        body = f"{joined}\n{file_text}"
    for pattern, label in GH_API_DENY_PATTERNS:
        if pattern.search(body):
            raise Decision("deny", f"[{TAG}] This `gh api` call {label}; the user does that themselves.")
    method = flag_value(args, "-X", "--method")
    if method is None:
        method = ""
    method = method.upper()
    sends_fields = has_flag(args, "-f", "-F", "--field", "--raw-field", "--input")
    positional = words(args, GH_VALUE_FLAGS)
    if len(positional) > 1:
        endpoint = positional[1]
    else:
        endpoint = ""
    if endpoint == "graphql":
        if re.search(r"\bmutation\b", body):
            raise Decision(
                "ask", f"[{TAG}] GraphQL mutation posts to GitHub under your account; approve only if intended."
            )
        return
    if method == "GET":
        return
    if method == "" and not sends_fields:
        return
    if method:
        shown_method = method
    else:
        shown_method = "POST"
    raise Decision(
        "ask",
        f"[{TAG}] `gh api {endpoint}` writes to GitHub ({shown_method}) under your account; approve only if intended.",
    )


def check_gh(args: list[str]) -> None:
    """
    Validate one ``gh`` call; raise ``Decision`` to deny or ask.
    """
    positional = words(args, GH_VALUE_FLAGS)
    if not positional or has_flag(args, "--help", "-h", "--version"):
        return
    group = positional[0]
    if len(positional) > 1:
        action = positional[1]
    else:
        action = ""
    if group in GH_TOP_LEVEL_READS:
        return
    if group == "api":
        check_gh_api(args)
        return
    if group == "auth" and action == "token":
        raise Decision("deny", f"[{TAG}] `gh auth token` prints your GitHub token; agents must not run it.")
    if group == "auth" and action == "status" and has_flag(args, "-t", "--show-token"):
        raise Decision("deny", f"[{TAG}] `gh auth status --show-token` prints your GitHub token.")
    if group == "pr" and action == "review":
        if has_flag(args, "--approve", "-a"):
            raise Decision("deny", f"[{TAG}] Approving pull requests is the user's call; agents must not approve.")
        raise Decision("ask", f"[{TAG}] `gh pr review` posts a review under your account; approve only if intended.")
    if action in GH_READ_ACTIONS:
        return
    if action in GH_LOCAL_ONLY.get(group, set()):
        return
    if action in GH_ASK.get(group, set()):
        raise Decision(
            "ask", f"[{TAG}] `gh {group} {action}` acts on GitHub under your account; approve only if intended."
        )
    if group == "pr" or group == "repo" or group in GH_DENY_GROUPS:
        raise Decision(
            "deny",
            f"[{TAG}] `gh {group} {action}` is reserved for the user (merges, closes, repo, secret and release changes).",
        )
    raise Decision("ask", f"[{TAG}] `gh {group} {action}` is not on the read-only list; approve only if intended.")


def resolve_directory(target: str, current: str | None) -> str | None:
    """
    Resolve a ``cd`` or ``-C`` target against the current directory; ``None`` when it depends on shell expansion.
    """
    if current is None or "$" in target or "`" in target:
        return None
    expanded = os.path.expanduser(target)
    joined = os.path.join(current, expanded)
    return os.path.normpath(joined)


def place_of(directory: str | None) -> str:
    """
    Classify a directory as ``protected``, ``scratch``, ``other`` or ``unknown``.
    """
    settings = guard_config.section("git")
    scratch_roots = tuple(settings["scratch_roots"])
    protected_roots = settings["protected_roots"]
    if directory is None:
        return "unknown"
    if directory.startswith(scratch_roots):
        return "scratch"
    if not protected_roots:
        return "protected"
    for root in protected_roots:
        expanded = os.path.expanduser(root)
        if directory == expanded or directory.startswith(expanded + os.sep):
            return "protected"
    return "other"


def creates_commits(subcommand: str, args: list[str], positional: list[str]) -> bool:
    """
    Tell whether a git subcommand creates or rewrites commits or refs.
    """
    if subcommand in GIT_COMMIT_COMMANDS:
        return not has_flag(args, *GIT_ABORT_FLAGS)
    if subcommand == "pull":
        return not has_flag(args, "--ff-only")
    if subcommand == "tag":
        return len(positional) > 1 and not has_flag(args, "-l", "--list", "-v", "--verify")
    if subcommand == "notes":
        if len(positional) > 1:
            action = positional[1]
        else:
            action = "list"
        return action not in {"list", "show"}
    if subcommand == "branch":
        return has_flag(args, "-f", "--force", "-D", "-m", "-M", "-C")
    return False


def check_git(args: list[str], directory: str | None) -> None:
    """
    Validate one ``git`` call against the ``git.push`` and ``git.commits`` settings (``deny``,
    ``ask`` or ``allow``). Commit-creating commands always run in the scratch folders.
    """
    settings = guard_config.section("git")
    push_setting = settings["push"]
    commits_setting = settings["commits"]
    git_dir = flag_value(args, "-C", "--work-tree", "--git-dir")
    if git_dir is not None:
        directory = resolve_directory(git_dir, directory)
    positional = words(args, GIT_GLOBAL_VALUE_FLAGS)
    if not positional:
        return
    subcommand = positional[0]
    if subcommand == "push":
        if push_setting == "allow":
            return
        raise Decision(
            push_setting,
            f"[{TAG}] git push publishes commits; even a push from a scratch worktree reaches the real remote.",
        )
    if not creates_commits(subcommand, args, positional):
        return
    if commits_setting == "allow":
        return
    place = place_of(directory)
    if place == "scratch" or place == "other":
        return
    if place == "unknown":
        raise Decision(
            "ask", f"[{TAG}] `git {subcommand}` creates or rewrites commits and the guard cannot tell where it runs."
        )
    if commits_setting == "ask":
        raise Decision("ask", f"[{TAG}] `git {subcommand}` creates or rewrites commits; approve only if intended.")
    raise Decision(
        "deny",
        f"[{TAG}] `git {subcommand}` creates or rewrites commits; the user makes every commit. "
        "Give them the command, or test it in a throwaway worktree under /tmp.",
    )


def check(payload: dict) -> None:
    command = shell_command_of(payload)
    if not command:
        return
    if not re.search(r"\bgh\b|\bgit\b", command):
        return
    check_indirect(command, "gh", TAG)
    check_indirect(command, "git", TAG)
    directory: str | None = payload.get("cwd") or os.getcwd()
    segments = split_segments(command)
    for segment in segments:
        assignments, argv = strip_prefix(segment)
        if "GH_TOKEN" in assignments or "GITHUB_TOKEN" in assignments:
            raise Decision("deny", f"[{TAG}] Passing a raw GitHub token is not allowed; gh uses your stored login.")
        check_launcher(argv, "gh", TAG)
        check_launcher(argv, "git", TAG)
        if not argv:
            continue
        program = os.path.basename(argv[0])
        if program == "cd":
            if len(argv) > 1:
                target = argv[1]
            else:
                target = "~"
            directory = resolve_directory(target, directory)
        elif program == "pushd" and len(argv) > 1:
            directory = resolve_directory(argv[1], directory)
        elif program == "gh":
            check_gh(argv[1:])
        elif program == "git":
            check_git(argv[1:], directory)
