#!/usr/bin/env python3
"""Exercise guest-exec deadlines without a Windows VM."""

import base64
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
CLIENT = ROOT / "e2e" / "qga.py"
TRANSPORT = ROOT / "e2e" / "lib" / "qga-transport.sh"


def serve(listener):
    conn, _ = listener.accept()
    with conn, conn.makefile("rwb") as stream:
        start = None
        while line := stream.readline():
            request = json.loads(line.lstrip(b"\xff"))
            command = request["execute"]
            if command == "guest-sync-delimited":
                reply = {"return": request["arguments"]["id"]}
                stream.write(b"\xff" + json.dumps(reply).encode() + b"\n")
            elif command == "guest-exec":
                start = time.monotonic()
                stream.write(b'{"return":{"pid":1}}\n')
            elif command == "guest-exec-status":
                result = {"exited": time.monotonic() - start >= 0.3}
                if result["exited"]:
                    result.update(exitcode=0, **{"out-data": base64.b64encode(b"uninstalled").decode()})
                stream.write(json.dumps({"return": result}).encode() + b"\n")
            stream.flush()


def run_guest(budget):
    with tempfile.TemporaryDirectory() as tmp:
        path = str(Path(tmp) / "qga.sock")
        runtime = Path(tmp) / "runtime"
        runtime.write_text('#!/bin/sh\nshift 2\nexec "$@"\n')
        runtime.chmod(0o755)
        client = Path(tmp) / "client.py"
        # Scale the default 60-second guest wait down, while leaving any
        # explicit longer budget intact. The fake guest finishes after it.
        client.write_text(f'''import importlib.util, sys
spec = importlib.util.spec_from_file_location("qga", {str(CLIENT)!r})
qga = importlib.util.module_from_spec(spec)
spec.loader.exec_module(qga)
original = qga.GuestAgent.exec
def scaled(self, path, args, exec_timeout=None):
    return original(self, path, args, exec_timeout=0.1 if exec_timeout is None else exec_timeout)
qga.GuestAgent.exec = scaled
sys.argv[1:1] = ["--socket", {path!r}]
raise SystemExit(qga.main())
''')
        env = os.environ | {"WOOTC_QGA_RUNTIME": str(runtime), "WOOTC_QGA_CONTAINER": "test",
                            "WOOTC_QGA_CLIENT": str(client), "WOOTC_QGA_CALL_TIMEOUT": str(budget)}
        with socket.socket(socket.AF_UNIX) as listener:
            listener.bind(path)
            listener.listen()
            thread = threading.Thread(target=serve, args=(listener,))
            thread.start()
            result = subprocess.run(["bash", "-c", 'source "$1"; qga_call powershell uninstall',
                                     "bash", str(TRANSPORT)], env=env, capture_output=True, timeout=5)
            thread.join(timeout=5)
            assert not thread.is_alive()
            return result


def test_deadlines():
    expired = run_guest(60)
    assert expired.returncode == 42 and b"timed out" in expired.stderr
    completed = run_guest(900)
    assert completed.returncode == 0 and completed.stdout == b"uninstalled"


if __name__ == "__main__":
    test_deadlines()
    print("guest execution deadlines: passed")
