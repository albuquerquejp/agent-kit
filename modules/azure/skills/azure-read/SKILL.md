---
name: azure-read
description: How to inspect Azure with the az CLI read-only and without touching credentials - resource groups and resources, storage account and container layout, Data Factory and Databricks workspace resources, role assignments, diagnostic settings, activity log, costs. Use whenever a task needs to know what exists in Azure, how it is configured or who has access, even if the user does not say "Azure" (for example "which storage account backs that external location", "do I have access to that container", "what does the workspace cost").
---

# Azure access for agents

The user is logged in with `az login`. Expect `AuthorizationFailed` when access is narrow; that is by
design. You never log in, switch tenant or change the subscription yourself.

Start by checking where you are:

```bash
az account show -o json          # tenant, subscription, user
az account list -o table
```

## What you may run yourself (management-plane reads)

`list`, `show`, `exists` and `get-*`/`list-*` commands:

```bash
az group list -o table
az resource list --resource-group <rg> -o table
az resource show --ids <resource-id>
az storage account list -o table
az storage account show --name <account> --resource-group <rg>
az storage container list --account-name <account> --auth-mode login -o table
az storage fs list --account-name <account> --auth-mode login -o table
az storage fs file list --file-system <container> --path <dir> --account-name <account> --auth-mode login
az databricks workspace list -o table            # needs the databricks extension
az datafactory list --resource-group <rg>
az role assignment list --assignee <object-id> --all -o table
az monitor diagnostic-settings list --resource <resource-id>
az monitor activity-log list --resource-group <rg> --offset 1d
az keyvault secret list --vault-name <vault>     # names only
az graph query -q "Resources | where type =~ 'microsoft.storage/storageaccounts' | project name, resourceGroup"
```

- Storage data-plane commands (`blob`, `container`, `fs`, `file`, `queue`, `table`) need
  `--auth-mode login`. Without it the CLI fetches the account key; the guard denies that.
- Listing shows file and folder names and sizes. Names can be sensitive too: use them to reason, and
  do not copy long listings into tickets or pull requests.
- Call `az` directly, not through `bash -c`, `eval`, `$(...)`, `xargs` or `sudo`.
- Unsure of a command: `az <group> --help`. Installing an extension is a change.

<!-- if data_access=never|ask -->
## What asks the user first (data)

`az storage blob|file|fs file download`, `download-batch`, `storage blob query`, `azcopy`,
`az monitor log-analytics query`, `az monitor app-insights query`, `az kusto query`, Cosmos and Synapse
queries, `az sql db export`, app settings and App Configuration values, container and web app logs.
Logs count as data: applications log row values.

If you need what one of these would show, write the command or a script for the user to run in
their own terminal, and say what answer you need back.
<!-- else -->
## Reading data

Downloads, log queries and app settings are allowed in this project. Keep them small, write downloads
to a scratch folder outside the repository, and never copy values into commits or tickets.
<!-- end -->

## Creating, changing, starting

Everything else: `create`, `update`, `set`, `delete`, `start`, `stop`, `restart`, `assign`, `deploy`,
`deployment ... create|what-if|validate`, `role assignment create`, `az rest` with anything but a GET
on the management API, `az login`, `az account set`, `az extension add`, `az config set`.

<!-- if changes=ask -->
The guard asks the user before each of these. Ask in plain words first, every time, even when the
permission is probably missing: a call that happens to succeed must not be a surprise. Say exactly
what would be created or changed, in which subscription and resource group, and whether it costs money.
<!-- else -->
You do not run these. Give the user the exact command, what it creates or changes, and its cost.
<!-- end -->

## Never

Reading or creating credentials: `az account get-access-token`, `keyvault secret show|download`,
`storage account keys list`, `show-connection-string`, `generate-sas`, any `list-keys`, `ad sp
create-for-rbac`, `ad app credential`, `aks get-credentials`, `acr login`, and the flags
`--account-key`, `--sas-token`, `--connection-string`. Also anything under `~/.azure`.
The guard denies these.

## Cost

Management reads are free. `az costmanagement` and `az consumption` reads are free but slow. Starting
or scaling any resource costs money: say the SKU and an estimate.

## Missing access

On `AuthorizationFailed` or `403`: stop and report the action (for example
`Microsoft.Storage/storageAccounts/read`), the scope, and the signed-in account from `az account show`.
Do not try another subscription, tenant or identity.

## Reporting

End with the subscription used, the commands run, and anything waiting on the user.
