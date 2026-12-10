"""brand/apply.py: a fork's rebrand must reach every surface file and nothing else.

    python3 -m pytest -q brand
"""
import importlib.util
import json
import subprocess
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("brand_apply", HERE / "apply.py")
apply = importlib.util.module_from_spec(spec)
spec.loader.exec_module(apply)

# The fixture's own brand, not brand.json: a fork's rebrand must not break this test.
OLD = {"schemaVersion": 1, "osName": "TunaOS", "productName": "TunaOS Media Writer",
       "appId": "org.tunaos.MediaWriter", "urlScheme": "tunaos-media-writer", "assetPrefix": "TunaOS-Media-Writer",
       "homepage": "https://tunaos.org", "catalogSite": "iso.tunaos.org", "repository": "tuna-os/media-writer",
       "policyKey": "TunaOS\\MediaWriter"}
NEW = {"schemaVersion": 1, "osName": "AcmeOS", "productName": "Acme Disk Maker",
       "appId": "com.example.DiskMaker", "urlScheme": "acme-disk-maker", "assetPrefix": "Acme-Disk-Maker",
       "homepage": "https://acme.example", "catalogSite": "images.acme.example",
       "repository": "acme-corp/disk-maker", "policyKey": "Acme\\DiskMaker"}


@pytest.fixture
def repo(tmp_path, monkeypatch):
    def write(rel, text):
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    write("linux/strings.py", 'APP = "TunaOS Media Writer"\nOS = "TunaOS"\nTARGET = "TunaOSMediaWriter"\n'
                              '# Copyright TunaOS contributors\nSCHEME = "tunaos-media-writer"\n'
                              'UPPER = "TUNAOS-MEDIA-WRITER://BUILD"\nDOCS = "https://tunaos.org/docs"\n'
                              'SITE = "https://iso.tunaos.org"\nASSET = "TunaOS-Media-Writer-macOS.dmg"\n'
                              'MODULE = "github.com/tuna-os/media-writer/helper"\nID = "org.tunaos.MediaWriter"\n')
    write("linux/org.tunaos.MediaWriter.yml", "id: org.tunaos.MediaWriter\ncommand: tunaos-media-writer\n")
    write("linux/bin/tunaos-media-writer", "#!/bin/sh\n")
    write("windows/shell/Page.cs", 'const string Os = "TunaOS"; const string S = "tunaos-media-writer";\n')
    write("windows/app/other.go", "// TunaOS stays wootc's brand here\n")
    # JSON holds the policy key with an escaped backslash.
    write("windows/app/branding/tunaos/brand.json", '{"productName": "TunaOS Media Writer", "policyKey": "TunaOS\\\\MediaWriter"}\n')
    write("README.md", f"# {OLD['productName']}\n"
                       f"Formerly {OLD['productName']}. <!-- brand:keep -->\n"
                       f"Current: {OLD['productName']}\n")
    write("brand/brand.json", json.dumps(OLD))
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True)
    monkeypatch.setattr(apply, "ROOT", tmp_path)
    return tmp_path


def test_rebrand_rewrites_values_and_renames_files(repo):
    changed = apply.apply(OLD, NEW, apply.tracked())
    text = (repo / "linux/strings.py").read_text()
    assert 'APP = "Acme Disk Maker"' in text and 'OS = "AcmeOS"' in text
    assert 'SCHEME = "acme-disk-maker"' in text and '"ACME-DISK-MAKER://BUILD"' in text
    assert '"https://acme.example/docs"' in text and '"https://images.acme.example"' in text
    assert '"Acme-Disk-Maker-macOS.dmg"' in text and '"github.com/acme-corp/disk-maker/helper"' in text
    assert 'ID = "com.example.DiskMaker"' in text
    # Whole values only, and copyright notices are never rewritten.
    assert 'TARGET = "TunaOSMediaWriter"' in text and "# Copyright TunaOS contributors" in text
    assert (repo / "linux/com.example.DiskMaker.yml").read_text() == "id: com.example.DiskMaker\ncommand: acme-disk-maker\n"
    assert (repo / "linux/bin/acme-disk-maker").exists() and not (repo / "linux/bin/tunaos-media-writer").exists()
    # The WinUI shell takes its OS name from wootc's brands, not from here.
    assert (repo / "windows/shell/Page.cs").read_text() == 'const string Os = "TunaOS"; const string S = "acme-disk-maker";\n'
    assert (repo / "windows/app/other.go").read_text() == "// TunaOS stays wootc's brand here\n"
    assert json.loads((repo / "windows/app/branding/tunaos/brand.json").read_text()) == {
        "productName": "Acme Disk Maker", "policyKey": "Acme\\DiskMaker"}
    assert changed
    assert apply.apply(NEW, NEW, apply.tracked()) == []


def test_rebrand_preserves_marked_history(repo):
    apply.apply(OLD, NEW, apply.tracked())
    lines = (repo / "README.md").read_text().splitlines()
    assert OLD["productName"] in lines[1]
    assert NEW["productName"] not in lines[1]
    assert NEW["productName"] in lines[0]
    assert NEW["productName"] in lines[2]
    assert apply.apply(NEW, NEW, apply.tracked()) == []


def test_check_catches_an_unapplied_edit(repo):
    (repo / "brand/brand.json").write_text(json.dumps(NEW))
    problems = apply.check(NEW, apply.tracked())
    assert any("appears nowhere in the brand surface" in p for p in problems)
    apply.apply(OLD, NEW, apply.tracked())
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    assert apply.check(NEW, apply.tracked()) == []


def test_check_catches_a_hard_coded_value_outside_the_surface(repo):
    (repo / "windows/app/other.go").write_text('const product = "TunaOS Media Writer"\n')
    problems = apply.check(OLD, apply.tracked())
    assert any(p.startswith("windows/app/other.go:1: hard-coded productName") for p in problems)


@pytest.mark.parametrize("field,value", [
    ("appId", "MediaWriter"), ("urlScheme", "Has Space"), ("homepage", "http://insecure.example"),
    ("repository", "no-slash"), ("catalogSite", "localhost"), ("policyKey", "Has Space\\Key"),
])
def test_invalid_brand_values_are_refused(field, value):
    with pytest.raises(apply.BrandError):
        apply.load(json.dumps(dict(NEW, **{field: value})), "brand.json")


def test_shipped_brand_is_applied():
    shipped = apply.load((HERE / "brand.json").read_text(), "brand.json")
    assert apply.check(shipped, apply.tracked()) == []
