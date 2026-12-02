"""Smoke test: the package imports and declares a version.

The package imports, its version is a dotted string, and it matches the
version the tool's manifest declares. Feature tests live beside this one
(test_packet.py and the others).
"""

import json
import unittest
from pathlib import Path

import prospero

MANIFEST = Path(prospero.__file__).parent / "packet" / "manifest.json"


class PackageTest(unittest.TestCase):
    def test_version_is_a_dotted_string(self):
        # A version string such as "0.0.0": three dot-separated integers.
        parts = prospero.__version__.split(".")
        self.assertEqual(len(parts), 3)
        self.assertTrue(all(part.isdigit() for part in parts))

    def test_version_matches_the_manifest(self):
        # The two moved together through increment 2 (0.2.0), then the package
        # version was left behind while the manifest went to 0.5.0. One number
        # for one tool: whoever bumps one bumps the other.
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        self.assertEqual(prospero.__version__, manifest["version"])


if __name__ == "__main__":
    unittest.main()
