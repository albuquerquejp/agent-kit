## Terraform / OpenTofu

- `validate`, `fmt -check`, `providers` and `state list` are yours to run. `init`, `plan`, `output`
  and `show` use the user's cloud login or can print secrets, so they ask.
- `apply`, `destroy`, `import` and state changes are the user's. Edit the code, and hand over the plan
  to review. Never pass `-auto-approve`.
