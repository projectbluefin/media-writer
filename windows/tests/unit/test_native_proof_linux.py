#!/usr/bin/env python3
"""Controls for the soak-lane Linux observer (tests/e2e/native-proof-linux.py)."""
import contextlib
import copy
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
observer_spec = importlib.util.spec_from_file_location(
    'native_proof_linux', ROOT / 'tests/e2e/native-proof-linux.py')
observer = importlib.util.module_from_spec(observer_spec)
observer_spec.loader.exec_module(observer)

native_spec = importlib.util.spec_from_file_location(
    'native_proof', ROOT / 'tests/e2e/native-proof.py')
native = importlib.util.module_from_spec(native_spec)
native_spec.loader.exec_module(native)

FOLDERS = ('Desktop', 'Documents', 'Downloads', 'Music', 'Pictures', 'Videos')
BOOT_ID = '12345678-1234-1234-1234-123456789abc'
KERNEL = '6.12.1'
SHA = 'a' * 40
SOURCE_IMAGE = 'registry.example/image:stable'


def record(folders=FOLDERS, bitlocker=False, failed=()):
    bindings = [{'source': f'/run/initramfs/wootc-host/Users/wootc/{folder}',
                 'target': f'/home/wootc/{folder}', 'user': 'wootc'} for folder in folders]
    return {
        'bootId': BOOT_ID,
        'kernel': KERNEL,
        'image': {'ref': 'localhost/derived:latest', 'sourceRef': SOURCE_IMAGE},
        'writtenAt': '2026-09-20T07:19:00Z',
        'failedUnits': list(failed),
        'bridge': {
            'boundFolders': len(bindings),
            'matchedUsers': 1 if bindings else 0,
            'bitlockerUnlocked': bitlocker,
            'bindings': bindings,
        },
    }


def converted(*folders):
    return lambda binding: Path(binding['target']).name in folders


