"""pr-changes.py: the path-filter dialect and the lane match it reports.

    python3 -m pytest -q .github/scripts

No network and no repository needed: the filters and the changed paths are
passed in directly.
"""
import importlib.util
import json
import os
from pathlib import Path

import pytest
import yaml

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("pr_changes", HERE / "pr-changes.py")
pc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pc)

FILTERS = """
lane-a:
  - 'windows/app/**'
  - '.github/workflows/lane-a.yml'
lane-b:
  - '**/*.md'
  - 'helper/**'
lane-c:
  - 'macos/scripts/mac-move-*'
  - 'macos/macos-app/Bootsahi/**/Move*'
"""


def detect(changed):
    os.environ['FILTERS'] = FILTERS
    import io
    import sys
    old_in, old_out = sys.stdin, sys.stdout
    sys.stdin, sys.stdout = io.StringIO('\n'.join(changed)), io.StringIO()
    try:
        pc.main()
        return sys.stdout.getvalue()
    finally:
        sys.stdin, sys.stdout = old_in, old_out


@pytest.mark.parametrize('pattern,path', [
    # `**` crosses segments, `*` does not.
    ('windows/app/**', 'windows/app/native/serve.go'),
    ('windows/app/**', 'windows/app/a/b/c/deep.go'),
    ('**/*.md', 'README.md'),                      # a leading **/ matches zero directories
    ('**/*.md', 'windows/CONTRIBUTING.md'),
    ('helper/**', 'helper/internal/buildreq/signers.go'),
    ('macos/scripts/mac-move-*', 'macos/scripts/mac-move-2.sh'),
    ('macos/macos-app/Bootsahi/**/Move*', 'macos/macos-app/Bootsahi/Move.swift'),
    ('macos/macos-app/Bootsahi/**/Move*', 'macos/macos-app/Bootsahi/x/Move.swift'),
    # `*` matches any characters inside one segment, dots included.
    ('macos/scripts/mac-move-*', 'macos/scripts/mac-move-2.sh.bak'),
])
def test_pattern_matches(pattern, path):
    assert pc.compile_pattern(pattern).fullmatch(path)


@pytest.mark.parametrize('pattern,path', [
    ('windows/app/**', 'windows/app.go'),          # the segment boundary is not under the prefix
    ('windows/app/**', 'windows/tests/app/x.go'),
    ('**/*.md', 'docs/notes.adoc'),
    ('**/*.md', 'windows/app/main.go'),
    ('macos/macos-app/Bootsahi/**/Move*', 'macos/macos-app/Bootsahi/NotMove.swift'),
    ('helper/**', 'helperx/y.go'),
])
def test_pattern_rejects(pattern, path):
    assert not pc.compile_pattern(pattern).fullmatch(path)


def test_reports_matched_lanes_and_detected():
    out = detect(['windows/app/serve.go', 'docs/README.md', 'catalog/catalog.json'])
    lines = dict(line.split('=', 1) for line in out.splitlines())
    assert lines['detected'] == 'true'
    assert json.loads(lines['changes']) == ['lane-a', 'lane-b']


def test_no_match_still_reports_detected():
    lines = dict(line.split('=', 1) for line in detect(['nothing/here.txt']).splitlines())
    assert lines['detected'] == 'true'
    assert json.loads(lines['changes']) == []


def test_pr_yml_filters_use_the_supported_dialect():
    """Every filter in pr.yml must compile and keep GitHub on.paths semantics."""
    pr = yaml.safe_load((HERE.parent / 'workflows/pr.yml').read_text())
    filters = pr['jobs']['changes']['env']['FILTERS']
    assert isinstance(filters, str)
    parsed = yaml.safe_load(filters)
    assert parsed, 'pr.yml changes job must carry the lane filters'
    for name, patterns in parsed.items():
        assert patterns, f'{name} has no filter'
        for pattern in patterns:
            rx = pc.compile_pattern(pattern)
            rx.fullmatch('some/path')  # compiles and anchors
            assert rx.pattern.endswith(r'\Z'), f'{pattern} is not anchored'


def test_pr_yml_changes_job_is_inline():
    """The gate must not depend on another organization (media-writer#477 review)."""
    pr = yaml.safe_load((HERE.parent / 'workflows/pr.yml').read_text())
    changes = pr['jobs']['changes']
    assert 'uses' not in changes, 'the changes job must stay in this repository'
    assert set(changes['outputs']) == {'detected', 'changes'}
    # Rename detection would report a moved file under its new path only, so
    # the old path's lane filter would miss the move (media-writer#477 review).
    steps = '\n'.join(step.get('run', '') for step in changes['steps'])
    assert '--no-renames' in steps, 'the changes job must diff with --no-renames'


def test_merge_queue_runs_the_same_entry_workflow():
    """`required-checks` must report on both events under one name (#477 review).

    The merge queue triggers pr.yml, and the called workflows carry no
    merge_group trigger of their own, so no bare sentinel name exists on a
    pull request and no bare name is the queue's.
    """
    pr = yaml.safe_load((HERE.parent / 'workflows/pr.yml').read_text())
    assert 'merge_group' in pr[True], 'pr.yml must trigger on merge_group'
    for name, workflow in pr['jobs'].items():
        if 'uses' not in workflow:
            continue
        called = yaml.safe_load((HERE.parent.parent / workflow['uses'][len('$/'):]).read_text())
        assert 'merge_group' not in called[True], (
            f'{name} still carries its own merge_group trigger; the merge queue '
            f'reaches it through pr.yml instead')