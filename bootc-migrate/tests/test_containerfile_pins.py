"""Digest pins in the Containerfiles must carry the tag Renovate follows.

A pin written as ``image@sha256:...`` with no ``:tag`` leaves Renovate's
docker datasource nothing to follow, and the Dependency Dashboard (#17)
records ``Could not determine new digest for update`` for the package.
The build resolves the digest, so a tag before ``@`` changes nothing at
build time; it only gives Renovate the channel to track.
"""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# A dakota reference that carries a digest must name the channel first:
# ghcr.io/projectbluefin/dakota:stable@sha256:
UNTAGGED_PIN = re.compile(r"ghcr\.io/projectbluefin/dakota@sha256:")
DAKOTA_PIN = re.compile(r"ghcr\.io/projectbluefin/dakota:stable@sha256:[0-9a-f]{64}")
CONTAINERFILES = ["Containerfile.lvm", "Containerfile.xfs"]


class ContainerfilePins(unittest.TestCase):
    def test_dakota_digest_pins_name_the_stable_channel(self):
        for name in CONTAINERFILES:
            with self.subTest(containerfile=name):
                text = (ROOT / name).read_text()
                self.assertIsNone(
                    UNTAGGED_PIN.search(text),
                    f"{name} pins dakota by digest with no tag; "
                    "Renovate cannot determine a new digest for it (#17)",
                )
                self.assertRegex(text, DAKOTA_PIN)


if __name__ == "__main__":
    unittest.main()