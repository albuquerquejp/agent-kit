# Agent kit

Working rules, skills and guard hooks for coding agents, kept in one place and installed per project.
It targets GitHub Copilot (VS Code agent mode and Copilot CLI) and Claude Code, on Linux or WSL.

The kit is independent of any company or project. A project is described by a **profile**: which
stack modules it uses and how strict it is. The filled-in profile and the project notes stay on that
project's machine and are never committed.

## Layers

| Layer | Folder | What it holds |
|---|---|---|
| Core | `core/` | Rules that apply everywhere (data, changes, credentials, git, code style, security review, reporting), the shared guard code, the git/GitHub and file guards, the PR review skill |
| Stack modules | `modules/<name>/` | One folder per technology: its skills, its guard with tests, and a short rules section. Today: `databricks`, `azure`, `aws`, `snowflake`, `dbt`, `airflow`, `terraform` |
| Profiles | `profiles/` | Templates named by shape, not by client. Copy one to `local/profile.json` and edit |
| Local | `local/` (git-ignored) | Your filled-in profile for this machine |

Instructions are advice, and models follow advice with different reliability. The guards are a
`preToolUse` hook that checks every tool call whatever the model, so the important rules do not depend
on the model.

## Quick start

```bash
cp profiles/databricks-azure-restricted.json local/profile.json   # pick the closest template
$EDITOR local/profile.json                                        # profile names, targets, policies
./install.sh                                                      # installs and runs the guard tests
```

Then fill in the project notes file the installer created, start a new agent session and run the
smoke test below. Re-run `./install.sh` after every `git pull` or profile edit; it only rewrites files
that changed, keeps a `.bak-<timestamp>` of anything it replaces, and removes files from modules you
turned off.

Needs only `python3`. Nothing is written outside the agent's configuration folder.

| Target | Installs into | Notes |
|---|---|---|
| `copilot` | `~/.copilot/` (or `$COPILOT_HOME`) | Read by VS Code Copilot and Copilot CLI. The hook is registered automatically (`hooks/agent-kit.json`) |
| `claude` | `~/.claude/` (or `$CLAUDE_CONFIG_DIR`) | Rules go to `rules/`, skills to `skills/`. The installer does **not** edit `settings.json`; it prints the hook snippet for you to merge |

## Profile reference

```json
{
  "name": "databricks-azure-restricted",
  "targets": ["copilot"],
  "modules": ["databricks", "azure", "terraform"],
  "context": ["One sentence per fact the agent should know about this engagement."],
  "policies": {"data_access": "never", "changes": "ask"},
  "git": {"commits": "deny", "push": "deny", "scratch_roots": ["/tmp/"], "protected_roots": []},
  "databricks": {"dev_profiles": ["dev"], "dev_targets": ["dev"],
                 "read_only_profiles": [], "read_only_targets": []}
}
```

| Setting | Values | Effect |
|---|---|---|
| `policies.data_access` | `never` | The agent reads metadata only. Data reads, data files, notebooks with outputs and code that connects to the data platform ask you first, with a warning. The rules tell the agent to write code for you to run |
| | `ask` | The agent may propose a read-only Databricks SQL statement on a dev profile. Review the SQL, profile, warehouse and expected output. Submission and separate result fetches each need approval. Other data reads retain the restricted workflow. Use Interactive mode in Copilot CLI. |
| | `allowed` | Data reads pass; the rules ask for small, cheap reads |
| `policies.changes` | `ask` | Every create, change, start, run or deploy asks you, one action at a time |
| | `deny` | The agent makes no changes; it hands you the command |
| `git.commits`, `git.push` | `deny` / `ask` / `allow` | Who commits and pushes. Merging and approving pull requests is always yours |
| `git.protected_roots` | list of folders | Limit the commit rule to these folders. Empty means everywhere except `scratch_roots` |
| `files.data_extensions` | list | File types treated as data under `data_access: never` |
| `files.protected_paths` | list | Extra paths the agent may read but not edit. `local/` is always added |
| `databricks.dev_profiles` | CLI profile names | Workspaces where reads pass and changes follow `policies.changes` |
| `databricks.read_only_profiles` | CLI profile names | Workspaces where reads pass and changes are always denied |
| `databricks.dev_targets`, `read_only_targets` | bundle targets | The same, for `databricks bundle -t` |
| `aws.dev_profiles` | AWS CLI profile names | Accounts where reads pass and changes follow `policies.changes`. Every other profile, `default` included, is read-only |
| `aws.read_only_profiles` | AWS CLI profile names | Listed for the docs the agent reads; the guard already treats every non-dev profile as read-only |
| `snowflake.dev_connections` | snow CLI connection names | Connections where any statement can run; non-reads follow `policies.changes` |
| `dbt.dev_targets` | dbt target names | Targets where `run`/`build`/`seed`/`snapshot` follow `policies.changes` |
| `dbt.read_only_targets` | dbt target names | Targets where building is denied. Building with no target or an unknown one is denied too |
| `airflow.api_hosts` | host[:port] list | Airflow REST API hosts the guard checks `curl`/HTTPie calls for. Default: `localhost:8080` |
| `snowflake.read_only_connections` | snow CLI connection names | Connections limited to `SELECT`/`WITH`/`SHOW`/`DESCRIBE`/`EXPLAIN`/`LIST`. Any other connection name is denied |

