from __future__ import annotations

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from guard_testing import assert_cases, shell_outcome, use_config  # noqa: E402

GUARDS = ["files_guard", "azure_guard"]

STRICT_CASES = [
    # Reads pass.
    ("az account show", "pass"),
    ("az account list -o table", "pass"),
    ("az group list -o table", "pass"),
    ("az resource list --resource-group rg-dev", "pass"),
    ("az storage account list", "pass"),
    ("az storage blob list --account-name acc --container-name c --auth-mode login", "pass"),
    ("az storage container list --account-name a --auth-mode login -o table", "pass"),
    ("az storage fs file list --file-system c --path d --account-name a --auth-mode login", "pass"),
    ("az databricks workspace list -o table", "pass"),
    ("az datafactory list --resource-group rg", "pass"),
    ("az monitor diagnostic-settings list --resource /subscriptions/x", "pass"),
    ("az monitor activity-log list --resource-group rg --offset 1d", "pass"),
    ("az keyvault secret list --vault-name kv", "pass"),
    ("az role assignment list --assignee me", "pass"),
    ("az graph query -q 'Resources | take 5'", "pass"),
    ("az rest --method get --url https://management.azure.com/subscriptions?api-version=2022-12-01", "pass"),
    ("az --version", "pass"),
    ("az bicep build --file main.bicep", "pass"),
    # Credentials are denied.
    ("az account get-access-token", "deny"),
    ("az keyvault secret show --vault-name kv --name s", "deny"),
    ("az storage account keys list --account-name acc", "deny"),
    ("az storage account show-connection-string --name acc", "deny"),
    ("az storage blob generate-sas --account-name acc -c c -n b", "deny"),
    ("az storage blob list --account-name acc -c c", "deny"),
    ("az storage blob list --account-name acc -c c --account-key abc", "deny"),
    ("az ad sp create-for-rbac --name x", "deny"),
    ("az aks get-credentials -g rg -n aks", "deny"),
    ("az login --password x -u y", "deny"),
    ("bash -c 'az group list'", "deny"),
    # Data reads and changes ask.
    ("az storage blob download --account-name acc -c c -n b -f out --auth-mode login", "ask"),
    ("az monitor log-analytics query -w id --analytics-query 'T | take 5'", "ask"),
    ("az group create --name rg --location westeurope", "ask"),
    ("az storage account create -n acc -g rg", "ask"),
    ("az resource delete --ids /subscriptions/x", "ask"),
    ("az login", "ask"),
    ("az account set --subscription other", "ask"),
    ("az extension add --name databricks", "ask"),
    ("az rest --method post --url https://management.azure.com/x/listKeys?api-version=1", "ask"),
    ("az deployment group create -g rg --template-file main.bicep", "ask"),
    ("azcopy copy https://acc.blob.core.windows.net/c/x .", "ask"),
]


class CommandTests(unittest.TestCase):
    def test_strict_policy(self) -> None:
        use_config(GUARDS)
        assert_cases(self, STRICT_CASES)

    def test_data_allowed_policy(self) -> None:
        use_config(GUARDS, policies={"data_access": "allowed"})
        download = "az storage blob download --account-name acc -c c -n b -f out --auth-mode login"
        self.assertEqual(shell_outcome(download), "pass")
        self.assertEqual(shell_outcome("az group create --name rg --location westeurope"), "ask")
        self.assertEqual(shell_outcome("az keyvault secret show --vault-name kv --name s"), "deny")

    def test_changes_denied_policy(self) -> None:
        use_config(GUARDS, policies={"changes": "deny"})
        self.assertEqual(shell_outcome("az group create --name rg --location westeurope"), "deny")
        self.assertEqual(shell_outcome("az group list"), "pass")


if __name__ == "__main__":
    unittest.main()
