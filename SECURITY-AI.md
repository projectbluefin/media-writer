# AI security

This page summarizes the safeguards in [AGENTS.md](AGENTS.md). The
[AGENTS.md of tuna-os/tunaOS](https://github.com/tuna-os/tunaOS/blob/main/AGENTS.md)
holds the canonical agent rules for the tuna-os organization. Each directory
(`windows/`, `macos/`, `iso-builder/`, `bootc-migrate/`) has its own
`AGENTS.md` that wins for its tree. Those files and the
[organization security policy](https://github.com/tuna-os/.github/blob/main/SECURITY.md)
are the sources for these rules.

## Agent and release safeguards

- A publish needs the owner's explicit approval for each request. This covers
  `release.yml`, `windows-release.yml`, `windows-winget-publish.yml`, and
  `bootc-migrate-release.yml`.
- Use hosted GitHub runners first. Use other hardware only with evidence that a
  hosted runner cannot do the job.
- Never bypass a check, force-push, or push to another agent's branch. Merge
  through the merge queue.
- Do not touch secrets, environments, signature keys, or package visibility.
- Never post to another organization. Write the draft for the owner.

## Report an AI security concern

Do not put sensitive details in a public issue or send them to an automated bot.
Use the private channel in the
[organization security policy](https://github.com/tuna-os/.github/blob/main/SECURITY.md#reporting-a-vulnerability).
Its [automation note](https://github.com/tuna-os/.github/blob/main/SECURITY.md#automation-note)
says to use the same private channel for reports about agent behavior.