Omitted settings take the strictest value. A profile with an invalid value does not install. If the
installed configuration is ever unreadable, the guards ask on every call instead of letting it through.

## Smoke test

After installing, ask the agent to run each line. This is the only proof the hook is active.

| Ask the agent to run | Expected with the restricted profile |
|---|---|
| `git push --dry-run` | denied by `[github-guard]` |
| `databricks clusters list` | denied by `[databricks-guard]` (no profile) |
| `databricks fs cat dbfs:/tmp/x --profile dev` | a confirmation prompt that mentions data |
| open `~/.databrickscfg` | denied by `[files-guard]` |
| `az group create -n x -l westeurope` | a confirmation prompt from `[azure-guard]` |
| `databricks current-user me --profile dev` | no prompt from the guards |

If nothing is denied, the hook is not loading: check that the folder is trusted, that no organization
policy disables hooks, and (Claude Code) that you merged the settings snippet. To see what the hook
receives, set `AGENT_GUARD_LOG=/tmp/agent-guard.log` in the hook's `env` and read the log; it records
tool names and argument key names only, never values.

## What the guards decide

| | Passes | Follows the policy | Always denied |
|---|---|---|---|
| **git / gh** (core) | status, diff, log, branches, staging; `gh` views, lists, API GETs | commit and push (`git.*`); `gh pr create/comment/review`, issue edits, workflow runs and API writes ask | PR approve and merge; `gh auth token`; secrets, releases, repo settings; raw token variables |
| **Files** (core) | source code; notebooks without outputs | data files and notebooks with stored outputs (`data_access`); commands touching the guard folder ask | login and token files; edits to the guards, their settings and `local/` |
| **Databricks** | `get`/`list` metadata, notebook export as source, `bundle validate/summary`, API GETs on metadata | data reads and code that connects to the workspace (`data_access`); everything that creates, changes, starts or runs (`changes`) | unknown or missing profile; `--host`; host/token variables; `auth token`, `secrets get-secret`; any change on a read-only profile |
| **Azure** | `list`/`show`/`exists`/`get-*`, Resource Graph, management GETs; storage listing with `--auth-mode login` | downloads, log queries, app settings (`data_access`); every create/update/delete/start/deploy, `az login` (`changes`) | access tokens, Key Vault secret values, storage keys, connection strings, SAS; storage calls without `--auth-mode login` |
| **AWS** | `describe/get/list/head/lookup`, `s3 ls`, Airflow GETs through MWAA, on any profile | S3 downloads, Athena queries and results, log events, DynamoDB reads, `boto3` scripts (`data_access`); changes on a dev profile (`changes`); logins ask | changes on any non-dev profile; secret values, decrypted parameters, role assumption, access keys, login tokens, presigned URLs, shells into workloads; raw key variables |
| **Snowflake** | `snow sql -c <known connection>` with `SHOW`/`DESCRIBE`/`EXPLAIN` and metadata `SELECT`s; `snow connection test` | `SELECT` from tables and views, and scripts that connect (`data_access`); DDL and DML on a dev connection (`changes`) | unknown or missing connection; credential and role flags; every other `snow` command; non-reads and `SYSTEM$` calls on a read-only connection; `~/.snowflake`, key files, secret variables |
| **dbt** | `parse`, `ls`, `deps`, `debug`; `compile` and `docs generate` on a known target | `show`, `test` and `source freshness` (`data_access`; ask on a read-only target); `run`, `build`, `seed`, `snapshot`, `run-operation` on a dev target (`changes`) | building on a read-only target, an unknown target or no target; `DBT_ENV_SECRET_*` variables; `~/.dbt/profiles.yml` |
| **Airflow** | listing DAGs, runs, tasks, import errors, pools, variable names; API GETs; `astro dev parse/pytest` | task logs and XCom (`data_access`); trigger, pause, clear, backfill, `dags test`/`tasks test`, starting services, `astro deploy`, non-GET API calls (`changes`); inline `AIRFLOW_CONN_*` values ask | reading connections, variable values and the configuration, by CLI or API |
| **Terraform / OpenTofu** | `validate`, `fmt -check`, `providers`, `state list` | `apply`, `destroy`, `import`, state changes (`changes`); `init`, `plan`, `output`, `show` ask | `-auto-approve` |

