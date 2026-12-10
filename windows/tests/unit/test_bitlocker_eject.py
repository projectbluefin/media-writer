"""Exercise the BitLocker fixture's installer-media ejection."""
import json
import os
import pathlib
import subprocess
import tempfile
import unittest

E2E = pathlib.Path(__file__).resolve().parents[1] / 'e2e'
FUNCTION = (E2E / 'lib/fixture-bitlocker.sh').read_text()

RUNTIME = r'''#!/bin/bash
printf '%s\n' "$*" >> "$FAKE_DIR/calls"
case "$*" in
    cp\ *) exit "${COPY_RC:-0}" ;;
    *'/storage/*.iso'*)
        [ "${LIST_RC:-0}" = 0 ] || exit "$LIST_RC"
        command=${5//\/storage/$FAKE_DIR\/storage}
        sh -c "$command" | sed "s|$FAKE_DIR/storage|/storage|g"
        exit "${PIPESTATUS[0]}" ;;
    *wootc-optical-media.py*) printf '%s\n' "$FAKE_RECEIPT"; exit "$FAKE_RC" ;;
esac
exit 99
'''
EMPTY = {'medium': None}
INSERTED = {'medium': '/storage/win11x64.iso'}
GOOD = {'removed': ['cd'], 'after': [EMPTY], 'empty': True}


class Eject(unittest.TestCase):
    def run_eject(self, names=(), receipt=GOOD, rc=0, **extra):
        with tempfile.TemporaryDirectory() as tmp:
            root = pathlib.Path(tmp)
            (root / 'storage').mkdir()
            for name in names:
                (root / 'storage' / name).touch()
            runtime = root / 'runtime'
            runtime.write_text(RUNTIME)
            runtime.chmod(0o755)
            env = dict(os.environ, FAKE_DIR=tmp, FAKE_RC=str(rc),
                       FAKE_RECEIPT=json.dumps(receipt) if isinstance(receipt, dict) else receipt,
                       **extra)
            script = (f'DOCKER={runtime}\nCONTAINER_NAME=windows\n'
                      f'SCRIPT_DIR={E2E}\nARTIFACT_DIR={tmp}\n'
                      'info() { :; }\npass() { :; }\ninfra_fail() { echo "$*" >&2; }\n'
                      + FUNCTION + '\nbitlocker_eject_installer_media\n')
            result = subprocess.run(['bash', '-c', script], env=env, capture_output=True, text=True, timeout=30)
            return result, (root / 'calls').read_text()

    def test_ejects_all_installer_isos(self):
        result, calls = self.run_eject(('win11.iso', 'custom.iso'))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('--allow /storage/win11.iso', calls)
        self.assertIn('--allow /storage/custom.iso', calls)
        self.assertIn('/run/shm/wootc-control/qmp.sock', calls)

    def test_no_iso_is_success_without_helper(self):
        result, calls = self.run_eject()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn('wootc-optical-media.py', calls)

    def test_container_failures_stop_setup(self):
        for extra in ({'LIST_RC': '1'}, {'COPY_RC': '1'}, {'rc': 1}):
            with self.subTest(extra=extra):
                result, _ = self.run_eject(('win11.iso',), **extra)
                self.assertNotEqual(result.returncode, 0)

    def test_receipt_must_show_an_empty_drive(self):
        for receipt in (dict(GOOD, empty=False), dict(GOOD, after=[INSERTED]), 'not json', ''):
            with self.subTest(receipt=receipt):
                result, _ = self.run_eject(('win11.iso',), receipt=receipt)
                self.assertNotEqual(result.returncode, 0)

    def test_unexpected_iso_name_is_refused(self):
        result, _ = self.run_eject(('bad name.iso',))
        self.assertNotEqual(result.returncode, 0)


if __name__ == '__main__':
    unittest.main()
