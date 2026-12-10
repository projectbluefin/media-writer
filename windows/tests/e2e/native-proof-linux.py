#!/usr/bin/env python3
"""Execute inside the installed Linux guest through QGA, not on the host."""
import datetime as dt
import importlib.util
import json
import pathlib
import platform
import pwd
import sys

HOST = pathlib.Path('/run/initramfs/wootc-host')
HELPER = pathlib.Path('/var/usrlocal/lib/wootc/wootc_firstboot_evidence.py')
BOOT_ID = pathlib.Path('/proc/sys/kernel/random/boot_id')


def converted_marker(binding):
    if not isinstance(binding, dict):
        return False
    user = binding.get('user')
    target = binding.get('target')
    if not isinstance(user, str) or not isinstance(target, str):
        return False
    folder = pathlib.PurePosixPath(target).name
    if not folder or folder in ('.', '..'):
        return False
    try:
        home = pathlib.Path(pwd.getpwnam(user).pw_dir)
    except KeyError:
        return False
    return (home / '.config/wootc' / ('converted-' + folder)).is_file()


def bridge_after_conversions(bridge, converted=converted_marker):
    """The first-boot bridge minus bindings converted since that boot."""
    bindings = bridge.get('bindings')
    if not isinstance(bindings, list):
        return bridge
    if any(not isinstance(binding, dict) or not isinstance(binding.get('user'), str)
           for binding in bindings):
        return bridge
    if (type(bridge.get('boundFolders')) is not int
            or type(bridge.get('matchedUsers')) is not int
            or bridge['boundFolders'] != len(bindings)
            or bridge['matchedUsers'] != len({binding['user'] for binding in bindings})):
        return bridge
    kept = [binding for binding in bindings if not converted(binding)]
    expected = dict(bridge)
    expected['bindings'] = kept
    expected['boundFolders'] = len(kept)
    expected['matchedUsers'] = len({binding['user'] for binding in kept})
    return expected


def compare(persisted, current, converted=converted_marker):
    if not isinstance(persisted, dict):
        raise ValueError('Persisted first boot record is not a JSON object')
    if 'bridge' not in current:
        raise ValueError('Current measurement is missing bridge')
    for key in current:
        if key in ('writtenAt', 'failedUnits'):
            continue
        wanted = persisted.get(key)
        if key == 'bridge' and isinstance(wanted, dict):
            wanted = bridge_after_conversions(wanted, converted)
        if wanted != current[key]:
            raise ValueError('Persisted first boot differs from current measurement: ' + key)


def observe(run_id, attempt, sha, current, persisted, live_id, kernel, uname='Linux',
            captured_at=None, converted=converted_marker):
    if uname != 'Linux':
        raise ValueError('Current guest is not Linux')
    if current['bootId'] != live_id or current['kernel'] != kernel:
        raise ValueError('Installed observation is not the current kernel boot')
    compare(persisted, current, converted)
    # The Windows control panel renders the persisted first-boot record;
    # compare() above already proved current['bridge'] matches it net of
    # converted folders.
    bridge = persisted['bridge']
    summary = 'boundFolders={};matchedUsers={};bitlockerUnlocked={}'.format(
        bridge['boundFolders'], bridge['matchedUsers'], str(bridge['bitlockerUnlocked']).lower())
    return dict(
        runId=int(run_id), runAttempt=int(attempt), sourceSha=sha,
        observer='linux-qga', uname=uname,
        capturedAt=captured_at or dt.datetime.now(dt.timezone.utc).isoformat(),
        bootId=current['bootId'], liveBootId=live_id, kernel=kernel,
        sourceImage=current['image'].get('sourceRef') or current['image']['ref'],
        bridge=summary, current=current)


def main(argv=None):
    run_id, attempt, sha = sys.argv[1:] if argv is None else argv
    if platform.system() != 'Linux':
        raise ValueError('Current guest is not Linux')
    sys.path.insert(0, str(HELPER.parent))
    spec = importlib.util.spec_from_file_location('native_proof_boot', HELPER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    # Reassess current mounts/image/bridge, never copy the Windows UI model.
    current = module.collect(HOST)
    live_id = BOOT_ID.read_text().strip()
    with (HOST / 'wootc/install/installed-linux-boot.json').open(encoding='utf-8-sig') as stream:
        persisted = json.load(stream)
    observation = observe(
        run_id, attempt, sha, current, persisted, live_id, platform.release(), platform.system())
    print(json.dumps(observation, separators=(',', ':')))


if __name__ == '__main__':
    main()