class NativeProofLinuxTests(unittest.TestCase):
    def test_identical_boot_passes_and_emits_bridge_summary(self):
        first = record()
        now = record()
        result = observer.observe(
            '42', '2', SHA, now, first, BOOT_ID, KERNEL,
            captured_at='2026-09-20T07:20:00Z', converted=converted())
        self.assertEqual(result['runId'], 42)
        self.assertEqual(result['runAttempt'], 2)
        self.assertEqual(result['sourceSha'], SHA)
        self.assertEqual(result['observer'], 'linux-qga')
        self.assertEqual(result['uname'], 'Linux')
        self.assertEqual(result['bootId'], BOOT_ID)
        self.assertEqual(result['liveBootId'], BOOT_ID)
        self.assertEqual(result['kernel'], KERNEL)
        self.assertEqual(result['sourceImage'], SOURCE_IMAGE)
        self.assertEqual(result['bridge'], 'boundFolders=6;matchedUsers=1;bitlockerUnlocked=false')
        self.assertEqual(result['current'], now)

    def test_folder_converted_since_first_boot_passes_and_emits_first_boot_bridge(self):
        first = record()
        before = copy.deepcopy(first)
        now = record([folder for folder in FOLDERS if folder != 'Music'])
        result = observer.observe(
            '42', '2', SHA, now, first, BOOT_ID, KERNEL,
            captured_at='2026-09-20T07:20:00Z', converted=converted('Music'))
        self.assertEqual(result['bridge'], 'boundFolders=6;matchedUsers=1;bitlockerUnlocked=false')
        self.assertEqual(result['current']['bridge']['boundFolders'], 5)
        self.assertEqual(first, before)

    def test_all_folders_converted_since_first_boot_passes(self):
        first = record(('Music',))
        now = record(())
        result = observer.observe(
            '42', '2', SHA, now, first, BOOT_ID, KERNEL,
            captured_at='2026-09-20T07:20:00Z', converted=converted('Music'))
        self.assertEqual(result['bridge'], 'boundFolders=1;matchedUsers=1;bitlockerUnlocked=false')
        self.assertEqual(result['current']['bridge']['boundFolders'], 0)
        self.assertEqual(result['current']['bridge']['matchedUsers'], 0)

    def test_lost_binding_without_conversion_fails(self):
        now = record([folder for folder in FOLDERS if folder != 'Music'])
        with self.assertRaisesRegex(ValueError, 'Persisted first boot differs from current measurement: bridge'):
            observer.observe('42', '2', SHA, now, record(), BOOT_ID, KERNEL, converted=converted())

    def test_converted_folder_still_bound_fails(self):
        with self.assertRaisesRegex(ValueError, 'Persisted first boot differs from current measurement: bridge'):
            observer.observe('42', '2', SHA, record(), record(), BOOT_ID, KERNEL, converted=converted('Music'))

    def test_bridge_tampering_or_drift_fails(self):
        cases = [
            ('extra-binding', record(('Desktop', 'Music')), record(('Desktop', 'Music', 'Videos')), converted()),
            ('bitlocker-changed', record(bitlocker=False), record(bitlocker=True), converted()),
        ]
        bad_count = record()
        bad_count['bridge']['boundFolders'] = 99
        cases.append(('tampered-bound-folders', bad_count,
                      record([folder for folder in FOLDERS if folder != 'Music']), converted('Music')))
        bool_count = record(('Music',))
        bool_count['bridge']['boundFolders'] = True
        cases.append(('boolean-bound-folders', bool_count, record(()), converted('Music')))
        bad_users = record()
        bad_users['bridge']['matchedUsers'] = 2
        cases.append(('tampered-matched-users', bad_users,
                      record([folder for folder in FOLDERS if folder != 'Music']), converted('Music')))
        for name, first, now, marker in cases:
            with self.subTest(case=name):
                with self.assertRaisesRegex(ValueError, 'Persisted first boot differs from current measurement: bridge'):
                    observer.observe('42', '2', SHA, now, first, BOOT_ID, KERNEL, converted=marker)

    def test_other_identity_and_guest_checks_still_fail(self):
        with self.assertRaisesRegex(ValueError, 'Current guest is not Linux'):
            observer.observe('42', '2', SHA, record(), record(), BOOT_ID, KERNEL, uname='Windows', converted=converted())
        with self.assertRaisesRegex(ValueError, 'not the current kernel boot'):
            observer.observe('42', '2', SHA, record(), record(), 'other-boot', KERNEL, converted=converted())
        with self.assertRaisesRegex(ValueError, 'not the current kernel boot'):
            observer.observe('42', '2', SHA, record(), record(), BOOT_ID, '6.99.0', converted=converted())
        other_boot = record()
        other_boot['bootId'] = '87654321-1234-1234-1234-123456789abc'
        with self.assertRaisesRegex(ValueError, 'Persisted first boot differs from current measurement: bootId'):
            observer.observe('42', '2', SHA, record(), other_boot, BOOT_ID, KERNEL, converted=converted())
        with self.assertRaisesRegex(ValueError, 'not a JSON object'):
            observer.compare([], record(), converted=converted())
        missing_bridge = record()
        missing_bridge.pop('bridge')
        with self.assertRaisesRegex(ValueError, 'missing bridge'):
            observer.compare(record(), missing_bridge, converted=converted())
        later = record(failed=('mcelog.service',))
        later['writtenAt'] = '2026-09-20T07:25:00Z'
        observer.compare(record(), later, converted=converted())

    def test_converted_marker_reads_user_config_file(self):
        with tempfile.TemporaryDirectory() as name:
            home = Path(name)
            config = home / '.config/wootc'
            config.mkdir(parents=True)
            (config / 'converted-Music').write_text('')
            (config / 'converted-Videos').mkdir()

            def fake_getpwnam(user):
                if user == 'wootc':
                    return types.SimpleNamespace(pw_dir=str(home))
                raise KeyError(user)

            with mock.patch.object(observer.pwd, 'getpwnam', side_effect=fake_getpwnam):
                self.assertTrue(observer.converted_marker({'user': 'wootc', 'target': '/home/wootc/Music'}))
                self.assertFalse(observer.converted_marker({'user': 'wootc', 'target': '/home/wootc/Desktop'}))
                self.assertFalse(observer.converted_marker({'user': 'wootc', 'target': '/home/wootc/Videos'}))
                self.assertFalse(observer.converted_marker({'user': 'unknown', 'target': '/home/unknown/Music'}))
                self.assertFalse(observer.converted_marker({'user': 'wootc', 'target': '/'}))
                self.assertFalse(observer.converted_marker({'user': 'wootc', 'target': '..'}))
                self.assertFalse(observer.converted_marker('not-a-dict'))

    def test_soak_assembler_and_ledger_accept_post_conversion_observation(self):
        first = record()
        now = record([folder for folder in FOLDERS if folder != 'Music'])
        facts = observer.observe(
            '42', '2', SHA, now, first, BOOT_ID, KERNEL,
            captured_at='2026-09-20T07:20:00Z', converted=converted('Music'))
        with tempfile.TemporaryDirectory() as name:
            directory = Path(name)
            identity = {'artifactSha256': 'b' * 64, 'shellTreeSha256': 'c' * 64, 'transportTreeSha256': 'd' * 64}
            context = dict(runId=42, runAttempt=2, sourceSha=SHA, identity=identity,
                           startedAt='2026-09-20T07:00:00Z', packagePath='C:\\Program Files\\test\\Wootc.Shell.exe')
            native.save(directory / 'context.json', context)
            native.save(directory / 'installed-boot-observation.json', facts)
            # The Windows shell renders installed-linux-boot.json (first-boot bridge).
            values = {
                'InstalledBootSource': facts['sourceImage'],
                'InstalledBootKernel': facts['kernel'],
                'InstalledBootBridge': 'boundFolders=6;matchedUsers=1;bitlockerUnlocked=false',
                'InstalledBootId': facts['bootId'],
            }
            for journey, minute in [('install-confirmation', '10'),
                                    ('installed-boot-summary', '30'),
                                    ('windows-return', '40')]:
                stamp = '2026-09-20T07:' + minute + ':00Z'
                controls = [
                    dict(automationId=key, visible=True, enabled=True,
                         **{prop: literal if literal is not None else values[key]})
                    for key, (prop, literal) in native.ledger.REQUIRED[journey].items()
                ]
                native.save(directory / (journey + '.uia.json'), dict(
                    runId=42, runAttempt=2, sourceSha=SHA,
                    processName='Wootc.Shell.exe', processPath=context['packagePath'],
                    processImageSha256=identity['artifactSha256'],
                    capturedAt=stamp, controls=controls))
                frame = b'\x89PNG\r\n\x1a\nsynthetic-unit-input-not-a-capture'
                (directory / (journey + '.png')).write_bytes(frame)
                native.save(directory / (journey + '.observation.json'), dict(
                    journey=journey, capturedAt=stamp,
                    uiaFile=journey + '.uia.json', framebufferFile=journey + '.png',
                    framebufferSha256=native.ledger.digest(frame)))
            native.save(directory / 'windows-current-observation.json', dict(
                runId=42, runAttempt=2, sourceSha=SHA, observer='windows-cim',
                version='10.0', bootTime='2026-09-20T07:25:00Z', capturedAt='2026-09-20T07:39:00Z'))

            with contextlib.redirect_stdout(io.StringIO()):
                native.assemble(directory)

            uia_path = directory / 'installed-boot-summary.uia.json'
            uia = native.load(uia_path)
            for control in uia['controls']:
                if control['automationId'] == 'InstalledBootBridge':
                    control['value'] = 'boundFolders=5;matchedUsers=1;bitlockerUnlocked=false'
            native.save(uia_path, uia)
            with self.assertRaises(ValueError):
                native.assemble(directory)

    def test_main_runs_through_helper_and_python_dash_c_executes_entrypoint(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            host = root / 'host'
            (host / 'wootc/install').mkdir(parents=True)
            home = root / 'home'
            (home / '.config/wootc').mkdir(parents=True)
            (home / '.config/wootc/converted-Music').write_text('')
            first = record()
            now = record([folder for folder in FOLDERS if folder != 'Music'])
            (host / 'wootc/install/installed-linux-boot.json').write_text(json.dumps(first))
            boot_id_path = root / 'boot_id'
            boot_id_path.write_text(BOOT_ID + '\n')
            helper = root / 'wootc_firstboot_evidence.py'
            helper.write_text(f'def collect(host):\n    return {now!r}\n')

            stdout = io.StringIO()
            with (mock.patch.object(observer, 'HOST', host),
                  mock.patch.object(observer, 'HELPER', helper),
                  mock.patch.object(observer, 'BOOT_ID', boot_id_path),
                  mock.patch.object(observer.platform, 'system', return_value='Linux'),
                  mock.patch.object(observer.platform, 'release', return_value=KERNEL),
                  mock.patch.object(observer.pwd, 'getpwnam',
                                    return_value=types.SimpleNamespace(pw_dir=str(home))),
                  contextlib.redirect_stdout(stdout)):
                observer.main(['42', '2', SHA])
            emitted = json.loads(stdout.getvalue())
            self.assertEqual(emitted['bridge'], 'boundFolders=6;matchedUsers=1;bitlockerUnlocked=false')
            self.assertEqual(emitted['current']['bridge']['boundFolders'], 5)

        script = (ROOT / 'tests/e2e/native-proof-linux.py').read_text(encoding='utf-8')
        proc = subprocess.run(
            [sys.executable, '-c', script],
            capture_output=True, text=True, check=False)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn('ValueError', proc.stderr)


if __name__ == '__main__':
    unittest.main()
