from __future__ import annotations

import os
import re

from guard_common import flag_value

# Programs that run code the guards can read before it runs.
CODE_RUNNERS = {
    "python",
    "python3",
    "uv",
    "poetry",
    "pipenv",
    "hatch",
    "pytest",
    "ipython",
    "jupyter",
    "papermill",
    "spark-submit",
    "tox",
    "nox",
}
SKIPPED_DIRECTORIES = {".git", ".venv", "venv", "node_modules", "__pycache__", ".tox", ".mypy_cache", "site-packages"}
MAX_SCANNED_FILES = 300
MAX_FILE_BYTES = 2_000_000


def read_text(path: str) -> str:
    """
    Read a file as text for scanning; unreadable or oversized files count as empty.
    """
    try:
        if os.path.getsize(path) > MAX_FILE_BYTES:
            return ""
        with open(path, encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except OSError:
        return ""


def python_files_under(directory: str) -> list[str]:
    """
    List up to ``MAX_SCANNED_FILES`` Python files under a directory, skipping environments and caches.
    """
    found: list[str] = []
    for root, directories, files in os.walk(directory):
        directories[:] = [name for name in directories if name not in SKIPPED_DIRECTORIES]
        for name in files:
            if name.endswith(".py"):
                found.append(os.path.join(root, name))
                if len(found) >= MAX_SCANNED_FILES:
                    return found
    return found


def code_targets(program: str, argv: list[str], cwd: str) -> list[str]:
    """
    Return the files a code runner will most likely execute: its ``.py``/``.ipynb`` arguments, and for
    pytest the Python files under the given directories (the current one when none is given).
    """
    files: list[str] = []
    directories: list[str] = []
    for token in argv[1:]:
        if token.startswith("-"):
            continue
        file_part = token.split("::", 1)[0]
        expanded = os.path.expanduser(file_part)
        path = os.path.join(cwd, expanded)
        if os.path.isfile(path) and path.endswith((".py", ".ipynb")):
            files.append(path)
        elif os.path.isdir(path):
            directories.append(path)
    if program == "pytest" or "pytest" in argv:
        if not files and not directories:
            directories.append(cwd)
        for directory in directories:
            nested = python_files_under(directory)
            files.extend(nested)
    return files


def connecting_code(argv: list[str], cwd: str, pattern: re.Pattern) -> str | None:
    """
    Find code that a command is about to run and that matches ``pattern`` (text that shows it connects
    to a data platform).

    This is a best-effort text scan of direct scripts, ``-c`` code and pytest targets, not a boundary:
    ``python -m package`` and imported modules are not followed.

    :param argv: One simple command.
    :param cwd: Directory the command runs in.
    :param pattern: Compiled pattern for imports or URLs of the platform.
    :returns: What matched, ready for a message (``inline code`` or the file path), or ``None``.
    """
    program = os.path.basename(argv[0])
    if program not in CODE_RUNNERS:
        return None
    if "--clear-output" in argv:
        return None
    inline_code = flag_value(argv[1:], "-c")
    if inline_code is not None and pattern.search(inline_code):
        return "inline code"
    for path in code_targets(program, argv, cwd):
        text = read_text(path)
        if pattern.search(text):
            shown = os.path.relpath(path, cwd)
            return f"`{shown}`"
    return None
