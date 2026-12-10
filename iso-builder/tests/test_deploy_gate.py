"""The deploy job is opt-in (#109): it must never run without an explicit flag.

This repository holds no CLOUDFLARE_API_TOKEN, and the checked-in wrangler
configs still name the legacy domains (projectbluefin.io root,
relay.tunaos.org). An unconditional deploy failed every push to main, and once
credentials exist it could publish to domains this project does not own. The
job therefore runs only when the repository variable ISO_BUILDER_DEPLOY_ENABLED
is 'true', on a push to main, and never on workflow_dispatch.
"""
from pathlib import Path
import pytest
import yaml

WORKFLOW = yaml.safe_load((Path(__file__).parents[2] / '.github/workflows/iso-builder-ci.yml').read_text())
JOB = WORKFLOW['jobs']['deploy']


GATE = (
    "github.ref == 'refs/heads/main'",
    "github.event_name == 'push'",
    "vars.ISO_BUILDER_DEPLOY_ENABLED == 'true'",
)


def gate_terms(condition):
    """Split a condition that must be a plain `a && b && c` chain."""
    expr = str(condition).strip()
    if expr.startswith('${{') and expr.endswith('}}'):
        expr = expr[3:-2].strip()
    return [term.strip() for term in expr.split('&&')], expr


def assert_gate(condition):
    """Fail unless the condition is exactly the three GATE terms joined by &&."""
    terms, expr = gate_terms(condition)
    assert '||' not in expr
    assert terms == list(GATE)


def test_deploy_condition_is_exactly_the_three_required_terms():
    assert_gate(JOB['if'])


@pytest.mark.parametrize('loose', [
    # The same words joined with || would run the deploy without the opt-in.
    ' || '.join(GATE),
    # A trailing || clause reopens the deploy to manual dispatch.
    ' && '.join(GATE) + " || github.event_name == 'workflow_dispatch'",
])
def test_gate_check_rejects_a_looser_condition(loose):
    with pytest.raises(AssertionError):
        assert_gate(loose)


def test_deploy_waits_for_e2e_and_wasm():
    assert JOB['needs'] == ['e2e', 'wasm']


def test_deploy_steps_still_verify_production():
    names = [step.get('name', '') for step in JOB['steps']]
    assert any(name.startswith('deploy app') for name in names)
    assert any(name.startswith('verify production') for name in names)