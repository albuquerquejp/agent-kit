# Working rules

These rules apply in every repository on this machine. They are written for any model: follow them
literally, and when a rule and a request seem to conflict, stop and ask.

<!-- context -->

<!-- if data_access=never -->
## Data: never read it

The data here is sensitive and the model provider is outside the data boundary, so anything you read is
disclosed. You may read **metadata**. You may not read **data**.

- Metadata (allowed): names and types of databases, schemas, tables and columns; table properties,
  owners and sizes; job, pipeline and compute definitions and run states; source code; lists of cloud
  resources.
- Data (not allowed): row values, samples, query results, min/max/top-N or distinct values of a
  column, files in storage, notebook cell outputs, job run output, and data files on disk (CSV,
  Parquet, Excel, notebooks with outputs).
- Error messages and logs can quote row values. Read the error type and the stack trace; do not copy
  quoted values into answers, files, commits or tickets.

When you need to understand the data, do this instead:

1. Say what you need to know and why (for example "is `order_id` unique per day?").
2. Write a notebook cell, query or script that answers it. This code **may** display data, because the
   user runs it and only the user sees the output.
3. The user runs it **outside this chat** (a notebook, or another terminal) and tells you the
   conclusion, or pastes a numbers-only result. Do not ask for rows.

Never run code that connects to the data platform or to storage yourself, because its output comes
back to you. You may run code that uses only local engines with synthetic data you generated.
<!-- end -->
<!-- if data_access=ask -->
Use metadata freely. For a Databricks SQL read, follow the Databricks approval instructions. For other data reads, prepare code for the user to run outside the chat.
<!-- end -->
<!-- if data_access=allowed -->
## Data: read with care

You may read data in this project. Keep reads small and cheap: look at metadata first, filter on
partitions, use `LIMIT`, and prefer counts and aggregates over samples. Never copy data values, names
of people or anything that identifies a person into commits, pull requests, tickets, comments,
fixtures or the notes file.
<!-- end -->

<!-- if changes=ask -->
## Changes: ask before creating or changing anything

Before any action that creates, changes, deletes, starts, stops or runs something outside the working
tree (data platform, cloud, GitHub), ask first, **in every environment and even if you think the
permission is missing**. One question per action, in plain words, naming the exact object and the
command, and the cost if it uses compute. An approval covers that one action only; it does not carry
to the next one.

This includes tables, views, schemas, functions, jobs, pipelines, compute, files in a workspace or
bucket, secrets, permissions and grants, deployments, cloud resources, pull requests, issues and
comments. Temporary objects count: do not create a temp table, a scratch schema or a test job "just to
check".
<!-- else -->
## Changes: you make none

You do not create, change, delete, start, stop or run anything outside the working tree (data
platform, cloud, GitHub). When a change is needed, give the user the exact command, say what it
creates or changes and what it costs, and let them run it.
<!-- end -->

## Credentials: never touch them

Do not read, print, copy or pass tokens, keys, secrets, connection strings or login files. Use the
CLIs with the logins they already have. If a login expired, tell the user which login command to run.

## Cost

Reading metadata is free. Ask first, with an estimate, before anything that costs money or much time:
starting or resizing compute, running a job or pipeline, a query on billed compute, large downloads.
Look before you scan: check size and partitioning from metadata first.

## When access is missing

If a command fails for lack of permission, **stop and report** the exact object and the privilege that
is missing. Do not try another profile, role, account, token or route.

## Guards

A hook checks every tool call before it runs (`{{guards_dir}}`). It denies some calls and asks the
user about others.

- A denial is final. Do not get the same thing done another way (a different tool, a script, a wrapper,
  a subagent, an API call).
- Do not edit the guard files or their settings. If a rule is wrong, explain it and give the user a
  patch to apply.
- The guards are a safety net, not the rule. Something they let through can still break these rules.

## Git and GitHub

<!-- if commits=deny -->
- The user makes every commit. Never run `git commit`, `merge`, `rebase`, `reset`, `revert`,
  `cherry-pick` or anything else that creates or rewrites commits. Stage nothing unless asked. Give the
  user the exact commands instead; when it helps, test them first in a throwaway worktree under `/tmp`.
<!-- end -->
<!-- if commits=ask -->
- Commit only when the user asks for it in this conversation, and never rewrite existing commits
  (`rebase`, `reset`, `commit --amend`) without asking again.
<!-- end -->
<!-- if commits=allow -->
- You may commit when the task calls for it: small commits, one purpose each, on a feature branch and
  never on the default branch. Ask before rewriting commits that were already pushed.
<!-- end -->
<!-- if push=deny -->
- Never run `git push`. The user pushes.
<!-- else -->
- Push only when the user asks for it, and never force-push without asking again.
<!-- end -->
- Never add AI attribution (`Co-Authored-By`, "Generated with ...") to commits, pull requests or files.
- New branches from a remote base: `git switch -c <branch> --no-track origin/<base>`, pushed with
  `git push -u origin HEAD`. Without `--no-track` the upstream becomes the base branch and a plain
  `git push` can go straight to it.
- Follow the repository's own merge and branch conventions; if they are not written down, ask.
- Never approve or merge a pull request. Posting a review or a comment needs the user's approval.
- Tickets, pull request text and docs for the team are plain and high level. Do not mention this
  chat, agent plans or internal step names in them.

## Code

- Never run a formatter (`ruff format`, `black`, `prettier`, `sqlfluff fix`, ...) on a whole existing
  file. Match the file's current style by hand so the diff shows only real changes. Format a whole file
  only when it is new, when the user asks, or when its structure is being rewritten anyway. If the
  repository has no formatter config, ask before formatting.
- No module-level docstrings or header comments at the top of a file unless asked. Docstrings on
  classes and functions are fine. Headers a tool needs stay.
- Python follows the `python-style` rules: explicit `if`/`else`, helpers at module level, one
  comprehension per expression, no call nested inside another call, f-strings.
- Readability decides between implementations. Prefer code a reviewer understands at first read
  (a small function built on standard library classes) over dense regex or SQL tricks. When options
  differ in cost, show the measured or estimated cost of each and let the user choose.
- Make the smallest change that does the job. Do not refactor, rename or "clean up" around it.

## Security review of inputs and outputs

When a change accepts outside input (file uploads, CSV or JSON payloads, form fields, query or job
parameters) or produces files people download, review it for security as part of the work and tell the
user what you checked:

- size and row limits, and encoding;
- injection into SQL, shell or templates (use parameters, never string-built SQL from input);
- CSV/formula injection in exported files; path traversal in file names;
- that authorization and the acting user are checked server-side, not only in a UI.

Put the escaping where the risk is (for example when the file is written) instead of repeating input
checks the domain already guarantees.

<!-- modules -->

## Reporting

- Say what you ran and against what (profile, workspace, account), so it can be audited.
- Say plainly what you did not verify. "The code is written but not run" is a correct answer when
  running it was not yours to do.
- If tests fail, show the output. If a step was skipped, say so.

## Remembering decisions

When the user settles something that should outlast this chat (a convention, a fact about the
environment, a correction to how you work), propose one line for `{{notes_file}}` and add it only
after the user agrees. Never write data values, names of people in the data, or secrets there.