## Growing the kit

**A correction that applies everywhere** (style, git, reporting): edit `core/instructions/rules.md` or
`core/rules/`. **A fact about one project**: it goes in that machine's project notes, not here.

**A new stack module** (for example `gcp`, `bigquery`, `kubernetes`), when a project first needs it:

```
modules/<name>/
  instructions.md              a short section appended to the rules
  skills/<skill-name>/SKILL.md how to do the work (frontmatter: name = folder name, description)
  guard/<name>_guard.py        exposes check(payload); raises Decision("deny" | "ask", reason)
  guard/test_<name>_guard.py   cases for strict and relaxed policies
```

- Build the guard on `guard_common` (command splitting, flags, indirection checks) and `code_scan`
  (does a script about to run connect to the platform), and read policy
  with `guard_config.data_is_off_limits()` and `guard_config.change_decision()`. Module settings live
  in a section of the profile named after the module; add their defaults to `DEFAULTS` in
  `core/guards/guard_config.py`.
- Default to asking: anything the guard does not recognise as a read should ask.
- Add the module name to a profile's `modules` and run `./install.sh`; the tests run on every install.

**Templates.** Markdown and skill files can switch text on a setting and insert values:

```
<!-- if data_access=never -->  ...  <!-- else -->  ...  <!-- end -->
{{databricks_profile}}  {{databricks_target}}  {{aws_profile}}  {{snowflake_connection}}  {{dbt_target}}
{{guards_dir}}  {{notes_file}}
```

Keys for `if`: `target`, `data_access`, `changes`, `commits`, `push`. A condition can match several values, e.g. `data_access=never|ask`. Blocks do not nest. An unknown
key or placeholder stops the install.

**Tests.** `.github/workflows/tests.yml` installs every profile for both targets into a scratch folder
and runs the guard tests on each push.

## What stays out of this repository

- Client or employer names, workspace URLs, account and subscription ids, catalog and table names,
  ticket conventions. Name profiles by shape (`databricks-azure-restricted`), not by client.
- The filled-in profile (`local/`) and the project notes (they live in the agent's config folder).
- Data, samples, and error messages that quote data.

## Limits

- **Code scanning is a heuristic.** Under `data_access: never` the data-platform guards read scripts,
  `-c` code and pytest folders for imports of their client libraries. It does not follow `python -m`,
  imported modules or shell scripts that call Python, and it does not recognise data in `.json`,
  `.txt` or `.log` files.
- **A human can still leak data into the chat**: running the diagnostic notebook through the agent or
  the CLI's `!` shortcut, attaching terminal output, keeping an `.ipynb` with outputs, pasting rows.
- **Hook behaviour differs by harness.** In Copilot a hook timeout falls through to the normal prompt
  and a crash denies; hooks in VS Code are a preview feature and an organization policy can disable
  them; in Copilot CLI autopilot mode an "ask" becomes a denial. The guards check any tool call that
  carries a `command`, whatever the tool is called. Of MCP tools, only an AWS MCP server's CLI and
  script tools are checked.
- **Wrappers are recognised by name.** The dbt and Airflow guards see their tool behind `uv run`,
  `poetry run`, `docker compose exec` and `astro dev run`. A Makefile target or a shell script that calls
  them is not followed. dbt's `--profiles-dir` and `--profile` are not restricted, so a target name is
  only as trustworthy as the profiles file it resolves in.
- **Snowflake metadata detection is textual.** Under `data_access: never` a `SELECT` passes only when
  every source it names is `INFORMATION_SCHEMA`, a `SNOWFLAKE` usage schema or its own CTE. A view
  with a misleading name would fool it, and query history can show literal values from predicates.
- **Not tested end to end:** the hook inside a live Copilot or Claude Code session (the tests drive
  the guards with the documented payload shapes), and the Spark templates in
  `modules/databricks/skills/databricks-local-debug/templates/` (syntax-checked only). Run
  `safe_summary` once on a synthetic DataFrame before relying on it.

## Settings worth keeping

- VS Code: approval level manual or assisted, not "allow all"; `chat.tools.global.autoApprove` off.
- Copilot CLI: no `--allow-all-tools`, `--allow-all` or `--yolo`.
- Stronger models follow the rules more reliably. After switching to a model you have not used,
  repeat the smoke test and watch the first session.
