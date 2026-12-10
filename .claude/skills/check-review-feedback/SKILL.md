---
name: check-review-feedback
description: Check pull request feedback against the current Media Writer changes and report what you verified. Use when asked to assess a review comment or check a fix for a review finding.
---

# Check review feedback

1. Read the review comment and the current change. Identify the behavior at issue and the part of Media Writer it affects. Use the [review rubric](../../../docs/review-rubric.md) to classify the finding as a Block or a Note.
2. Read the `AGENTS.md` in that part of the project if it has one, otherwise the root `AGENTS.md`. Use its test commands. If it lists none, check that directory's `CONTRIBUTING.md` or `README.md` for test commands. Run the smallest check that can confirm the issue.
3. If you have permission to change the code, make the smallest fix for a Block and run the check again. For a Note, reply or open a follow-up issue instead. Keep each result with the review comment it addresses.
4. Report what you found, what you changed, and how you checked it. Record the command and result for each local check. For GitHub Actions, give the run ID. Mark claims without evidence as unproven and list checks as not run when you skipped them.
