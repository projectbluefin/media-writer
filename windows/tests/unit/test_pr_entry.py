#!/usr/bin/env python3
"""Guards for the pr.yml entry workflow (projectbluefin/media-writer#477).

The entry workflow calls every PR check as a reusable workflow. These tests
keep that fan-out from growing a path to another organization's workflows,
to a secret a lane never reads, or to a write scope the called workflow's
own jobs never ask for — so each lane reaches exactly the same pull-request
runs it reached when the workflow triggered on pull_request itself.
"""

from pathlib import Path
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT.parent / '.github/workflows'


def pr():
    return yaml.safe_load((WORKFLOWS / 'pr.yml').read_text())


def called_workflow(job):
    """The called workflow file for a pr.yml job, from its `$/` ref."""
    ref = job['uses']
    assert ref.startswith('$/.github/workflows/'), f'unexpected ref: {ref}'
    return ROOT.parent / ref[len('$/'):]


class PrEntry(unittest.TestCase):
    def test_every_call_is_to_a_workflow_in_this_repository(self):
        """No lane may depend on another organization's workflows (#477 review)."""
        source = (WORKFLOWS / 'pr.yml').read_text()
        self.assertNotIn('tuna-os', source)
        for name, job in pr()['jobs'].items():
            if 'uses' in job:
                with self.subTest(job=name):
                    self.assertTrue(job['uses'].startswith('$/'),
                                    f'{name} calls outside this repository: {job["uses"]}')

    def test_changes_job_detects_paths_in_this_repository(self):
        changes = pr()['jobs']['changes']
        self.assertNotIn('uses', changes)
        self.assertEqual(set(changes['outputs']), {'detected', 'changes'})
        steps = '\n'.join(step.get('run', '') for step in changes['steps'])
        self.assertIn('.github/scripts/pr-changes.py', steps)

    def test_the_trigger_is_pull_request_not_pull_request_target(self):
        """pull_request_target would hand the fork's PR code this repo's secrets."""
        triggers = pr()[True]  # `on:` parses as the boolean True
        self.assertIn('pull_request', triggers)
        self.assertNotIn('pull_request_target', triggers)

    def test_forwarded_secrets_are_read_by_the_lane_they_go_to(self):
        """A lane forwards exactly the secrets its own jobs consume — no new path."""
        for name, job in pr()['jobs'].items():
            if 'secrets' not in job:
                continue
            called = called_workflow(job).read_text()
            for secret in job['secrets']:
                with self.subTest(job=name, secret=secret):
                    self.assertIn(f'secrets.{secret}', called)
                    self.assertEqual(job['secrets'][secret], f'${{{{ secrets.{secret} }}}}')

    def test_secret_and_write_lanes_stay_out_of_the_merge_queue(self):
        """Merge-queue runs have full secrets whoever wrote the PR.

        A lane that forwards signing secrets or is granted a write scope
        above the default must stay pull_request-only, or queued
        fork-origin code would receive secrets its pull_request run never
        saw (#477 review, merge_group security finding).
        """
        for name, job in pr()['jobs'].items():
            granted = {scope for scope, level in (job.get('permissions') or {}).items()
                       if level == 'write'}
            if 'secrets' not in job and not granted:
                continue
            with self.subTest(job=name):
                self.assertIn("github.event_name != 'merge_group'", job['if'],
                              f'{name} forwards secrets or write scopes but '
                              f'also runs in the merge queue')

    def test_write_scopes_are_ones_the_called_workflow_asks_for(self):
        """The caller's permissions are a ceiling: a grant unlocks nothing the
        called workflow's own jobs do not already request on a direct run."""
        self.assertEqual(pr()['permissions'], {'contents': 'read'})
        for name, job in pr()['jobs'].items():
            granted = {scope for scope, level in (job.get('permissions') or {}).items()
                       if level == 'write'}
            if not granted:
                continue
            called = yaml.safe_load(called_workflow(job).read_text())
            asked = {scope for called_job in called['jobs'].values()
                     for scope, level in (called_job.get('permissions') or {}).items()
                     if level == 'write'}
            with self.subTest(job=name):
                self.assertTrue(granted <= asked,
                                f'{name} grants write scopes {granted - asked} '
                                f'that no job of the called workflow asks for')


if __name__ == '__main__':
    unittest.main()