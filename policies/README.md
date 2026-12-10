# Workflow permissions

Give each GitHub Actions workflow and job only the permissions it needs.
The check reports `permissions: write-all` at the workflow or job level.
If the check fails, list the permissions the workflow or job uses.

Run the check from the repository root with Conftest.

```sh
conftest test --policy policies .github/workflows/*.y*ml
```

CI does not run this policy. It is a local check only. For every pull request,
zizmor is the automated gate for workflow security in
[`.github/workflows/actions-security.yml`](../.github/workflows/actions-security.yml).
