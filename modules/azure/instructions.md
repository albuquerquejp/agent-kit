## Azure

- Use the `azure-read` skill. `az` reads on the management plane are fine; everything else follows
  the rules on changes.
- Storage commands need `--auth-mode login`. Keys, SAS, connection strings and access tokens are
  denied.
<!-- if data_access=never|ask -->
- Blob and file downloads, log queries and app settings are data.
<!-- end -->
